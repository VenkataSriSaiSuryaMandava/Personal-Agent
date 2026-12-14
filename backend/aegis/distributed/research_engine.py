"""Deterministic cached company intelligence.

This worker receives aggregate public job-board metadata.
It cannot access databases or perform network research.
"""

from aegis.schemas.discovery import CACHE_TTL


MODES = ("remote", "hybrid", "onsite", "unknown")

PROVIDERS = {
    "greenhouse", "lever", "ashby", "smartrecruiters",
}

SOURCE_FIELDS = {
    "id", "company", "provider", "board",
    "last_success_at", "last_attempt_at", "last_result",
}

MAX_COUNT = 1000000
MAX_TIMESTAMP = 253402300799


def describe():
    return {
        "version": 1,
        "operations": ["company_summary"],
        "source": "configured_public_job_board",
        "independent_research": False,
        "external_execution_authorized": False,
        "persistence_authority": "owner_backend",
    }


def valid_count(value):
    return type(value) is int and 0 <= value <= MAX_COUNT


def valid_time(value):
    return (
        value is None
        or (
            type(value) is int
            and 0 <= value <= MAX_TIMESTAMP
        )
    )


def valid_text(value, maximum, minimum=0):
    return (
        type(value) is str
        and minimum <= len(value) <= maximum
        and len(value.encode("utf-8")) <= maximum * 4
    )


def summarize(source, count, modes, departments, now):
    if type(source) is not dict or set(source) != SOURCE_FIELDS:
        raise ValueError("Invalid research source")

    if (
        not valid_text(source["id"], 36, 36)
        or not valid_text(source["company"], 160, 1)
        or not valid_text(source["board"], 100, 1)
        or type(source["provider"]) is not str
        or source["provider"] not in PROVIDERS
        or not valid_time(source["last_success_at"])
        or not valid_time(source["last_attempt_at"])
        or not (
            source["last_result"] is None
            or valid_text(source["last_result"], 500)
        )
        or not valid_count(count)
        or type(now) is not int
        or not valid_time(now)
    ):
        raise ValueError("Invalid company metadata")

    if (
        type(modes) is not list
        or len(modes) > len(MODES)
        or type(departments) is not list
        or len(departments) > 10
    ):
        raise ValueError("Invalid aggregate data")

    observed_modes = set()

    for row in modes:
        if (
            type(row) is not dict
            or set(row) != {"work_mode", "count"}
            or type(row["work_mode"]) is not str
            or row["work_mode"] not in MODES
            or row["work_mode"] in observed_modes
            or not valid_count(row["count"])
            or row["count"] == 0
        ):
            raise ValueError("Invalid workplace distribution")

        observed_modes.add(row["work_mode"])

    if sum(row["count"] for row in modes) != count:
        raise ValueError("Workplace count mismatch")

    observed_departments = set()

    for row in departments:
        if (
            type(row) is not dict
            or set(row) != {"department", "count"}
            or not valid_text(row["department"], 300)
            or row["department"] in observed_departments
            or not valid_count(row["count"])
            or row["count"] == 0
        ):
            raise ValueError("Invalid department distribution")

        observed_departments.add(row["department"])

    if sum(row["count"] for row in departments) > count:
        raise ValueError("Department count mismatch")

    if departments != sorted(
        departments,
        key=lambda row: (-row["count"], row["department"]),
    ):
        raise ValueError("Invalid department ordering")

    if len(departments) < 10 and sum(
        row["count"] for row in departments
    ) != count:
        raise ValueError("Incomplete department distribution")

    distribution = {
        "remote": 0,
        "hybrid": 0,
        "onsite": 0,
        "unknown": 0,
    }

    for row in modes:
        distribution[row["work_mode"]] = row["count"]

    refreshed_at = source["last_success_at"]

    stale = (
        refreshed_at is None
        or not 0 <= now - refreshed_at < CACHE_TTL
    )

    return {
        "source_id": source["id"],
        "company": source["company"],
        "provider": source["provider"],
        "board": source["board"],
        "identity_verified": False,
        "provenance": "configured_public_job_board",
        "open_listings": count,
        "workplace_distribution": distribution,
        "top_departments": [
            {
                "department":
                    row["department"] or "Not specified",
                "count": row["count"],
            }
            for row in departments
        ],
        "other_department_listings": count - sum(
            row["count"] for row in departments
        ),
        "last_success_at": refreshed_at,
        "last_attempt_at": source["last_attempt_at"],
        "last_result": source["last_result"],
        "stale": stale,
        "unverified_fields": [
            "Employer identity",
            "Company size",
            "Financial stability",
            "Employee reviews",
            "Hiring growth",
            "Sponsorship history",
        ],
        "limitations": [
            "Counts describe cached listings, not total company vacancies.",
            "Company name is the configured source label.",
            "Department counts use provider-supplied labels.",
            "No independent company research was performed.",
        ],
    }
