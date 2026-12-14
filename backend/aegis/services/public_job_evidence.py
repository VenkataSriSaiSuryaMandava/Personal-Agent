"""Prepare unstructured public evidence for reviewed AI parsing."""

import json

from hashlib import sha256

from aegis.policy import DataClass
from aegis.security.content_review import require_reviewed_content
from aegis.services.public_job_intelligence import evidence_lines
from aegis.services.public_job_page import validate_url


MAX_LINES = 300
MAX_BYTES = 24000


def prepare_evidence(captured):
    if (
        type(captured) is not dict
        or set(captured) != {
            "text", "truncated",
            "posting_verified",
            "evidence_kind", "final_url",
        }
        or captured["posting_verified"] is not False
        or captured["evidence_kind"] != "visible_public_text"
        or type(captured["text"]) is not str
        or not 80 <= len(captured["text"]) <= 24000
        or captured["truncated"] is not False
    ):
        raise ValueError("Incomplete public evidence")

    validate_url(captured["final_url"])

    lines = evidence_lines({
        "description": captured["text"],
    })

    if not 1 <= len(lines) <= MAX_LINES:
        raise ValueError("Public evidence exceeds line budget")

    require_reviewed_content(
        lines,
        DataClass.PUBLIC,
        approved=True,
    )

    prompt = json.dumps(
        dict(enumerate(lines, 1)),
        ensure_ascii=False,
        separators=(",", ":"),
    )

    if len(prompt.encode("utf-8")) > MAX_BYTES:
        raise ValueError("Public evidence exceeds byte budget")

    return {
        "source_url": captured["final_url"],
        "lines": lines,
        "prompt": prompt,
        "content_sha256": sha256(
            prompt.encode("utf-8")
        ).hexdigest(),
        "posting_verified": False,
    }
