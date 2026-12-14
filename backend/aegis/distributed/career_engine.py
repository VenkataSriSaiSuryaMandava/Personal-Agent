"""Networkless deterministic Career assessment.

No persistence, external retrieval, provider generation,
application submission or execution authority.
"""

from aegis.schemas.career import CareerProfile
from aegis.schemas.discovery import JobListing
from aegis.services.job_matching import match_job


PROFILE_FIELDS = (
    "skills",
    "target_roles",
    "target_locations",
    "work_mode",
    "employment_type",
)

JOB_FIELDS = (
    "title",
    "location",
    "description",
    "employment_type",
    "work_mode",
)

MAX_RESUME_CHARS = 100000


def describe():
    return {
        "version": 1,
        "operations": ["match"],
        "algorithm_version": "1.0",
        "persistence_authority": "owner_backend",
        "external_execution_authorized": False,
    }


def project(profile, job, resume_text="", *, resume_only=False):
    if not isinstance(profile, CareerProfile):
        raise ValueError("Invalid career profile")

    if not isinstance(job, JobListing):
        raise ValueError("Invalid job listing")

    if type(resume_only) is not bool:
        raise ValueError("Invalid assessment mode")

    if (
        type(resume_text) is not str
        or len(resume_text) > MAX_RESUME_CHARS
    ):
        raise ValueError("Invalid resume text")

    resume_text.encode("utf-8", errors="strict")

    profile = CareerProfile.model_validate(
        profile.model_dump()
    )

    job = JobListing.model_validate(
        job.model_dump()
    )

    selected = {
        name: getattr(profile, name)
        for name in PROFILE_FIELDS
    }

    if resume_only:
        selected["skills"] = []

    return {
        "operation": "match",
        "version": 1,
        "profile": selected,
        "job": {
            name: getattr(job, name)
            for name in JOB_FIELDS
        },
        "resume_text": resume_text,
        "resume_only": resume_only,
    }


def assess(payload):
    if type(payload) is not dict or set(payload) != {
        "operation",
        "version",
        "profile",
        "job",
        "resume_text",
        "resume_only",
    }:
        raise ValueError("Invalid assessment fields")

    if (
        payload["operation"] != "match"
        or type(payload["version"]) is not int
        or payload["version"] != 1
    ):
        raise ValueError("Unsupported assessment contract")

    profile = payload["profile"]
    job = payload["job"]
    resume = payload["resume_text"]
    resume_only = payload["resume_only"]

    if (
        type(profile) is not dict
        or set(profile) != set(PROFILE_FIELDS)
        or type(job) is not dict
        or set(job) != set(JOB_FIELDS)
        or type(resume_only) is not bool
        or type(resume) is not str
        or len(resume) > MAX_RESUME_CHARS
    ):
        raise ValueError("Invalid assessment input")

    resume.encode("utf-8", errors="strict")

    if resume_only and profile["skills"] != []:
        raise ValueError("Unexpected profile skill evidence")

    result = match_job(
        CareerProfile.model_validate(profile),
        JobListing.model_validate({
            **job,
            "external_id": "local-assessment",
            "posting_url": "https://example.invalid",
        }),
        resume,
        resume_only=resume_only,
    )

    return {
        "version": 1,
        "result": result.model_dump(mode="json"),
        "external_execution_authorized": False,
    }
