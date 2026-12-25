import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from aegis.distributed import gemini_review
from aegis.models.registry import GEMINI_MODEL
from aegis.policy import DataClass
from aegis.security.gateway import GatewayDenied


@pytest.fixture
def evidence(tmp_path):
    vault = SimpleNamespace(
        path=tmp_path / "provider-vault.sqlite3"
    )

    path = tmp_path / "gemini-review.json"
    revision = "a" * 32
    now = 100000

    record = {
        "reviewed": now,
        "revision": revision,
        "model": GEMINI_MODEL,
        "billing": "unlinked",
        "tier": "free",
        "scope": gemini_review.SCOPE,
        "spending": "0",
    }

    def write():
        path.write_text(json.dumps(record))
        path.chmod(0o600)

    write()

    return vault, revision, now, record, write


def test_public_and_synthetic_review(evidence):
    vault, revision, now, _, _ = evidence

    route = gemini_review.reviewed(
        vault, revision, now=now,
    )

    assert route is not None
    assert route.allowed_data == frozenset({
        DataClass.PUBLIC,
        DataClass.SYNTHETIC,
    })
    assert route.per_minute == 15
    assert route.per_day == 500


@pytest.mark.parametrize("field,value", [
    ("billing", "linked"),
    ("tier", "paid"),
    ("spending", "1"),
    ("scope", "synthetic-intent-v1"),
    ("model", "unauthorized-model"),
])
def test_invalid_review_denied(
    evidence, field, value,
):
    vault, revision, now, record, write = evidence

    record[field] = value
    write()

    assert gemini_review.reviewed(
        vault, revision, now=now,
    ) is None


def test_review_expiration(evidence):
    vault, revision, now, _, _ = evidence

    assert gemini_review.reviewed(
        vault, revision, now=now + 86399,
    ) is not None

    assert gemini_review.reviewed(
        vault, revision, now=now + 86400,
    ) is None


def test_changed_credential_denied(evidence):
    vault, _, now, _, _ = evidence

    assert gemini_review.reviewed(
        vault, "b" * 32, now=now,
    ) is None


def test_future_review_denied(evidence):
    vault, revision, now, _, _ = evidence

    assert gemini_review.reviewed(
        vault, revision, now=now-1,
    ) is None


def test_insecure_review_permissions_denied(evidence):
    from pathlib import Path

    vault, revision, now, _, _ = evidence

    Path(vault.path).with_name(
        "gemini-review.json"
    ).chmod(0o644)

    assert gemini_review.reviewed(
        vault, revision, now=now,
    ) is None


def test_private_conversation_remains_denied():
    vault = Mock()

    with pytest.raises(GatewayDenied):
        gemini_review.authorize_conversation(
            vault,
            GEMINI_MODEL,
            DataClass.PERSONAL,
            "Synthetic privacy regression fixture",
        )

    vault.reviewed_credential.assert_not_called()
