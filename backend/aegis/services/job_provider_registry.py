"""Trusted provider definitions for public job discovery."""

from dataclasses import dataclass
from types import MappingProxyType
from urllib.parse import urlsplit

from aegis.schemas.discovery import JobSourceInput


@dataclass(frozen=True)
class ProviderDefinition:
    identifier: str
    label: str
    endpoint_template: str
    transport_host: str
    documentation_url: str
    enabled: bool
    pagination: str
    normalization_version: int = 1


PROVIDERS = MappingProxyType({
    "greenhouse": ProviderDefinition(
        identifier="greenhouse",
        label="Greenhouse",
        endpoint_template=(
            "https://boards-api.greenhouse.io"
            "/v1/boards/{board}/jobs?content=true"
        ),
        transport_host="boards-api.greenhouse.io",
        documentation_url=(
            "https://developers.greenhouse.io/job-board.html"
        ),
        enabled=True,
        pagination="snapshot",
    ),
    "lever": ProviderDefinition(
        identifier="lever",
        label="Lever",
        endpoint_template=(
            "https://api.lever.co"
            "/v0/postings/{board}?mode=json"
        ),
        transport_host="api.lever.co",
        documentation_url=(
            "https://github.com/lever/postings-api"
        ),
        enabled=True,
        pagination="snapshot",
    ),
    "ashby": ProviderDefinition(
        identifier="ashby",
        label="Ashby",
        endpoint_template=(
            "https://api.ashbyhq.com"
            "/posting-api/job-board/{board}"
        ),
        transport_host="api.ashbyhq.com",
        documentation_url=(
            "https://developers.ashbyhq.com"
            "/docs/public-job-posting-api"
        ),
        enabled=True,
        pagination="snapshot",
    ),
    "smartrecruiters": ProviderDefinition(
        identifier="smartrecruiters",
        label="SmartRecruiters",
        endpoint_template=(
            "https://api.smartrecruiters.com"
            "/v1/companies/{board}/postings"
            "?limit=100&offset={offset}&destination=PUBLIC"
        ),
        transport_host="api.smartrecruiters.com",
        documentation_url=(
            "https://developers.smartrecruiters.com"
            "/docs/posting-api"
        ),
        enabled=True,
        pagination="offset",
    ),
    "workable": ProviderDefinition(
        identifier="workable",
        label="Workable",
        endpoint_template=(
            "https://www.workable.com"
            "/api/accounts/{board}?details=true"
        ),
        transport_host="www.workable.com",
        documentation_url=(
            "https://help.workable.com/hc/en-us/articles/"
            "115012771647-Using-the-Workable-API-to-create-a-careers-page"
        ),
        enabled=False,
        pagination="pending_verification",
    ),
    "jobicy": ProviderDefinition(
        identifier="jobicy",
        label="Jobicy",
        endpoint_template=(
            "https://jobicy.com/api/jobs?count=100"
        ),
        transport_host="jobicy.com",
        documentation_url=(
            "https://jobicy.com/jobs-rss-feed"
        ),
        enabled=True,
        pagination="partial_feed",
    ),
    "remoteok": ProviderDefinition(
        identifier="remoteok",
        label="Remote OK",
        endpoint_template="https://remoteok.com/api",
        transport_host="remoteok.com",
        documentation_url="https://remoteok.com/api",
        enabled=True,
        pagination="partial_feed",
    ),
    "wwr": ProviderDefinition(
        identifier="wwr",
        label="We Work Remotely",
        endpoint_template=(
            "https://weworkremotely.com/remote-jobs.rss"
        ),
        transport_host="weworkremotely.com",
        documentation_url=(
            "https://weworkremotely.com/remote-jobs.rss"
        ),
        enabled=False,
        pagination="partial_feed",
    ),
    "recruitee": ProviderDefinition(
        identifier="recruitee",
        label="Recruitee",
        endpoint_template=(
            "https://{board}.recruitee.com/api/offers/"
        ),
        transport_host="{board}.recruitee.com",
        documentation_url=(
            "https://docs.recruitee.com/reference/offers"
        ),
        enabled=False,
        pagination="pending_verification",
    ),
})


def enabled_transport_hosts():
    return frozenset(
        provider.transport_host
        for provider in PROVIDERS.values()
        if provider.enabled
        and "{" not in provider.transport_host
    )


def resolve_provider(identifier):
    provider = PROVIDERS.get(identifier)

    if provider is None or not provider.enabled:
        raise ValueError("Unsupported job provider")

    return provider


def provider_endpoint(source, *, offset=0):
    source = JobSourceInput.model_validate(
        source.model_dump()
    )

    if (
        source.provider in {"jobicy", "remoteok", "wwr"}
        and source.board != "remote"
    ):
        raise ValueError("Invalid marketplace board")

    provider = resolve_provider(source.provider)

    if (
        type(offset) is not int
        or not 0 <= offset < 1000
        or (offset and provider.pagination != "offset")
    ):
        raise ValueError("Invalid provider offset")

    endpoint = provider.endpoint_template.format(
        board=source.board,
        offset=offset,
    )

    # Explicitly bounded metadata-only employer boards.
    # Keep full-content retrieval for all other boards.
    if (
        source.provider == "greenhouse"
        and source.board in {"anthropic", "databricks"}
    ):
        endpoint = endpoint.removesuffix("?content=true")

    parsed = urlsplit(endpoint)

    if (
        parsed.scheme != "https"
        or parsed.netloc != provider.transport_host
        or parsed.fragment
        or parsed.port is not None
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("Invalid provider endpoint")

    return endpoint
