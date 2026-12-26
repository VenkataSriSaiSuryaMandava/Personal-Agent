import pytest

from aegis.distributed.memory_engine import (
    select_candidates,
    encode,
)


def candidate(
    identifier="record-1",
    title="Remote engineering",
    content="Python and SQL",
    updated_at=1,
):
    return {
        "source": "memory",
        "id": identifier,
        "revision": 1,
        "updated_at": updated_at,
        "title": title,
        "content": content,
    }


def test_relevance_ranking():
    records = [
        candidate(
            "record-1",
            "Groceries",
            "Apples and bananas",
        ),
        candidate(
            "record-2",
            "Remote engineering",
        ),
    ]

    result = select_candidates(
        "remote engineering", records,
    )

    assert len(result) == 1
    assert result[0]["id"] == "record-2"
    assert result[0]["score"] == 6


def test_title_weighting():
    records = [
        candidate(
            "record-1",
            "Other",
            "Engineering",
        ),
        candidate(
            "record-2",
            "Engineering",
            "Other",
        ),
    ]

    result = select_candidates(
        "engineering", records,
    )

    assert result[0]["id"] == "record-2"


def test_input_not_modified():
    records = [candidate()]
    previous = encode(records)

    select_candidates("engineering", records)

    assert encode(records) == previous


def test_recency_tie_breaker():
    records = [
        candidate("record-1", updated_at=1),
        candidate("record-2", updated_at=2),
    ]

    result = select_candidates(
        "engineering", records,
    )

    assert result[0]["id"] == "record-2"


def test_result_limit():
    records = [
        candidate(str(index))
        for index in range(20)
    ]

    assert len(
        select_candidates(
            "engineering", records, limit=3,
        )
    ) == 3


def test_context_budget():
    records = [
        candidate(
            str(index),
            content="engineering " * 100,
        )
        for index in range(20)
    ]

    result = select_candidates(
        "engineering", records,
    )

    assert result
    assert len(encode(result)) <= 4000
    assert len(encode(result).encode("utf-8")) <= 16000


def test_no_matching_records():
    assert select_candidates(
        "astronomy", [candidate()],
    ) == []


@pytest.mark.parametrize(
    "limit", [0, 9, True, "8"],
)
def test_invalid_limit(limit):
    with pytest.raises(ValueError):
        select_candidates(
            "engineering", [candidate()], limit,
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("source", "credentials"),
        ("id", ""),
        ("revision", True),
        ("revision", 0),
        ("updated_at", -1),
        ("title", "x" * 161),
        ("content", "x" * 1801),
    ],
)
def test_invalid_candidates(field, value):
    item = candidate()
    item[field] = value

    with pytest.raises(ValueError):
        select_candidates(
            "engineering", [item],
        )


def test_candidate_limit():
    records = [candidate()] * 831

    with pytest.raises(ValueError):
        select_candidates(
            "engineering", records,
        )


def test_extra_fields_rejected():
    item = candidate()
    item["destination"] = "external"

    with pytest.raises(ValueError):
        select_candidates(
            "engineering", [item],
        )



def test_candidate_limit_accepts_boundary():
    from aegis.distributed.memory_engine import MAX_CANDIDATES

    assert MAX_CANDIDATES == 830

    records = [
        dict(candidate(), id=f"synthetic-{index}")
        for index in range(MAX_CANDIDATES)
    ]

    from aegis.distributed.memory_engine import select_candidates

    result = select_candidates("synthetic", records)

    assert isinstance(result, list)
    assert len(result) <= 8
