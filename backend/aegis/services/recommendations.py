"""Bounded private recommendation operations."""

from hashlib import sha256

from aegis.services.job_search_filters import us_eligible

from aegis.schemas.discovery import JobListing
from aegis.services.career_intelligence import analyze_job
from aegis.storage import discovery, recommendations
from aegis.storage.database import DATABASE_PATH


def listing_digest(user_id, identifier, path):
    job = discovery.get_job(
        user_id, identifier, path,
    )

    listing = JobListing.model_validate({
        name: job[name]
        for name in JobListing.model_fields
    })

    return sha256(
        listing.model_dump_json().encode("utf-8")
    ).hexdigest()


def read_verified_snapshot(
    user_id, path=DATABASE_PATH,
):
    result = recommendations.get_snapshot(
        user_id, path,
    )

    if result is None:
        return {"saved": None, "stale": False}

    stale = result["profile_resume_stale"]
    snapshot = result["snapshot"]

    for item in snapshot["candidates"]:
        try:
            digest = listing_digest(
                user_id, item["id"], path,
            )
        except discovery.SourceNotFound:
            stale = True
            continue

        if digest != item["listing_sha256"]:
            stale = True

    return {
        "saved": result,
        "stale": stale,
    }


def evaluate_snapshot(
    user_id, identifiers, expected_revision,
    check_session, path=DATABASE_PATH,
):
    if (
        not identifiers
        or len(identifiers) > recommendations.MAX_CANDIDATES
        or len(set(identifiers)) != len(identifiers)
    ):
        raise ValueError("Invalid candidate scope")

    candidates = []
    evidence = None

    for identifier in identifiers:
        check_session()

        listing = discovery.get_job(
            user_id, identifier, path,
        )

        if not us_eligible(listing.get("location")):
            raise ValueError("Listing is outside US discovery scope")

        result = analyze_job(
            user_id, identifier, path,
        )

        matching = result["matching"]
        provenance = matching["provenance"]

        revision = {
            "profile_revision": provenance["profile_revision"],
            "resume_id": provenance["resume_id"],
            "resume_revision": provenance["resume_revision"],
        }

        if evidence is None:
            evidence = revision
        elif revision != evidence:
            raise recommendations.RecommendationConflict(
                "Profile or resume changed during ranking"
            )

        candidates.append({
            "id": identifier,
            "score": matching["score"],
            "coverage": matching["evidence_coverage"],
            "listing_sha256": provenance["listing_sha256"],
        })

    # Verify that none of the evaluated listings changed.
    for item in candidates:
        check_session()

        if listing_digest(
            user_id, item["id"], path,
        ) != item["listing_sha256"]:
            raise recommendations.RecommendationConflict(
                "Listing changed during ranking"
            )

    payload = {
        "ranking_version": recommendations.RANKING_VERSION,
        "scope": "loaded_candidates",
        "evidence": evidence,
        "candidates": candidates,
        "feedback": {},
    }

    check_session()

    recommendations.save_snapshot(
        user_id, payload, expected_revision, path,
    )

    return read_verified_snapshot(
        user_id, path,
    )


def update_feedback(
    user_id, feedback, expected_revision,
    check_session, path=DATABASE_PATH,
):
    result = read_verified_snapshot(
        user_id, path,
    )

    saved = result["saved"]

    if (
        saved is None
        or result["stale"]
        or saved["revision"] != expected_revision
    ):
        raise recommendations.RecommendationConflict(
            "Recommendation changed or became stale"
        )

    payload = saved["snapshot"]

    # Scores and evidence originate from storage,
    # never from client-supplied matching results.
    payload["feedback"] = feedback

    check_session()

    recommendations.save_snapshot(
        user_id, payload, expected_revision, path,
    )

    return read_verified_snapshot(
        user_id, path,
    )
