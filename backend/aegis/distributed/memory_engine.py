"""Pure local memory ranking.

No database access, provider calls, credentials,
filesystem operations or external actions.
"""

import json

MAX_RECALL_RESULTS = 8
MAX_CONTEXT_CHARS = 4000
MAX_CONTEXT_BYTES = 16000
# Seven workspaces, dedicated Notes and conversations.
MAX_CANDIDATES = 830

STOP_WORDS = frozenset({
    "the", "and", "for", "with", "from", "this",
    "that", "what", "when", "where", "which",
    "have", "about", "please", "could", "would",
    "should", "tell", "show", "find", "remember",
    "does", "your", "into", "were", "been",
})


def keywords(value):
    normalized = "".join(
        character if character.isalnum() else " "
        for character in value.casefold()
    )

    return {
        word for word in normalized.split()
        if len(word) >= 3 and word not in STOP_WORDS
    }


def encode(items):
    return json.dumps(
        items,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def select_candidates(query, candidates, limit=8):
    if (
        type(query) is not str
        or not query.strip()
        or len(query) > 500
        or type(candidates) is not list
        or len(candidates) > MAX_CANDIDATES
        or type(limit) is not int
        or not 1 <= limit <= MAX_RECALL_RESULTS
    ):
        raise ValueError("Invalid memory request")

    terms = keywords(query)
    ranked = []

    for item in candidates:
        if type(item) is not dict or set(item) != {
            "source", "id", "revision",
            "updated_at", "title", "content",
        }:
            raise ValueError("Invalid memory candidate")

        if (
            item["source"] not in {
                "tasks", "jobs", "calendar",
                "research", "coding", "browser",
                "memory", "conversation", "notes",
            }
            or type(item["id"]) is not str
            or not 1 <= len(item["id"]) <= 64
            or type(item["title"]) is not str
            or len(item["title"]) > 160
            or type(item["content"]) is not str
            or len(item["content"]) > 1800
            or type(item["updated_at"]) is not int
            or item["updated_at"] < 0
        ):
            raise ValueError("Invalid memory candidate")

        revision = item["revision"]

        if item["source"] == "conversation":
            if revision is not None:
                raise ValueError("Invalid conversation revision")
        elif type(revision) is not int or revision < 1:
            raise ValueError("Invalid memory revision")

        score = (
            len(terms & keywords(item["title"])) * 3
            + len(terms & keywords(item["content"]))
        )

        if score:
            ranked.append({
                **item,
                "score": score,
            })

    ranked.sort(
        key=lambda item: (
            item["score"],
            item["updated_at"],
            item["id"],
        ),
        reverse=True,
    )

    selected = []

    for candidate in ranked:
        proposed = selected + [candidate]
        message = encode(proposed)

        if (
            len(message) > MAX_CONTEXT_CHARS
            or len(message.encode("utf-8"))
                > MAX_CONTEXT_BYTES
        ):
            continue

        selected = proposed

        if len(selected) >= limit:
            break

    return selected
