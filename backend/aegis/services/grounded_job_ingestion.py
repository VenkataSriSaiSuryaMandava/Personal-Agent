"""Import grounded public job candidates.

Search results are references, not verified vacancies.
The existing importer remains the sole retrieval authority.
"""

import json
import time

from threading import BoundedSemaphore

from aegis.services.discovery_capacity import private_owner
from aegis.services.grounded_job_search import decode_result
from aegis.services.job_import import retrieve_import_job
from aegis.services.job_refresh import require_discovery_enabled
from aegis.services.source_discovery import discover_sources
from aegis.services.job_fetcher import SourceFetchBusy
from aegis.storage import discovery


SLOT = BoundedSemaphore(1)

MAX_IMPORTS = 5
MAX_SECONDS = 60


class GroundedIngestionBusy(RuntimeError):
    pass


def ingest_grounded_results(
    user_id,
    result,
    path,
    *,
    check_session,
    approved,
    limit=5,
):
    def authorize():
        check_session()

        if (
            approved is not True
            or not private_owner(user_id)
        ):
            raise PermissionError(
                "Owner retrieval authorization required"
            )

        require_discovery_enabled(path)

    authorize()

    if type(limit) is not int or not 1 <= limit <= MAX_IMPORTS:
        raise ValueError("Invalid import budget")

    verified = decode_result(
        json.dumps(result, ensure_ascii=False)
    )

    if not SLOT.acquire(blocking=False):
        raise GroundedIngestionBusy(
            "Grounded job ingestion busy"
        )

    try:
        started = time.monotonic()

        jobs = []
        job_ids = set()
        outcomes = {}
        attempted = 0
        resolved_urls = []

        for reference in verified["references"]:
            if (
                attempted >= limit
                or time.monotonic() - started >= MAX_SECONDS
            ):
                break

            authorize()

            attempted += 1

            try:
                response = retrieve_import_job(
                    user_id,
                    reference["url"],
                    path,
                    check_session=authorize,
                )

                outcome = response["result"]

                job = response.get("job")

                if outcome in {"existing", "imported"}:
                    if (
                        type(job) is not dict
                        or type(job.get("id")) is not str
                    ):
                        raise ValueError(
                            "Invalid imported job response"
                        )

                    if job["id"] not in job_ids:
                        job_ids.add(job["id"])
                        jobs.append(job)

                        url = job.get("posting_url")

                        if isinstance(url, str):
                            resolved_urls.append(url)

                elif outcome == "manual_required":
                    outcome = (
                        "manual_required:"
                        + str(response.get(
                            "reason", "unknown"
                        ))
                    )

            except SourceFetchBusy:
                outcome = "busy"

            except (
                discovery.SourceConflict,
                discovery.SourceNotFound,
            ):
                outcome = "conflict"

            except ValueError:
                outcome = "invalid_reference"

            authorize()

            outcomes[outcome] = (
                outcomes.get(outcome, 0) + 1
            )

        configured = discovery.list_sources(
            user_id, path,
        )

        sources = discover_sources(
            resolved_urls,
            configured=configured,
        )

        authorize()

        return {
            "status": "complete",
            "candidate_count": len(
                verified["references"]
            ),
            "attempted_count": attempted,
            "remaining_count": (
                len(verified["references"]) - attempted
            ),
            "unique_job_count": len(jobs),
            "imported_count": outcomes.get(
                "imported", 0
            ),
            "cached_count": outcomes.get(
                "existing", 0
            ),
            "outcomes": outcomes,
            "jobs": jobs,
            "discovered_sources": sources["sources"],
            "new_source_count": sources["new_count"],
            "availability_guaranteed": False,
        }

    finally:
        SLOT.release()
