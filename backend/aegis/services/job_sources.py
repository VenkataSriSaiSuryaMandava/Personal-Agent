"""Construct fixed public provider endpoints."""

from aegis.schemas.discovery import JobSourceInput
from aegis.services.job_provider_registry import (
    provider_endpoint,
)


def source_endpoint(
    source: JobSourceInput, *, offset=0,
) -> str:
    return provider_endpoint(source, offset=offset)
