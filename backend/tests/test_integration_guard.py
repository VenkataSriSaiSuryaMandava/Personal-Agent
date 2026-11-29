import pytest

from aegis.security.integration_guard import (
    IntegrationDenied,
    require_integration_permission,
    require_session,
)
from aegis.security.sessions import IDLE_TIMEOUT
from aegis.storage.database import connect
from aegis.storage.settings import (
    load_settings,
    save_settings,
)


@pytest.fixture
def environment(
    authenticated_environment,
    monkeypatch,
):
    _, service, token, path, now = authenticated_environment

    for name in (
        "AEGIS_RUNTIME_MODE",
        "AEGIS_PUBLIC_DEMO",
        "AEGIS_DEMO_MODE",
        "AEGIS_EMERGENCY_STOP",
    ):
        monkeypatch.delenv(name, raising=False)

    monkeypatch.setenv(
        "AEGIS_INTEGRATIONS_ENABLED", "1",
    )

    return service, token, path, now


def check(environment, user_id=1):
    _, token, path, now = environment

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        return require_integration_permission(
            connection,
            user_id,
            token,
            now=now[0],
        )


def test_authorized_private_owner(environment):
    assert check(environment) > 0


def test_integrations_disabled(environment, monkeypatch):
    monkeypatch.delenv("AEGIS_INTEGRATIONS_ENABLED")

    with pytest.raises(IntegrationDenied):
        check(environment)


@pytest.mark.parametrize("name,value", [
    ("AEGIS_RUNTIME_MODE", "public"),
    ("AEGIS_PUBLIC_DEMO", "1"),
    ("AEGIS_DEMO_MODE", "1"),
    ("AEGIS_EMERGENCY_STOP", "1"),
])
def test_runtime_restrictions(environment, monkeypatch, name, value):
    _, token, path, now = environment

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        monkeypatch.setenv(name, value)

        with pytest.raises(IntegrationDenied):
            require_integration_permission(
                connection, 1, token, now=now[0],
            )


def test_wrong_owner(environment):
    with pytest.raises(IntegrationDenied):
        check(environment, user_id=2)


def test_revoked_session(environment):
    service, token, _, _ = environment
    service.logout(token)

    with pytest.raises(IntegrationDenied):
        check(environment)


def test_idle_session(environment):
    _, _, _, now = environment
    now[0] += IDLE_TIMEOUT

    with pytest.raises(IntegrationDenied):
        check(environment)


def test_invalid_token(environment):
    _, _, path, now = environment

    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")

        with pytest.raises(IntegrationDenied):
            require_session(
                connection, 1, "invalid", now=now[0],
            )


def test_transaction_required(environment):
    _, token, path, now = environment

    with connect(path) as connection:
        with pytest.raises(IntegrationDenied):
            require_session(
                connection, 1, token, now=now[0],
            )


def test_persistent_emergency_stop(environment):
    _, _, path, _ = environment

    previous = load_settings(path)

    stopped = previous.settings.model_copy(
        update={"emergency_stop": True}
    )

    save_settings(
        stopped,
        previous.revision,
        path,
    )

    with pytest.raises(IntegrationDenied):
        check(environment)


def test_inactive_owner(environment):
    _, _, path, _ = environment

    with connect(path) as connection:
        connection.execute(
            "UPDATE users SET is_active = 0 WHERE id = 1"
        )

    with pytest.raises(IntegrationDenied):
        check(environment)


def test_missing_settings_fail_closed(environment):
    _, _, path, _ = environment

    with connect(path) as connection:
        connection.execute(
            "DELETE FROM application_settings"
        )

    with pytest.raises(IntegrationDenied):
        check(environment)
