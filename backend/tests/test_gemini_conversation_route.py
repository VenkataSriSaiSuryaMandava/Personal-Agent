from unittest.mock import Mock

import pytest

from aegis.distributed import gemini_review
from aegis.models.openai_compatible import ReviewedRoute
from aegis.models.registry import GEMINI_MODEL
from aegis.policy import DataClass
from aegis.security.gateway import GatewayDenied


@pytest.fixture
def reviewed_vault(monkeypatch):
    vault = Mock()

    vault.reviewed_credential.return_value = (
        "synthetic-revision",
        "synthetic-test-key",
    )

    route = ReviewedRoute(
        provider="gemini",
        model=GEMINI_MODEL,
        upstream="gemini",
        quota_group="gemini",
        allowed_data=frozenset({DataClass.PUBLIC, DataClass.SYNTHETIC}),
        per_minute=15,
        per_day=500,
        credential_revision="synthetic-revision",
    )

    monkeypatch.setattr(
        gemini_review,
        "reviewed",
        lambda *_: route,
    )

    return vault


@pytest.mark.parametrize("classification", [
    DataClass.PUBLIC,
    DataClass.SYNTHETIC,
])
def test_reviewed_conversation_allowed(
    reviewed_vault, classification,
):
    route, key, prompt = gemini_review.authorize_conversation(
        reviewed_vault,
        GEMINI_MODEL,
        classification,
        "Explain how distributed systems work.",
    )

    assert route.provider == "gemini"
    assert route.quota_group == "gemini"
    assert route.per_minute == 15
    assert route.per_day == 500
    assert classification in route.allowed_data
    assert key == "synthetic-test-key"
    assert prompt == "Explain how distributed systems work."


def test_personal_content_denied(reviewed_vault):
    with pytest.raises(GatewayDenied):
        gemini_review.authorize_conversation(
            reviewed_vault,
            GEMINI_MODEL,
            DataClass.PERSONAL,
            "Synthetic personal classification test",
        )

    reviewed_vault.reviewed_credential.assert_not_called()


def test_wrong_model_denied(reviewed_vault):
    with pytest.raises(GatewayDenied):
        gemini_review.authorize_conversation(
            reviewed_vault,
            "unauthorized-model",
            DataClass.PUBLIC,
            "Example question",
        )


def test_oversized_context_denied(reviewed_vault):
    with pytest.raises(GatewayDenied):
        gemini_review.authorize_conversation(
            reviewed_vault,
            GEMINI_MODEL,
            DataClass.PUBLIC,
            "x" * 16001,
        )


def test_expired_review_denied(
    reviewed_vault, monkeypatch,
):
    monkeypatch.setattr(
        gemini_review,
        "reviewed",
        lambda *_: None,
    )

    with pytest.raises(GatewayDenied):
        gemini_review.authorize_conversation(
            reviewed_vault,
            GEMINI_MODEL,
            DataClass.PUBLIC,
            "Example question",
        )


def test_disabled_credential_denied(reviewed_vault):
    reviewed_vault.reviewed_credential.side_effect = (
        GatewayDenied("Credential disabled")
    )

    with pytest.raises(GatewayDenied):
        gemini_review.authorize_conversation(
            reviewed_vault,
            GEMINI_MODEL,
            DataClass.SYNTHETIC,
            "Example question",
        )
