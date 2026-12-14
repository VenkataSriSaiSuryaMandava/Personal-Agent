"""Bounded discovery using only local resume evidence and configured boards."""

import re
from hashlib import sha256

from aegis.schemas.career import MAX_TARGET_ROLES, CareerProfile
from aegis.schemas.discovery import JobListing, JobSourceInput
from aegis.services.job_source_catalog import CATALOG
from aegis.services.job_fetcher import SourceFetchBusy
from aegis.services.job_matching import (
    contains_normalized_phrase, normalize,
)
from aegis.distributed.career_host import match_career
from aegis.services.job_qualifications import SKILLS
from aegis.services.job_provider_registry import PROVIDERS
from aegis.services.job_refresh import require_discovery_enabled, refresh_source
from aegis.services.job_search_filters import (
    employment_matches,
    experience_minimum,
    sponsorship_evidence,
)
from aegis.storage import career, discovery
from aegis.storage.database import connect


MAX_BOARDS = 3
MAX_CANDIDATES = 100
MAX_RESULTS = 30
ROLE_TITLES = (
    "Software Engineer", "Software Developer", "Backend Engineer",
    "Frontend Engineer", "Full Stack Engineer", "Full Stack Developer",
    "Data Analyst", "Data Engineer", "Data Scientist",
    "Business Analyst", "Business Intelligence Analyst",
    "Machine Learning Engineer", "DevOps Engineer", "Cloud Engineer",
    "Site Reliability Engineer", "Security Engineer", "Security Analyst",
    "Quality Assurance Engineer", "QA Engineer", "Solutions Architect",
    "Product Manager", "Project Manager", "Program Manager",
    "UX Designer", "Product Designer", "Technical Writer",
    "Financial Analyst", "Accountant", "Marketing Manager",
    "Operations Analyst", "Operations Manager", "Customer Success Manager",
)
SOFTWARE_TITLE = re.compile(r"\bsoftware (?:dev(?:elopment)? engineer|developer)\b")
EXPERIENCE_SUMMARY = re.compile(
    r"\b(\d{1,2})\s*\+?\s+years?\s+of\s+(?:total\s+)?"
    r"(?:professional|work|industry)\s+experience\b",
    re.IGNORECASE,
)


def resume_search(profile, text):
    normalized = SOFTWARE_TITLE.sub("software engineer", normalize(text))
    inferred = [
        title for title in ROLE_TITLES
        if contains_normalized_phrase(normalized, normalize(title))
    ]
    roles = list(dict.fromkeys([
        *(SOFTWARE_TITLE.sub("software engineer", normalize(role)) for role in profile.target_roles),
        *map(normalize, inferred),
    ]))
    if not roles:
        roles = list(dict.fromkeys(
            SOFTWARE_TITLE.sub("software engineer", normalize(entry.title))
            for entry in profile.experience_records if entry.title
        ))[:10]
    years = {
        int(match.group(1))
        for match in EXPERIENCE_SUMMARY.finditer(text)
        if int(match.group(1)) <= 50
    }
    skills = [
        skill for skill in SKILLS
        if contains_normalized_phrase(normalized, normalize(skill))
    ]
    return roles[:MAX_TARGET_ROLES], skills, next(iter(years)) if len(years) == 1 else None


def load_evidence(user_id, path):
    snapshot = career.get_profile(user_id, path)
    with connect(path) as connection:
        resume = connection.execute("""
            SELECT id, revision, extracted_text
            FROM resume_versions
            WHERE user_id = ? AND is_active = 1
        """, (user_id,)).fetchone()
    return snapshot, resume


def evidence_version(snapshot, resume):
    return (
        snapshot["revision"],
        (
            resume["id"],
            resume["revision"],
            sha256(
                resume["extracted_text"].encode("utf-8")
            ).hexdigest(),
        ) if resume else None,
    )


def eligible(profile, description, work_mode, employment_type):
    if (
        profile.sponsorship_required == "yes"
        and sponsorship_evidence(description) == "unavailable"
    ):
        return False
    if profile.work_mode != "any" and work_mode not in (
        "unknown", profile.work_mode,
    ):
        return False
    return (
        profile.employment_type == "any"
        or employment_matches(employment_type, "unknown")
        or employment_matches(employment_type, profile.employment_type)
    )


def ranking_key(job):
    evidence = job["resume_match"]
    score = evidence["score"]

    return (
        -(score if score is not None else -1),
        -evidence["evidence_coverage"],
        job.get("title", "").casefold(),
        job["id"],
    )


def eligible_refresh_sources(configured):
    """Refresh only enabled recurring discovery sources."""
    return [
        row for row in configured
        if row["enabled"]
        and not row.get("import_only", False)
        and row["provider"] in PROVIDERS
        and PROVIDERS[row["provider"]].enabled
    ]


def discover_from_resume(
    user_id,
    check_session,
    *,
    path,
    refresh=True,
    offset=0,
):
    if type(refresh) is not bool:
        raise ValueError("Invalid refresh option")

    if (
        type(offset) is not int
        or not 0 <= offset <= 1000000
    ):
        raise ValueError("Invalid discovery offset")
    check_session()
    require_discovery_enabled(path)
    snapshot, resume = load_evidence(user_id, path)
    if resume is None or not resume["extracted_text"].strip():
        return {"status": "resume_required"}

    text = resume["extracted_text"]
    profile = CareerProfile.model_validate(snapshot["profile"])
    roles, skills, years = resume_search(profile, text)
    if not roles:
        return {"status": "roles_required"}

    configured = discovery.list_sources(user_id, path)
    added = 0
    # Only initialize an empty configuration in response to the Owner's
    # explicit discovery request. Respect all existing source preferences.
    if not configured and refresh:
        entries = [CATALOG[name] for name in ("Stripe", "Palantir", "Ashby")]
        candidates = [JobSourceInput(
            provider=entry.provider, board=entry.board,
            company=entry.name, enabled=True,
        ) for entry in entries if entry.access == "supported"
            and PROVIDERS[entry.provider].enabled]
        check_session()
        require_discovery_enabled(path)
        added = discovery.initialize_catalog_sources(user_id, candidates, path)
        configured = discovery.list_sources(user_id, path)
    sources = eligible_refresh_sources(configured)
    sources.sort(key=lambda row: (
        row["last_attempt_at"] or 0,
        row["id"],
    ))
    outcomes = {}
    for source in (sources[:MAX_BOARDS] if refresh else []):
        check_session()
        require_discovery_enabled(path)
        try:
            result = refresh_source(
                user_id, source["id"], path,
                expected_revision=source["revision"],
                before_write=check_session,
                owner_authorized=True,
            )
            outcome = result["result"]
        except (discovery.SourceConflict, discovery.SourceNotFound):
            outcome = "changed"
        except SourceFetchBusy:
            outcome = "busy"
        outcomes[outcome] = outcomes.get(outcome, 0) + 1

    check_session()
    require_discovery_enabled(path)
    def candidate(title, description, mode, employment):
        normalized_title = SOFTWARE_TITLE.sub("software engineer", normalize(title))
        return (
            any(contains_normalized_phrase(normalized_title, role) for role in roles)
            and eligible(profile, description, mode, employment)
        )

    page = discovery.list_jobs(
        user_id, path,
        freshness="fresh" if refresh else "all",
        us_only=True,
        limit=MAX_CANDIDATES,
        offset=offset,
        resume_candidate=candidate,
    )
    matching_profile = profile.model_copy(update={"target_roles": roles})
    ranked = []
    for job in page["jobs"]:
        listing = JobListing.model_validate({
            name: job[name]
            for name in JobListing.model_fields
            if name in job
        })
        check_session()
        require_discovery_enabled(path)

        result = match_career(
            matching_profile,
            listing,
            resume_text=text,
            resume_only=True,
        )

        check_session()
        require_discovery_enabled(path)
        ranked.append({
            **{key: value for key, value in job.items() if key != "description"},
            "resume_match": {
                "score": result.score,
                "evidence_coverage": result.evidence_coverage,
                "minimum_years": experience_minimum(listing.description),
            },
        })

    ranked.sort(key=ranking_key)
    check_session()
    require_discovery_enabled(path)
    if evidence_version(snapshot, resume) != evidence_version(
        *load_evidence(user_id, path),
    ):
        return {"status": "evidence_changed"}

    check_session()
    require_discovery_enabled(path)
    return {
        "status": "complete",
        "roles": roles,
        "skills": skills,
        "stated_years": years,
        "jobs": ranked[:MAX_RESULTS],
        "evaluated": len(ranked),
        "index_offset": offset,
        "next_offset": page["next_offset"],
        "ranking_scope": "evaluated_candidate_page",
        "external_refresh_requested": refresh,
        "candidate_limit_reached": page["next_offset"] is not None,
        "configured_boards": len(sources),
        "automatically_added_boards": added,
        "refresh_outcomes": outcomes,
    }
