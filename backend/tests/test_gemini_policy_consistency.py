import inspect

from aegis.distributed.inference_rpc import ReplayGuard
from aegis.security.rate_limit import (
    GEMINI_RPM,
    GEMINI_RPD,
    GEMINI_REVIEWED_INPUT_TPM,
    GEMINI_MAX_PROMPT_BYTES,
    reserve_usage,
)


def test_approved_request_limits():
    assert GEMINI_RPM == 15
    assert GEMINI_RPD == 500

    parameters = inspect.signature(
        reserve_usage
    ).parameters

    assert parameters["per_minute"].default == GEMINI_RPM
    assert parameters["per_day"].default == GEMINI_RPD


def test_conservative_prompt_byte_budget():
    assert GEMINI_MAX_PROMPT_BYTES == 16000

    assert (
        GEMINI_RPM * GEMINI_MAX_PROMPT_BYTES
        == 240000
    )

    # This tests a byte budget only, not token equivalence.
    assert GEMINI_REVIEWED_INPUT_TPM == 250000


def test_usage_display_matches_policy(tmp_path):
    guard = ReplayGuard(
        b"q"*32,
        tmp_path / "usage.db",
    )

    result = guard.usage_status(now=100000)

    assert result["minute"]["limit"] == GEMINI_RPM
    assert result["day"]["limit"] == GEMINI_RPD


def test_fallback_limits_not_expanded():
    parameters = inspect.signature(
        ReplayGuard.reserve
    ).parameters

    assert parameters["per_minute"].default == 3
    assert parameters["per_day"].default == 30
