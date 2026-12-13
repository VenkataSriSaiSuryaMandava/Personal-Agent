"""Owner-scoped, read-only career intelligence."""

from hashlib import sha256

from aegis.schemas.matching import MatchProvenance
from aegis.schemas.career import CareerProfile
from aegis.schemas.discovery import JobListing
from aegis.services.job_matching import match_job
from aegis.services.company_intelligence import (
    get_company_intelligence,
    listing_indicators,
)
from aegis.storage import career, discovery
from aegis.storage.provider_throttle import PROVIDER_INTERVALS
from aegis.storage.database import DATABASE_PATH, connect


def analyze_job(
    user_id,
    identifier,
    path=DATABASE_PATH,
):
    job = discovery.get_job(
        user_id, identifier, path,
    )

    snapshot = career.get_profile(
        user_id, path,
    )

    profile = CareerProfile.model_validate(
        snapshot["profile"]
    )

    with connect(path) as c:
        resume = c.execute("""
            SELECT id, title, revision, extracted_text
            FROM resume_versions
            WHERE user_id = ?
                AND is_active = 1
        """, (user_id,)).fetchone()

    listing = JobListing.model_validate({
        name: job[name]
        for name in JobListing.model_fields
    })
    if "assessment_description" in job:
        # Matching uses only confirmed headings and source wording.
        assessed_listing = listing.model_copy(update={"description": job["assessment_description"]})
    else:
        assessed_listing = listing

    result = match_job(
        profile,
        assessed_listing,
        resume_text=(
            resume["extracted_text"] if resume else ""
        ),
    )

    resume_alignment = None
    if resume and resume["extracted_text"].strip() and listing.description.strip():
        # Use the same local vocabulary, but never count profile-only claims
        # or interpret a resume mention as an independently verified skill.
        resume_result = match_job(
            CareerProfile(), assessed_listing,
            resume_text=resume["extracted_text"], resume_only=True,
        )
        groups = {}
        for importance in ("required", "preferred", "unspecified"):
            items = [item for item in resume_result.qualifications
                     if item.importance == importance]
            groups[importance] = {
                "identified": len(items),
                "mentioned": sum(item.status == "resume_mention" for item in items),
            }
        resume_alignment = {
            "groups": groups,
            "review_items": resume_result.review_items,
        }

    provenance = MatchProvenance(
        listing_id=identifier,
        listing_last_seen_at=job["last_seen_at"],
        listing_sha256=sha256(
            listing.model_dump_json().encode("utf-8")
        ).hexdigest(),
        profile_revision=snapshot["revision"],
        resume_id=resume["id"] if resume else None,
        resume_revision=resume["revision"] if resume else None,
        resume_text_sha256=(
            sha256(
                resume["extracted_text"].encode("utf-8")
            ).hexdigest()
            if resume else None
        ),
    )

    result = result.model_copy(
        update={"provenance": provenance},
    )

    company = (
        None
        if (
            job["provider"] == "manual"
            or job.get("import_only")
            or job["provider"] in PROVIDER_INTERVALS
        )
        else get_company_intelligence(
            user_id,
            job["source_id"],
            path,
        )
    )

    return {
        "job_id": identifier,
        "profile_revision": snapshot["revision"],
        "resume": (
            {
                "id": resume["id"],
                "title": resume["title"],
                "revision": resume["revision"],
                "has_text": bool(
                    resume["extracted_text"].strip()
                ),
            }
            if resume else None
        ),
        "matching": result.model_dump(),
        "resume_alignment": resume_alignment,
        "company": company,
        "listing_review": listing_indicators(job),
        "listing_last_seen_at": job["last_seen_at"],
        "listing_stale": job["stale"],
    }
