from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from app.api.session import SESSION_COOKIE
from app.core.config import Settings
from app.main import app

MakeSettings = Callable[..., Settings]
MakeSessionClient = Callable[[Settings], TestClient]


def test_sets_a_signed_http_only_lax_cookie(
    make_settings: MakeSettings, make_session_client: MakeSessionClient
) -> None:
    cookie = make_session_client(make_settings()).get("/write").headers["set-cookie"]

    assert cookie.startswith(f"{SESSION_COOKIE}=")
    assert "httponly" in cookie
    assert "samesite=lax" in cookie


def test_expires_with_the_oauth_state(make_settings: MakeSettings, make_session_client: MakeSessionClient) -> None:
    cookie = make_session_client(make_settings(OAUTH_STATE_EXPIRE_MINUTES=5)).get("/write").headers["set-cookie"]

    assert "Max-Age=300;" in cookie


def test_is_not_secure_in_local(make_settings: MakeSettings, make_session_client: MakeSessionClient) -> None:
    cookie = make_session_client(make_settings()).get("/write").headers["set-cookie"]

    assert "secure" not in cookie


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_is_secure_outside_local(
    make_settings: MakeSettings, make_session_client: MakeSessionClient, environment: str
) -> None:
    cookie = make_session_client(make_settings(ENVIRONMENT=environment)).get("/write").headers["set-cookie"]

    assert "secure" in cookie


def test_the_app_uses_the_session_middleware() -> None:
    assert any(middleware.cls is SessionMiddleware for middleware in app.user_middleware)
