from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from fastapi import status
from fastapi.testclient import TestClient

from app.core.config import Settings, settings
from app.core.security import TokenType, create_link_token, create_login_code, create_session_token, decode_token
from app.models import Identity, User
from app.providers import OAuthRegistry
from app.repositories import IdentityRepository, UserRepository

# The FakeGoogle class is defined in conftest.py and reaches the tests through the fake_google fixture.
FakeGoogle = Any
MakeApiClient = Callable[[OAuthRegistry], TestClient]
MakeSettings = Callable[..., Settings]
MakeUser = Callable[..., User]
MakeIdentity = Callable[..., Identity]
MakeAuthHeaders = Callable[[User], dict[str, str]]
LinkThroughGoogle = Callable[..., Any]
ReadFragment = Callable[[Any], dict[str, str]]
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


class TestLink:
    def test_start_returns_a_login_url_with_a_link_token(
        self, api_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        user = make_user()

        response = api_client.post(f"{AUTH}/link/google", headers=make_auth_headers(user))

        assert response.status_code == status.HTTP_200_OK
        url = urlsplit(response.json()["url"])
        assert f"{url.scheme}://{url.netloc}{url.path}" == f"{settings.BACKEND_HOST}{AUTH}/login/google"
        link_token = dict(parse_qsl(url.query))["link_token"]
        assert decode_token(link_token, TokenType.LINK) == user.id

    def test_start_needs_a_signed_in_user(self, api_client: TestClient) -> None:
        assert api_client.post(f"{AUTH}/link/google").status_code == status.HTTP_401_UNAUTHORIZED

    def test_links_a_second_identity(
        self,
        link_through_google: LinkThroughGoogle,
        read_fragment: ReadFragment,
        api_client: TestClient,
        make_user: MakeUser,
        make_auth_headers: MakeAuthHeaders,
        identity_repository: IdentityRepository,
    ) -> None:
        # A different email from the user's: explicit linking needs no matching email.
        user = make_user(email="ada@acme.com")
        callback = link_through_google(user, email="ada.personal@example.com")
        link_code = read_fragment(callback)["link_code"]

        response = api_client.post(f"{AUTH}/link/confirm", headers=make_auth_headers(user), json={"code": link_code})

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["provider"] == "google"
        assert response.json()["email"] == "ada.personal@example.com"
        [identity] = identity_repository.list_by_user(user.id)
        assert identity.provider_subject == "google-subject-123"

    def test_refuses_to_confirm_a_link_that_another_user_started(
        self,
        link_through_google: LinkThroughGoogle,
        read_fragment: ReadFragment,
        api_client: TestClient,
        make_user: MakeUser,
        make_auth_headers: MakeAuthHeaders,
        identity_repository: IdentityRepository,
    ) -> None:
        # Linking CSRF: the attacker started the link, and the victim finished it in their own browser.
        attacker = make_user()
        victim = make_user()
        link_code = read_fragment(link_through_google(attacker))["link_code"]

        response = api_client.post(f"{AUTH}/link/confirm", headers=make_auth_headers(victim), json={"code": link_code})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert identity_repository.list_by_user(attacker.id) == []

    def test_refuses_an_account_linked_to_another_user(
        self,
        link_through_google: LinkThroughGoogle,
        read_fragment: ReadFragment,
        api_client: TestClient,
        make_user: MakeUser,
        make_identity: MakeIdentity,
        make_auth_headers: MakeAuthHeaders,
    ) -> None:
        make_identity(provider_subject="google-subject-123")
        user = make_user()
        link_code = read_fragment(link_through_google(user))["link_code"]

        response = api_client.post(f"{AUTH}/link/confirm", headers=make_auth_headers(user), json={"code": link_code})

        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.json() == {"detail": "This account is already linked to another user."}

    def test_redirects_with_an_error_for_an_unverified_email(
        self, link_through_google: LinkThroughGoogle, read_fragment: ReadFragment, make_user: MakeUser
    ) -> None:
        callback = link_through_google(make_user(), email_verified=False)

        assert read_fragment(callback) == {"error": "link_failed"}

    def test_redirects_with_an_error_for_a_bad_link_token(
        self, api_client: TestClient, read_fragment: ReadFragment, make_user: MakeUser
    ) -> None:
        user = make_user()

        response = api_client.get(f"{AUTH}/login/google", params={"link_token": create_login_code(user.id)})

        assert response.status_code == status.HTTP_302_FOUND
        assert read_fragment(response) == {"error": "link_failed"}

    def test_a_normal_login_after_an_abandoned_link_signs_in(
        self,
        fake_google: FakeGoogle,
        api_client: TestClient,
        read_fragment: ReadFragment,
        make_user: MakeUser,
    ) -> None:
        user = make_user()
        api_client.get(f"{AUTH}/login/google", params={"link_token": create_link_token(user.id)})
        login = api_client.get(f"{AUTH}/login/google")
        params = dict(parse_qsl(urlsplit(login.headers["location"]).query))
        fake_google.respond_with_id_token(params["nonce"])

        callback = api_client.get(f"{AUTH}/callback/google", params={"code": "test-code", "state": params["state"]})

        assert set(read_fragment(callback)) == {"code"}

    def test_confirm_needs_a_signed_in_user(self, api_client: TestClient) -> None:
        response = api_client.post(f"{AUTH}/link/confirm", json={"code": "any"})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
