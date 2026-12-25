import json
import sqlite3

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
)

from fastapi.responses import JSONResponse

from pydantic import Field, SecretStr, ValidationError

from starlette.concurrency import run_in_threadpool

from aegis.api import auth as auth_api
from aegis.api.auth import (
    SECURITY_HEADERS,
    read_session_token,
    require_owner,
)
from aegis.distributed.provider_vault import VaultRequest, remote_manage
from aegis.security import gateway, login_limit
from aegis.security.passwords import MAX_PASSWORD_LENGTH, verify_password
from aegis.security.authentication import AuthenticationDenied, AuthenticationUnavailable
from aegis.storage.database import connect

from aegis.schemas.settings import (
    SettingsPatchRequest,
    SettingsResetRequest,
)

from aegis.services.settings import (
    SettingsService,
    UnsupportedSetting,
)

from aegis.storage.settings import (
    SettingsConflict,
    SettingsUnavailable,
)


MAX_SETTINGS_BODY = 4096

MAX_SQLITE_INTEGER = 9_223_372_036_854_775_807

from aegis.security.request_storage import (
    public_runtime,
    request_database,
)


service = SettingsService()


def current_service():
    if public_runtime():
        return SettingsService(
            request_database(service.path),
        )

    return service


def fail(
    status: int,
    detail: str,
):

    raise HTTPException(
        status_code=status,
        detail=detail,
        headers=SECURITY_HEADERS,
    )


def authorize_settings(request: Request):

    # Reject ambiguous security headers rather than
    # relying on whichever duplicate value is selected.
    for name in (
        "authorization",
        "x-aegis-gateway-token",
        "origin",
        "content-type",
    ):
        if len(request.headers.getlist(name)) > 1:
            fail(400, "Invalid request headers")

    try:

        return require_owner(request)

    except HTTPException as exc:

        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
            headers={
                **(exc.headers or {}),
                **SECURITY_HEADERS,
            },
        ) from None


router = APIRouter(
    prefix="/api/v1/settings",
    tags=["settings"],
    dependencies=[Depends(authorize_settings)],
)


def reject_duplicate_keys(pairs):

    result = {}

    for key, value in pairs:

        if key in result:
            raise ValueError("Duplicate JSON key")

        result[key] = value

    return result


def reject_nonfinite(value):

    raise ValueError("Invalid JSON constant")


async def read_payload(request: Request, schema):

    content_type = request.headers.get(
        "content-type", ""
    ).split(";")[0].strip().lower()

    if content_type != "application/json":
        fail(415, "Unsupported content type")

    body = bytearray()

    async for chunk in request.stream():

        if len(body) + len(chunk) > MAX_SETTINGS_BODY:
            fail(413, "Request too large")

        body.extend(chunk)

    try:

        data = json.loads(
            body.decode("utf-8", errors="strict"),
            object_pairs_hook=reject_duplicate_keys,
            parse_constant=reject_nonfinite,
        )

        return schema.model_validate(data)

    except (
        ValueError,
        UnicodeError,
        RecursionError,
    ):

        fail(422, "Invalid request")


def respond(result):

    return JSONResponse(
        content=result.model_dump(mode="json"),
        headers=SECURITY_HEADERS,
    )


def execute(operation, *args, mutation=False):

    try:

        return respond(operation(*args))

    except SettingsConflict:

        fail(
            409,
            "Settings changed; reload before saving",
        )

    except UnsupportedSetting:

        fail(
            422,
            "Setting is not currently editable",
        )

    except ValidationError:

        if mutation:
            fail(422, "Invalid settings")

        fail(503, "Settings unavailable")

    except (
        SettingsUnavailable,
        sqlite3.Error,
        OSError,
    ):

        fail(503, "Settings unavailable")


@router.get("")
def get_settings():

    return execute(current_service().get)


@router.patch("")
async def patch_settings(request: Request):

    payload = await read_payload(
        request,
        SettingsPatchRequest,
    )

    return await run_in_threadpool(
        execute,
        current_service().update,
        payload.changes,
        payload.expected_revision,
        mutation=True,
    )


@router.post("/reset")
async def reset_settings(request: Request):

    payload = await read_payload(
        request,
        SettingsResetRequest,
    )

    return await run_in_threadpool(
        execute,
        current_service().reset,
        payload.expected_revision,
        mutation=True,
    )


@router.get("/providers")
def get_providers():

    return execute(current_service().providers)


class CredentialOperation(VaultRequest):
    password: SecretStr | None = Field(default=None, exclude=True)


@router.post("/provider-credentials")
async def provider_credentials(request: Request, user_id: int = Depends(authorize_settings)):
    if public_runtime() or user_id != 1:
        fail(403, "Owner credential management required")
    if request.query_params:
        fail(422, "Invalid request")
    payload = await read_payload(request, CredentialOperation)
    token = read_session_token(request)
    authentication_service = auth_api.service
    verified_hash = None

    def recheck():
        if authentication_service.authenticate(token) != 1:
            raise gateway.GatewayDenied("Owner session required")
        if verified_hash is not None:
            with connect(authentication_service.path) as db:
                row = db.execute("SELECT password_hash FROM users WHERE id = 1 AND is_active = 1").fetchone()
            if row is None or row["password_hash"] != verified_hash:
                raise gateway.GatewayDenied("Owner credentials changed")

    def perform():
        nonlocal verified_hash
        try:
            recheck()
            fields = payload.model_fields_set - {"password"}
            operation = VaultRequest.model_validate({field: getattr(payload, field) for field in fields})
            operation.validate_operation()
            if operation.action == "list":
                if payload.password is not None:
                    fail(422, "Invalid request")
            else:
                authentication_service.limiter.acquire()
                password = payload.password.get_secret_value() if payload.password else ""
                with connect(authentication_service.path) as db:
                    owner = db.execute(
                        "SELECT password_hash FROM users WHERE id = 1 AND is_active = 1"
                    ).fetchone()
                if owner is None or not 0 < len(password) <= MAX_PASSWORD_LENGTH or not verify_password(
                    password, owner["password_hash"],
                ):
                    fail(403, "Fresh Owner authentication failed")
                verified_hash = owner["password_hash"]
            if operation.action == "validate":
                from aegis.services.gemini_notes import validate_connection
                result = validate_connection(operation, recheck, remote_manage)
                recheck()
                return JSONResponse(result, headers=SECURITY_HEADERS)
            result = remote_manage(operation, recheck)
            recheck()
            if operation.action == "list":
                from aegis.services.gemini_notes import cloud_ready
                for entry in result.get("connections", []):
                    if entry.get("provider") == "gemini":
                        entry["cloud_ready"] = bool(entry.get("gateway_ready") and cloud_ready())
            return JSONResponse(result, headers=SECURITY_HEADERS)
        except login_limit.LoginLimitExceeded:
            fail(429, "Owner authentication limit reached")
        except (gateway.GatewayDenied, AuthenticationDenied):
            fail(403, "Credential operation denied")
        except (ValueError, ValidationError):
            fail(422, "Invalid credential operation")
        except (gateway.ProviderUnavailable, AuthenticationUnavailable, login_limit.LoginStorageUnavailable, sqlite3.Error, OSError):
            fail(503, "Credential management unavailable")

    return await run_in_threadpool(perform)


@router.get("/audit")
def get_audit(request: Request):

    params = request.query_params

    if not set(params.keys()).issubset({
        "limit", "before_id"
    }):
        fail(422, "Invalid audit query")

    if (
        len(params.getlist("limit")) > 1
        or len(params.getlist("before_id")) > 1
    ):
        fail(422, "Invalid audit query")

    def positive_integer(value, maximum):

        if not (
            value.isascii()
            and value.isdecimal()
            and 1 <= len(value) <= 19
        ):
            fail(422, "Invalid audit query")

        number = int(value)

        if not 1 <= number <= maximum:
            fail(422, "Invalid audit query")

        return number

    limit = positive_integer(
        params.get("limit", "25"),
        100,
    )

    cursor = params.get("before_id")

    before_id = (
        positive_integer(cursor, MAX_SQLITE_INTEGER)
        if cursor is not None
        else None
    )

    return execute(
        current_service().audit,
        limit,
        before_id,
    )


@router.get("/storage")
def get_storage():

    return execute(current_service().storage)
