"""Private candidate assessment with exact, explicit per-request review."""
import sqlite3

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from aegis.api import auth
from aegis.api.auth import deny
from aegis.api.career import no_query, read_payload
from aegis.api.conversation_history import authorize, respond
from aegis.models.gemini import InvalidStructuredResponse
from aegis.security.gateway import GatewayDenied, ProviderUnavailable
from aegis.security.rate_limit import RateLimitExceeded, UsageStorageUnavailable
from aegis.security.request_storage import public_runtime
from aegis.security.runtime_policy import ai_enabled
from aegis.services import candidate_ai

router = APIRouter(prefix="/api/v1/career/candidate-ai", tags=["private candidate assessment"])


class Preview(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    resume_id: str = Field(min_length=36, max_length=36)
    job_id: str = Field(min_length=36, max_length=36)


class Execute(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    challenge: str = Field(pattern=r"^[0-9a-f]{64}$", min_length=64, max_length=64)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$", min_length=64, max_length=64)
    approved: bool


def private_owner(request: Request):
    # The existing authorize() accepts isolated Guest sessions for local workspaces.
    # These new cloud endpoints must never do so.
    if public_runtime() or not ai_enabled():
        deny(403, "Candidate processing unavailable")
    user_id = authorize(request)
    if user_id != 1:
        deny(403, "Owner required")
    return user_id


def operation(fn, user_id, token, *args, **kwargs):
    try:
        return fn(auth.service.path, user_id, token, *args, clock=auth.service.clock, **kwargs)
    except GatewayDenied:
        deny(403, "Candidate processing denied; review permissions and current evidence")
    except RateLimitExceeded:
        deny(429, "Inference usage limit reached")
    except InvalidStructuredResponse:
        deny(502, "Candidate response failed evidence validation")
    except (ProviderUnavailable, UsageStorageUnavailable, sqlite3.Error, OSError, ValueError, RuntimeError):
        deny(503, "Candidate processing unavailable")


@router.post("/preview")
async def preview(request: Request, user_id: int = Depends(private_owner)):
    no_query(request)
    payload = await read_payload(request, Preview, 2048)
    return respond(await run_in_threadpool(operation, candidate_ai.preview, user_id,
        auth.read_session_token(request), payload.resume_id, payload.job_id))


@router.post("/execute")
async def execute(request: Request, user_id: int = Depends(private_owner)):
    no_query(request)
    payload = await read_payload(request, Execute, 2048)
    return respond(await run_in_threadpool(operation, candidate_ai.execute, user_id,
        auth.read_session_token(request), payload.challenge, payload.digest, approved=payload.approved))
