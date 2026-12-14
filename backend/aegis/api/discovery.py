"""Private career discovery endpoints."""

import os
import sqlite3
import unicodedata

from threading import BoundedSemaphore

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from aegis.api import auth
from aegis.security.request_storage import (
    request_database,
    public_runtime,
)
from aegis.api.auth import deny

from aegis.api.conversation_history import (
    authorize,
    respond,
    valid_id,
)

from aegis.api.career import (
    no_query,
    read_payload,
    reauthorize,
)

from aegis.api.workspaces import number

from aegis.schemas.discovery import (
    JobSourceInput,
    SourceAction,
    SaveJobInput,
)

from aegis.schemas.discovery import JobImportInput
from aegis.services.job_fetcher import SourceFetchBusy
from aegis.services.job_refresh import (
    DiscoveryStopped,
    refresh_source,
)
from aegis.distributed.career_host import CareerUnavailable
from aegis.distributed.research_host import ResearchUnavailable
from aegis.services.career_intelligence import analyze_job
from aegis.storage import discovery as storage
from aegis.storage.provider_throttle import PROVIDER_INTERVALS
from aegis.services.job_provider_registry import (
    PROVIDERS,
    resolve_provider,
)
from aegis.services.job_source_catalog import list_catalog


router = APIRouter(
    prefix="/api/v1/career",
    tags=["private job discovery"],
)

BODY_LIMIT = 8192
IMPORT_BODY_LIMIT = 256 * 1024
IMPORT_SLOT = BoundedSemaphore(1)
MATCH_SLOT = BoundedSemaphore(1)


def require_provider_access(provider):
    if provider in PROVIDER_INTERVALS and (
        public_runtime()
        or os.getenv("AEGIS_PUBLIC_DEMO") == "1"
    ):
        deny(403, "Source unavailable in Guest mode")


def require_configurable_provider(provider):
    require_provider_access(provider)

    try:
        resolve_provider(provider)
    except ValueError:
        deny(422, "Provider currently unavailable")


def execute(operation, *args, **kwargs):
    try:
        return operation(
            *args,
            path=request_database(auth.service.path),
            **kwargs,
        )

    except storage.SourceNotFound:
        deny(404, "Discovery record not found")

    except storage.SourceConflict:
        deny(409, "Source changed or limit reached")

    except DiscoveryStopped:
        deny(403, "Discovery operation denied")

    except SourceFetchBusy:
        deny(429, "Job refresh busy")

    except ValidationError:
        deny(503, "Discovery storage unavailable")

    except ValueError:
        deny(422, "Invalid discovery request")

    except (CareerUnavailable, ResearchUnavailable):
        deny(503, "Career analysis temporarily unavailable")

    except (sqlite3.Error, OSError, RuntimeError):
        deny(503, "Discovery storage unavailable")


@router.get("/sources")
def sources(
    request: Request,
    user_id: int = Depends(authorize),
):
    no_query(request)

    guest = (
        public_runtime()
        or os.getenv("AEGIS_PUBLIC_DEMO") == "1"
    )

    available = [
        identifier
        for identifier, provider in PROVIDERS.items()
        if provider.enabled
        and not (
            guest and identifier in PROVIDER_INTERVALS
        )
    ]

    return respond({
        "sources": execute(
            storage.list_sources,
            user_id,
        ),
        "catalog": list_catalog(),
        "available_providers": available,
        "marketplace_access": not guest,
    })


@router.post("/sources")
async def create_source(
    request: Request,
    user_id: int = Depends(authorize),
):
    no_query(request)

    payload = await read_payload(
        request,
        JobSourceInput,
        BODY_LIMIT,
    )

    await run_in_threadpool(
        reauthorize, request, user_id,
    )

    require_configurable_provider(payload.provider)

    return respond(await run_in_threadpool(
        execute,
        storage.create_source,
        user_id,
        payload,
    ))


@router.post("/source")
async def source_action(
    request: Request,
    user_id: int = Depends(authorize),
):
    no_query(request)

    payload = await read_payload(
        request,
        SourceAction,
        BODY_LIMIT,
    )

    identifier = valid_id(payload.id)

    if payload.action == "update":
        if payload.source is None or payload.force:
            deny(422, "Invalid source update")

    elif payload.source is not None:
        deny(422, "Unexpected source data")

    if payload.action == "delete" and payload.force:
        deny(422, "Invalid delete option")

    await run_in_threadpool(
        reauthorize, request, user_id,
    )

    if payload.action == "update":
        require_configurable_provider(
            payload.source.provider
        )

        return respond(await run_in_threadpool(
            execute,
            storage.update_source,
            user_id,
            identifier,
            payload.source,
            payload.expected_revision,
        ))

    if payload.action == "delete":
        return respond(await run_in_threadpool(
            execute,
            storage.delete_source,
            user_id,
            identifier,
            payload.expected_revision,
        ))

    def refresh():
        row = execute(
            storage.get_source,
            user_id,
            identifier,
        )

        require_configurable_provider(row["provider"])

        if row["revision"] != payload.expected_revision:
            deny(409, "Source changed")

        reauthorize(request, user_id)

        return execute(
            refresh_source,
            user_id,
            identifier,
            force=payload.force,
            owner_authorized=(
                not public_runtime()
                and os.getenv("AEGIS_PUBLIC_DEMO") != "1"
            ),
            expected_revision=payload.expected_revision,
            before_write=lambda: reauthorize(
                request, user_id,
            ),
        )

    return respond(
        await run_in_threadpool(refresh)
    )


@router.get("/jobs")
def jobs(
    request: Request,
    user_id: int = Depends(authorize),
):
    allowed = {
        "q", "provider", "location", "freshness", "limit", "offset",
        "work_mode", "employment_type", "posted",
        "sponsorship", "salary_min", "salary_max", "industry",
        "role", "company", "experience", "us_only",
    }

    params = list(
        request.query_params.multi_items()
    )

    keys = [key for key, _ in params]

    if (
        not set(keys).issubset(allowed)
        or len(keys) != len(set(keys))
    ):
        deny(422, "Invalid query")

    from aegis.services.job_search_filters import EXPERIENCE_FILTERS

    role = request.query_params.get("role", "")
    company = request.query_params.get("company", "")
    experience = request.query_params.get("experience", "all")
    us_only = request.query_params.get("us_only", "1")

    for value in (role, company):
        if len(value) > 200 or any(
            unicodedata.category(char) in {"Cc", "Cf"}
            for char in value
        ):
            deny(422, "Invalid filter")

    if experience not in EXPERIENCE_FILTERS or us_only != "1":
        deny(422, "Invalid discovery filter")

    from aegis.services.job_search_filters import (
        WORK_MODE_FILTERS,
        EMPLOYMENT_FILTERS,
        POSTED_FILTERS,
        SPONSORSHIP_FILTERS,
    )

    work_mode = request.query_params.get("work_mode", "all")
    employment_type = request.query_params.get(
        "employment_type", "all"
    )
    posted = request.query_params.get("posted", "all")

    sponsorship = request.query_params.get(
        "sponsorship", "all"
    )
    industry = request.query_params.get("industry", "")

    if sponsorship not in SPONSORSHIP_FILTERS:
        deny(422, "Invalid sponsorship filter")

    if len(industry) > 100 or any(
        unicodedata.category(char) in {"Cc", "Cf"}
        for char in industry
    ):
        deny(422, "Invalid industry filter")

    salaries = []

    for field in ("salary_min", "salary_max"):
        raw = request.query_params.get(field, "0")

        if (
            not raw.isascii()
            or not raw.isdigit()
            or len(raw) > 8
            or int(raw) > 10000000
        ):
            deny(422, "Invalid salary filter")

        salaries.append(int(raw))

    salary_min, salary_max = salaries

    if salary_max and salary_min > salary_max:
        deny(422, "Invalid salary range")


    if (
        work_mode not in WORK_MODE_FILTERS
        or employment_type not in EMPLOYMENT_FILTERS
        or posted not in POSTED_FILTERS
    ):
        deny(422, "Invalid advanced discovery filter")

    query = request.query_params.get("q", "")
    location = request.query_params.get("location", "")
    freshness = request.query_params.get("freshness", "all")

    if (
        len(location) > 200
        or any(
            unicodedata.category(char) in {"Cc", "Cf"}
            for char in location
        )
    ):
        deny(422, "Invalid location")

    if freshness not in {"all", "fresh", "stale"}:
        deny(422, "Invalid freshness")
    provider = request.query_params.get(
        "provider",
    )

    if (
        len(query) > 200
        or any(
            unicodedata.category(char)
            in {"Cc", "Cf"}
            for char in query
        )
    ):
        deny(422, "Invalid search")

    if provider not in (
        None, "greenhouse", "lever", "ashby", "smartrecruiters",
        "jobicy", "remoteok", "wwr", "manual",
    ):
        deny(422, "Invalid provider")

    limit = number(
        request, "limit", 50, 1, 100,
    )

    offset = number(
        request, "offset", 0, 0, 1000000,
    )

    return respond(execute(
        storage.list_jobs,
        user_id,
        query=query,
        provider=provider,
        location=location,
        freshness=freshness,
        work_mode=work_mode,
        employment_type=employment_type,
        posted=posted,
        sponsorship=sponsorship,
        salary_min=salary_min,
        salary_max=salary_max,
        industry=industry,
        role=role,
        company=company,
        experience=experience,
        us_only=True,
        limit=limit,
        offset=offset,
    ))


@router.get("/job")
def job(
    request: Request,
    user_id: int = Depends(authorize),
):
    params = list(
        request.query_params.multi_items()
    )

    if len(params) != 1 or params[0][0] != "id":
        deny(422, "Invalid query")

    return respond(execute(
        storage.get_job,
        user_id,
        valid_id(params[0][1]),
    ))


@router.post("/job")
async def save_job(
    request: Request,
    user_id: int = Depends(authorize),
):
    no_query(request)

    payload = await read_payload(
        request,
        SaveJobInput,
        BODY_LIMIT,
    )

    identifier = valid_id(payload.id)

    await run_in_threadpool(
        reauthorize, request, user_id,
    )

    return respond(await run_in_threadpool(
        execute,
        storage.save_job,
        user_id,
        identifier,
    ))


@router.get("/match")
def job_match(
    request: Request,
    user_id: int = Depends(authorize),
):
    params = list(
        request.query_params.multi_items()
    )

    if len(params) != 1 or params[0][0] != "id":
        deny(422, "Invalid query")

    identifier = valid_id(params[0][1])

    if not MATCH_SLOT.acquire(blocking=False):
        deny(429, "Job matching busy")

    try:
        result = execute(
            analyze_job,
            user_id,
            identifier,
        )

        reauthorize(request, user_id)

        return respond(result)

    finally:
        MATCH_SLOT.release()


@router.post("/import")
async def import_job(
    request: Request,
    user_id: int = Depends(authorize),
):
    from aegis.services.job_import import (
        create_manual_job,
        remember_import_reference,
        resolve_cached_job,
        retrieve_import_job,
        validate_manual_reference,
    )

    no_query(request)

    payload = await read_payload(
        request,
        JobImportInput,
        IMPORT_BODY_LIMIT,
    )

    if payload.action == "manual":
        if (
            payload.manual is None
            or payload.manual.original_url
                != payload.original_url
        ):
            deny(422, "Invalid manual import")

    elif payload.manual is not None:
        deny(422, "Unexpected manual import data")

    if payload.analyze_public and payload.action != "retrieve":
        deny(422, "AI analysis requires a public retrieval")

    def operation():
        reauthorize(request, user_id)
        if payload.analyze_public and (user_id != 1 or public_runtime() or os.getenv("AEGIS_PUBLIC_DEMO") == "1"):
            deny(403, "Public job AI analysis requires Owner access")

        if not IMPORT_SLOT.acquire(blocking=False):
            deny(429, "Job import busy")

        try:
            try:
                validate_manual_reference(
                    payload.original_url
                )
            except ValueError:
                deny(422, "Invalid job reference")

            if payload.action == "resolve":
                result = execute(
                    resolve_cached_job,
                    user_id,
                    payload.original_url,
                )

            elif payload.action == "retrieve":
                captured = []
                result = execute(
                    retrieve_import_job,
                    user_id,
                    payload.original_url,
                    check_session=lambda: reauthorize(
                        request, user_id,
                    ),
                    capture_public=captured.append if payload.analyze_public else None,
                )
                if (
                    payload.analyze_public
                    and result.get("reason") == "ai_extraction_required"
                    and captured
                    and "public_evidence" in captured[0]
                ):
                    from aegis.services.ai_job_extraction_service import (
                        extract_public_job,
                    )
                    from aegis.security.gateway import (
                        GatewayDenied, ProviderUnavailable,
                    )
                    from aegis.security.rate_limit import (
                        RateLimitExceeded, UsageStorageUnavailable,
                    )

                    try:
                        result["ai_extraction"] = extract_public_job(
                            user_id,
                            captured[0]["public_evidence"],
                            request_database(auth.service.path),
                            approved=True,
                            check_session=lambda: reauthorize(
                                request, user_id,
                            ),
                        )

                    except (
                        GatewayDenied,
                        ProviderUnavailable,
                        RateLimitExceeded,
                        UsageStorageUnavailable,
                    ):
                        result["ai_extraction"] = {
                            "status": "ai_unavailable",
                            "candidate": None,
                        }

                    except DiscoveryStopped:
                        deny(403, "Discovery operation denied")

                    except (
                        ValueError,
                        sqlite3.Error,
                        OSError,
                    ):
                        result["ai_extraction"] = {
                            "status": "validation_failed",
                            "candidate": None,
                        }

                if payload.analyze_public and result.get("job"):
                    from aegis.services.public_job_intelligence import analyze_public_import

                    result["analysis"] = execute(
                        analyze_public_import,
                        user_id,
                        result["job"],
                        captured[0] if captured else None,
                        check_session=lambda: reauthorize(request, user_id),
                    )

            else:
                reauthorize(request, user_id)

                result = execute(
                    create_manual_job,
                    user_id,
                    payload.manual,
                )

            reauthorize(request, user_id)

            if (
                payload.action != "manual"
                and result.get("job") is not None
            ):
                result["job"] = execute(
                    remember_import_reference,
                    user_id,
                    result["job"]["id"],
                    payload.original_url,
                )

            reauthorize(request, user_id)

            return result

        finally:
            IMPORT_SLOT.release()

    return respond(
        await run_in_threadpool(operation)
    )


@router.post("/import/manage")
async def manage_import(
    request: Request,
    user_id: int = Depends(authorize),
):
    from aegis.schemas.discovery import ManualJobAction
    from aegis.services.job_import import manage_manual_job

    no_query(request)

    payload = await read_payload(
        request,
        ManualJobAction,
        IMPORT_BODY_LIMIT,
    )

    valid_id(payload.id)

    def operation():
        reauthorize(request, user_id)

        if not IMPORT_SLOT.acquire(blocking=False):
            deny(429, "Job import busy")

        try:
            result = execute(
                manage_manual_job,
                user_id,
                payload,
            )

            reauthorize(request, user_id)

            return result

        finally:
            IMPORT_SLOT.release()

    return respond(
        await run_in_threadpool(operation)
    )



# Persistent Owner recommendation snapshots.

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from aegis.services import recommendations as recommendation_service
from aegis.storage import recommendations as recommendation_storage


class RecommendationFeedback(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid",
    )

    dismissed: bool
    preference: Literal[-1, 0, 1]


class RecommendationAction(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid",
    )

    action: Literal["evaluate", "feedback"]

    expected_revision: int = Field(
        ge=0, le=2147483647,
    )

    identifiers: list[str] = Field(
        default_factory=list, max_length=30,
    )

    feedback: dict[str, RecommendationFeedback] = Field(
        default_factory=dict, max_length=30,
    )


def require_recommendation_owner():
    if (
        public_runtime()
        or os.getenv("AEGIS_PUBLIC_DEMO") == "1"
    ):
        deny(403, "Private recommendations require Owner access")


@router.get("/recommendations")
def saved_recommendations(
    request: Request,
    user_id: int = Depends(authorize),
):
    require_recommendation_owner()
    no_query(request)

    result = execute(
        recommendation_service.read_verified_snapshot,
        user_id,
    )

    reauthorize(request, user_id)

    return respond(result)


@router.post("/recommendations")
async def recommendation_action(
    request: Request,
    user_id: int = Depends(authorize),
):
    require_recommendation_owner()
    no_query(request)

    payload = await read_payload(
        request, RecommendationAction, BODY_LIMIT,
    )

    for identifier in payload.identifiers:
        valid_id(identifier)

    for identifier in payload.feedback:
        valid_id(identifier)

    if payload.action == "evaluate":
        if not payload.identifiers or payload.feedback:
            deny(422, "Invalid evaluation request")
    elif payload.identifiers:
        deny(422, "Unexpected candidate identifiers")

    def operation():
        require_recommendation_owner()
        reauthorize(request, user_id)

        if not MATCH_SLOT.acquire(blocking=False):
            deny(429, "Recommendation evaluation busy")

        try:
            def check_session():
                require_recommendation_owner()
                reauthorize(request, user_id)

            if payload.action == "evaluate":
                result = execute(
                    recommendation_service.evaluate_snapshot,
                    user_id,
                    payload.identifiers,
                    payload.expected_revision,
                    check_session,
                )
            else:
                result = execute(
                    recommendation_service.update_feedback,
                    user_id,
                    {
                        key: value.model_dump()
                        for key, value in payload.feedback.items()
                    },
                    payload.expected_revision,
                    check_session,
                )

            check_session()

            return result

        except recommendation_storage.RecommendationConflict:
            deny(409, "Recommendation changed or became stale")

        finally:
            MATCH_SLOT.release()

    return respond(
        await run_in_threadpool(operation)
    )


class ResumeDiscoveryRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


RESUME_DISCOVERY_SLOT = BoundedSemaphore(1)


@router.post("/resume-discovery")
async def resume_discovery(
    request: Request,
    user_id: int = Depends(authorize),
):
    from aegis.services.resume_discovery import discover_from_resume

    require_recommendation_owner()
    no_query(request)
    await read_payload(request, ResumeDiscoveryRequest, BODY_LIMIT)

    def check_session():
        require_recommendation_owner()
        reauthorize(request, user_id)

    def operation():
        check_session()
        if not RESUME_DISCOVERY_SLOT.acquire(blocking=False):
            deny(429, "Resume discovery busy")
        try:
            return execute(discover_from_resume, user_id, check_session)
        finally:
            RESUME_DISCOVERY_SLOT.release()

    return respond(await run_in_threadpool(operation))


# Expanded Owner discovery operations.

class DiscoveryExecutionRequest(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
    )

    action: Literal[
        "grounded_search",
        "source_preview",
        "source_ingestion",
        "archive_discovery",
        "indexed_match",
    ]

    approved: bool = False

    query: str = Field(
        default="", max_length=300,
    )

    urls: list[str] = Field(
        default_factory=list, max_length=50,
    )

    include_seed: bool = False

    collection: str | None = Field(
        default=None, max_length=30,
    )

    host: str = Field(
        default="jobs.lever.co",
        max_length=100,
    )

    page: int = Field(
        default=0, ge=0, le=99999,
    )

    offset: int = Field(
        default=0, ge=0, le=1000000,
    )

    import_limit: int = Field(
        default=5, ge=1, le=5,
    )


DISCOVERY_EXECUTION_SLOT = BoundedSemaphore(1)


def require_expanded_discovery_owner(
    request, user_id,
):
    from aegis.services.discovery_capacity import (
        private_owner,
    )

    reauthorize(request, user_id)

    if not private_owner(user_id):
        deny(403, "Private Owner access required")


@router.get("/discovery/plan")
def discovery_plan(
    request: Request,
    user_id: int = Depends(authorize),
):
    from aegis.services.resume_search_plan import (
        prepare_search_plan,
    )

    no_query(request)

    def check_session():
        require_expanded_discovery_owner(
            request, user_id,
        )

    check_session()

    result = execute(
        prepare_search_plan,
        user_id,
        check_session=check_session,
    )

    check_session()

    return respond({
        **result,
        "grounded_search_enabled": (
            os.getenv("AEGIS_GROUNDED_SEARCH", "0") == "1"
            and os.getenv(
                "AEGIS_DISTRIBUTED_INFERENCE", "0"
            ) == "1"
        ),
        "max_imports_per_search": 5,
        "approval_required": True,
        "billing_verified": False,
    })


@router.post("/discovery/execute")
async def execute_discovery(
    request: Request,
    user_id: int = Depends(authorize),
):
    from aegis.services.grounded_discovery_pipeline import (
        discover_jobs,
    )
    from aegis.services.source_discovery_service import (
        preview_sources,
    )
    from aegis.services.discovery_ingestion import (
        ingest_sources,
        DiscoveryBusy,
    )
    from aegis.services.live_source_discovery import (
        discover_live_sources,
    )
    from aegis.services.resume_discovery import (
        discover_from_resume,
    )
    from aegis.services.web_source_index import (
        IndexUnavailable,
        IndexCooldown,
    )
    from aegis.services.grounded_job_ingestion import (
        GroundedIngestionBusy,
    )
    from aegis.security.gateway import (
        GatewayDenied,
        ProviderUnavailable,
    )
    from aegis.security.rate_limit import (
        RateLimitExceeded,
        UsageStorageUnavailable,
    )

    no_query(request)

    payload = await read_payload(
        request,
        DiscoveryExecutionRequest,
        128 * 1024,
    )

    for url in payload.urls:
        if not 1 <= len(url) <= 2000:
            deny(422, "Invalid source reference")

    fields = payload.model_fields_set

    common = {"action", "approved"}

    permitted = {
        "grounded_search": common | {
            "query", "import_limit",
        },
        "source_preview": common | {
            "urls", "include_seed",
        },
        "source_ingestion": common | {
            "urls", "include_seed",
        },
        "archive_discovery": common | {
            "collection", "host", "page",
        },
        "indexed_match": common | {
            "offset",
        },
    }

    if not fields.issubset(
        permitted[payload.action]
    ):
        deny(422, "Unexpected discovery parameters")

    if (
        payload.action in {
            "grounded_search",
            "source_ingestion",
            "archive_discovery",
        }
        and payload.approved is not True
    ):
        deny(403, "Explicit discovery approval required")

    if (
        payload.action == "grounded_search"
        and not payload.query
    ):
        deny(422, "Search query required")

    def check_session():
        require_expanded_discovery_owner(
            request, user_id,
        )

    def operation():
        check_session()

        if not DISCOVERY_EXECUTION_SLOT.acquire(
            blocking=False,
        ):
            deny(429, "Discovery operation busy")

        try:
            path = request_database(
                auth.service.path
            )

            if payload.action == "grounded_search":
                result = discover_jobs(
                    user_id,
                    payload.query,
                    path,
                    approved=True,
                    check_session=check_session,
                    import_limit=payload.import_limit,
                )

            elif payload.action == "source_preview":
                result = preview_sources(
                    user_id,
                    payload.urls,
                    check_session,
                    path,
                    include_seed=payload.include_seed,
                )

            elif payload.action == "source_ingestion":
                result = ingest_sources(
                    user_id,
                    payload.urls,
                    check_session,
                    path,
                    include_seed=payload.include_seed,
                )

            elif payload.action == "archive_discovery":
                result = discover_live_sources(
                    user_id,
                    payload.collection,
                    payload.host,
                    payload.page,
                    check_session,
                    path,
                )

            else:
                result = discover_from_resume(
                    user_id,
                    check_session,
                    path=path,
                    refresh=False,
                    offset=payload.offset,
                )

            check_session()

            return result

        except (
            PermissionError,
            GatewayDenied,
            DiscoveryStopped,
        ):
            deny(403, "Discovery operation unavailable")

        except (
            RateLimitExceeded,
            SourceFetchBusy,
            IndexCooldown,
            DiscoveryBusy,
            GroundedIngestionBusy,
        ):
            deny(429, "Discovery limit reached")

        except storage.SourceConflict:
            deny(409, "Discovery source changed or limit reached")

        except storage.SourceNotFound:
            deny(404, "Discovery source unavailable")

        except CareerUnavailable:
            deny(503, "Career matching temporarily unavailable")

        except (
            ProviderUnavailable,
            UsageStorageUnavailable,
            IndexUnavailable,
            sqlite3.Error,
            OSError,
        ):
            deny(503, "Discovery provider unavailable")

        except ValueError:
            deny(422, "Invalid discovery request")

        finally:
            DISCOVERY_EXECUTION_SLOT.release()

    return respond(
        await run_in_threadpool(operation)
    )
