from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from fastapi import status
from fastapi.testclient import TestClient

from app.core.config import Settings, settings
from app.core.security import TokenType, create_login_code, create_session_token, decode_token
from app.models import User
from app.providers import OAuthRegistry
from app.repositories import UserRepository

# The FakeGoogle class is defined in conftest.py and reaches the tests through the fake_google fixture.
FakeGoogle = Any
MakeApiClient = Callable[[OAuthRegistry], TestClient]
MakeSettings = Callable[..., Settings]
MakeUser = Callable[..., User]
StartLogin = Callable[[], dict[str, str]]

AUTH = f"{settings.API_V1_STR}/auth"
FRONTEND_CALLBACK = f"{settings.FRONTEND_HOST}{settings.FRONTEND_AUTH_CALLBACK_PATH}"


class TestLogin:
    def test_redirects_to_google(self, api_client: TestClient) -> None:
        response = api_client.get(f"{AUTH}/login/google")

        assert response.status_code == status.HTTP_302_FOUND
        assert response.headers["location"].startswith("https://accounts.google.com/o/oauth2/v2/auth?")

    def test_builds_the_redirect_uri_from_the_backend_host(self, start_api_login: StartLogin) -> None:
        assert start_api_login()["redirect_uri"] == f"{settings.BACKEND_HOST}{AUTH}/callback/google"

    def test_ignores_the_host_header(self, api_client: TestClient) -> None:
        response = api_client.get(f"{AUTH}/login/google", headers={"host": "evil.example.com"})

        params = dict(parse_qsl(urlsplit(response.headers["location"]).query))
        assert params["redirect_uri"] == f"{settings.BACKEND_HOST}{AUTH}/callback/google"

    def test_refuses_an_unknown_provider(self, api_client: TestClient) -> None:
        response = api_client.get(f"{AUTH}/login/github")

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_refuses_a_provider_that_is_not_configured(
        self, make_api_client: MakeApiClient, make_settings: MakeSettings
    ) -> None:
        response = make_api_client(OAuthRegistry(make_settings())).get(f"{AUTH}/login/google")

        assert response.status_code == status.HTTP_404_NOT_FOUND


class TestCallback:
    def test_redirects_to_the_frontend_with_a_login_code(
        self,
        fake_google: FakeGoogle,
        start_api_login: StartLogin,
        api_client: TestClient,
        user_repository: UserRepository,
    ) -> None:
        params = start_api_login()
        fake_google.respond_with_id_token(params["nonce"], email="ada@example.com")

        response = api_client.get(f"{AUTH}/callback/google", params={"code": "test-code", "state": params["state"]})

        assert response.status_code == status.HTTP_302_FOUND
        location = urlsplit(response.headers["location"])
        assert f"{location.scheme}://{location.netloc}{location.path}" == FRONTEND_CALLBACK
        # The code is in the fragment, which browsers never send to a server.
        assert location.query == ""
        code = dict(parse_qsl(location.fragment))["code"]
        user = user_repository.get_by_email("ada@example.com")
        assert user is not None
        assert decode_token(code, TokenType.LOGIN_CODE) == user.id

    def test_redirects_to_the_frontend_with_an_error_for_a_wrong_state(
        self, fake_google: FakeGoogle, start_api_login: StartLogin, api_client: TestClient
    ) -> None:
        params = start_api_login()
        fake_google.respond_with_id_token(params["nonce"])

        response = api_client.get(f"{AUTH}/callback/google", params={"code": "test-code", "state": "wrong-state"})

        assert response.status_code == status.HTTP_302_FOUND
        assert response.headers["location"] == f"{FRONTEND_CALLBACK}#error=login_failed"

    def test_redirects_to_the_frontend_with_an_error_for_an_unverified_email(
        self, fake_google: FakeGoogle, start_api_login: StartLogin, api_client: TestClient
    ) -> None:
        params = start_api_login()
        fake_google.respond_with_id_token(params["nonce"], email_verified=False)

        response = api_client.get(f"{AUTH}/callback/google", params={"code": "test-code", "state": params["state"]})

        assert response.headers["location"] == f"{FRONTEND_CALLBACK}#error=login_failed"


class TestToken:
    def test_swaps_the_callback_code_for_a_session_token(
        self,
        fake_google: FakeGoogle,
        start_api_login: StartLogin,
        api_client: TestClient,
        user_repository: UserRepository,
    ) -> None:
        params = start_api_login()
        fake_google.respond_with_id_token(params["nonce"], email="ada@example.com")
        callback = api_client.get(f"{AUTH}/callback/google", params={"code": "test-code", "state": params["state"]})
        code = dict(parse_qsl(urlsplit(callback.headers["location"]).fragment))["code"]

        response = api_client.post(f"{AUTH}/token", json={"code": code})

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["token_type"] == "bearer"
        user = user_repository.get_by_email("ada@example.com")
        assert user is not None
        assert decode_token(body["access_token"], TokenType.SESSION) == user.id

    def test_accepts_a_login_code(self, api_client: TestClient, make_user: MakeUser) -> None:
        user = make_user()

        response = api_client.post(f"{AUTH}/token", json={"code": create_login_code(user.id)})

        assert response.status_code == status.HTTP_200_OK

    def test_refuses_a_session_token(self, api_client: TestClient, make_user: MakeUser) -> None:
        response = api_client.post(f"{AUTH}/token", json={"code": create_session_token(make_user().id)})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json() == {"detail": "Could not validate the credentials."}

    def test_refuses_a_bad_code(self, api_client: TestClient) -> None:
        response = api_client.post(f"{AUTH}/token", json={"code": "not-a-code"})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_requires_a_code(self, api_client: TestClient) -> None:
        response = api_client.post(f"{AUTH}/token", json={})

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
