from collections.abc import Callable
from typing import Any

import pytest

from app.core.config import Settings


@pytest.fixture
def base_settings_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set every required setting to a safe value.

    Tests that build a Settings object override single values on top of this.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
    """
    env = {
        "PROJECT_NAME": "Test Project",
        "PROJECT_ID": "test-project",
        "ENVIRONMENT": "local",
        "SECRET_KEY": "a-secure-secret-key",
        "POSTGRES_SERVER": "localhost",
        "POSTGRES_PORT": "5432",
        "POSTGRES_USER": "test_user",
        "POSTGRES_PASSWORD": "a-secure-password",
        "POSTGRES_DB": "test_db",
        "FIRST_SUPERUSER": "admin@example.com",
        "GOOGLE_CLIENT_ID": "",
        "GOOGLE_CLIENT_SECRET": "",
        "BACKEND_CORS_ORIGINS": "",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)


@pytest.fixture
def make_settings(base_settings_env: None) -> Callable[..., Settings]:  # noqa: ARG001 (requested for its side effect)
    """Build Settings from the environment only, ignoring any .env file.

    The required values come from base_settings_env. A test overrides single values with
    monkeypatch before it calls the factory, or passes them to the factory as keyword arguments,
    which go to the Settings constructor.

    Args:
        base_settings_env: Sets every required setting.

    Returns:
        A factory that reads the environment each time it is called.
    """

    def factory(**overrides: Any) -> Settings:
        return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]

    return factory
