import pytest

from aegis.distributed.inference_contract import issue
from aegis.distributed.inference_rpc import ReplayGuard
from aegis.distributed.dynamic_inference import (
    validate_response,
    remote_reviewed,
)
from aegis.models.registry import resolve_model
from aegis.security.gateway import GatewayDenied


KEY = b"x" * 32
NOW = 2000000000


def signed():
    return issue(
        KEY,
        purpose="reviewed_conversation",
        classification="synthetic",
        model=resolve_model(),
        payload={"prompt": "Synthetic question"},
        now=NOW,
    )


def test_dynamic_replay_persists(tmp_path):
    path = tmp_path / "replay.sqlite3"
    guard = ReplayGuard(KEY, path)

    value = signed()

    claims, payload = guard.verify_dynamic(
        value, now=NOW,
    )

    assert payload == value["payload"]

    replacement = ReplayGuard(KEY, path)

    with pytest.raises(GatewayDenied):
        replacement.verify_dynamic(
            value, now=NOW,
        )


def test_tampered_payload_not_accepted(tmp_path):
    guard = ReplayGuard(
        KEY, tmp_path / "replay.sqlite3",
    )

    value = signed()
    value["payload"]["prompt"] = "Tampered"

    with pytest.raises(GatewayDenied):
        guard.verify_dynamic(
            value, now=NOW,
        )


def test_expired_dynamic_request(tmp_path):
    guard = ReplayGuard(
        KEY, tmp_path / "replay.sqlite3",
    )

    with pytest.raises(GatewayDenied):
        guard.verify_dynamic(
            signed(), now=NOW + 30,
        )


def test_valid_response():
    model = resolve_model()

    result = validate_response(
        {
            "model": model,
            "message": "Synthetic answer",
            "usage": {"total_tokens": 120},
        },
        model,
    )

    assert result.text == "Synthetic answer"
    assert result.usage["total_tokens"] == 120


def test_unknown_usage_preserved():
    model = resolve_model()

    result = validate_response(
        {
            "model": model,
            "message": "Synthetic answer",
            "usage": {},
        },
        model,
    )

    assert result.usage == {}


@pytest.mark.parametrize("changes", [
    {"model": "wrong-model"},
    {"message": ""},
    {"message": 123},
    {"message": "x" * 20001},
    {"usage": {"total_tokens": True}},
    {"usage": {"total_tokens": -1}},
    {"usage": {"total_tokens": "100"}},
    {"usage": {"unknown": 1}},
    {"usage": []},
    {"extra": "unexpected"},
])
def test_invalid_gateway_response(changes):
    model = resolve_model()

    value = {
        "model": model,
        "message": "Synthetic answer",
        "usage": {},
    }

    value.update(changes)

    with pytest.raises(ValueError):
        validate_response(value, model)


def test_authorization_required():
    with pytest.raises(GatewayDenied):
        remote_reviewed(
            "reviewed_conversation",
            "synthetic",
            resolve_model(),
            "Synthetic question",
            recheck=None,
        )


def test_revoked_permission_denies_before_network():
    def deny():
        raise GatewayDenied("Revoked")

    with pytest.raises(GatewayDenied):
        remote_reviewed(
            "reviewed_conversation",
            "synthetic",
            resolve_model(),
            "Synthetic question",
            recheck=deny,
        )
