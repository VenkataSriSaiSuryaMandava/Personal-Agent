"""Discover candidate employer boards from public URLs.

Discovery does not establish employer identity, posting availability
or permission to retrieve a website.

No network requests, AI calls or configuration changes occur here.
"""

import re
from urllib.parse import urlsplit

from aegis.schemas.discovery import (
    BOARD_PATTERN,
    JobSourceInput,
)
from aegis.services.job_import import (
    recognize_job_url,
    validate_manual_reference,
)
from aegis.services.job_provider_registry import PROVIDERS


MAX_INPUT_URLS = 5000

BOARD_HOSTS = {
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "jobs.ashbyhq.com": "ashby",
    "jobs.smartrecruiters.com": "smartrecruiters",
}


def provider_board(value):
    """Recognize supported board identities without fetching URLs."""

    reference = validate_manual_reference(value)
    parsed = urlsplit(reference)

    target = recognize_job_url(reference)

    if target.supported:
        provider = target.provider
        board = target.board

    else:
        provider = BOARD_HOSTS.get(parsed.hostname)

        if provider is None:
            return None

        parts = parsed.path.strip("/").split("/")

        if not parts or not BOARD_PATTERN.fullmatch(parts[0]):
            return None

        board = parts[0]

        if provider == "smartrecruiters":
            if len(parts) not in (1, 2):
                return None

            if len(parts) == 2 and not re.fullmatch(
                r"[A-Za-z0-9_-]{1,200}", parts[1]
            ):
                return None

        elif len(parts) != 1:
            return None

    if provider == "ashby":
        board = board.lower()

    definition = PROVIDERS.get(provider)

    if definition is None or not definition.enabled:
        return None

    return provider, board


def discover_sources(urls, configured=()):
    """Group public references by supported provider and board."""

    if (
        type(urls) is not list
        or len(urls) > MAX_INPUT_URLS
    ):
        raise ValueError("Invalid source discovery input")

    existing = {}

    for row in configured:
        provider = row["provider"]
        board = row["board"]

        if provider == "ashby":
            board = board.lower()

        existing[(provider, board)] = row

    discovered = {}
    rejected = 0
    unsupported = 0

    for value in urls:
        try:
            identity = provider_board(value)

        except (ValueError, TypeError, UnicodeError):
            rejected += 1
            continue

        if identity is None:
            unsupported += 1
            continue

        provider, board = identity

        if identity not in discovered:
            previous = existing.get(identity)

            status = "discovered"

            if previous is not None:
                status = (
                    "configured"
                    if previous["enabled"]
                    else "disabled"
                )

            discovered[identity] = {
                "provider": provider,
                "board": board,
                "status": status,
                "company": (
                    previous["company"]
                    if previous is not None
                    else None
                ),
                "identity_verified": False,
                "references": [],
            }

        references = discovered[identity]["references"]

        if value not in references and len(references) < 3:
            references.append(value)

    return {
        "input_count": len(urls),
        "discovered_count": len(discovered),
        "new_count": sum(
            item["status"] == "discovered"
            for item in discovered.values()
        ),
        "rejected_count": rejected,
        "unsupported_count": unsupported,
        "sources": [
            discovered[key]
            for key in sorted(discovered)
        ],
    }


def prepare_source(candidate):
    """Prepare a disabled source for explicit Owner review."""

    if (
        type(candidate) is not dict
        or candidate.get("status") != "discovered"
        or candidate.get("identity_verified") is not False
    ):
        raise ValueError("Source is not eligible for registration")

    provider = candidate["provider"]
    board = candidate["board"]

    references = candidate.get("references")

    if (
        type(references) is not list
        or not 1 <= len(references) <= 3
        or any(
            provider_board(value) != (provider, board)
            for value in references
        )
    ):
        raise ValueError("Source reference mismatch")

    return JobSourceInput(
        provider=provider,
        board=board,
        company=f"Unverified employer (board: {board})",
        enabled=False,
    )
