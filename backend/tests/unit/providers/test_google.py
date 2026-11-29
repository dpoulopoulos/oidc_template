from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qs

import pytest
from fastapi import status
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.session import SESSION_COOKIE
from app.core.config import Settings
from app.providers import OAuthClient

# The FakeGoogle class is defined in conftest.py and reaches the tests through the fake_google fixture.
FakeGoogle = Any
StartGoogleLogin = Callable[[], dict[str, str]]
RsaKey = Any


class TestMapClaims:
    def test_maps_the_id_token_claims(self, google_client: OAuthClient) -> None:
        info = google_client.map_claims(
            {
                "sub": "subject-1",
                "email": "ada@example.com",
                "email_verified": True,
                "name": "Ada Lovelace",
                "picture": "https://example.com/ada.png",
            }
        )

        assert info.subject == "subject-1"
        assert info.email == "ada@example.com"
        assert info.email_verified is True
        assert info.full_name == "Ada Lovelace"
        assert info.avatar_url == "https://example.com/ada.png"

    def test_allows_a_missing_name_and_picture(self, google_client: OAuthClient) -> None:
        info = google_client.map_claims({"sub": "subject-1", "email": "ada@example.com", "email_verified": True})

        assert info.full_name is None
        assert info.avatar_url is None

    def test_treats_a_missing_email_verified_as_false(self, google_client: OAuthClient) -> None:
        info = google_client.map_claims({"sub": "subject-1", "email": "ada@example.com"})

        assert info.email_verified is False

    @pytest.mark.parametrize(
        ("claims", "authoritative"),
        [
            pytest.param({"email": "ada@gmail.com", "email_verified": True}, True, id="gmail"),
            pytest.param({"email": "Ada@GMAIL.com", "email_verified": True}, True, id="gmail-any-case"),
            pytest.param({"email": "ada@acme.com", "email_verified": True, "hd": "acme.com"}, True, id="workspace"),
            pytest.param({"email": "ada@acme.com", "email_verified": True}, False, id="other-domain"),
            pytest.param({"email": "ada@gmail.com", "email_verified": False}, False, id="unverified-gmail"),
            pytest.param(
                {"email": "ada@acme.com", "email_verified": False, "hd": "acme.com"}, False, id="unverified-workspace"
            ),
        ],
    )
    def test_is_authoritative_only_for_verified_gmail_and_workspace_emails(
        self, google_client: OAuthClient, claims: dict[str, Any], authoritative: bool
    ) -> None:
        info = google_client.map_claims({"sub": "subject-1", **claims})

        assert info.email_authoritative is authoritative

    @pytest.mark.parametrize("claim", ["sub", "email"])
    def test_requires_the_subject_and_email(self, google_client: OAuthClient, claim: str) -> None:
        claims = {"sub": "subject-1", "email": "ada@example.com"}
        del claims[claim]

        with pytest.raises(ValidationError):
            google_client.map_claims(claims)


class TestAuthorizeRedirect:
    def test_redirects_to_google(self, google_app: TestClient) -> None:
        response = google_app.get("/login")

        assert response.status_code == status.HTTP_302_FOUND
        assert response.headers["location"].startswith("https://accounts.google.com/o/oauth2/v2/auth?")

    def test_asks_for_an_openid_code_with_pkce(
        self, start_google_login: StartGoogleLogin, google_settings: Settings
    ) -> None:
        params = start_google_login()

        assert params["response_type"] == "code"
        assert params["client_id"] == google_settings.GOOGLE_CLIENT_ID
        assert params["redirect_uri"] == "http://testserver/callback"
        assert params["scope"] == "openid email profile"
        assert params["code_challenge_method"] == "S256"
        assert params["code_challenge"]
        assert params["state"]
        assert params["nonce"]

    def test_sets_the_session_cookie(self, google_app: TestClient) -> None:
        response = google_app.get("/login")

        assert response.headers["set-cookie"].startswith(f"{SESSION_COOKIE}=")


class TestFetchUserInfo:
    def test_returns_the_user_info(
        self, fake_google: FakeGoogle, start_google_login: StartGoogleLogin, google_app: TestClient
    ) -> None:
        params = start_google_login()
        fake_google.respond_with_id_token(params["nonce"])

        response = google_app.get("/callback", params={"code": "test-code", "state": params["state"]})

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {
            "subject": "google-subject-123",
            "email": "ada@example.com",
            "email_verified": True,
            "full_name": "Ada Lovelace",
            "avatar_url": "https://example.com/ada.png",
            "email_authoritative": False,
        }

    def test_sends_the_code_and_the_pkce_verifier(
        self, fake_google: FakeGoogle, start_google_login: StartGoogleLogin, google_app: TestClient
    ) -> None:
        params = start_google_login()
        fake_google.respond_with_id_token(params["nonce"])

        google_app.get("/callback", params={"code": "test-code", "state": params["state"]})

        body = parse_qs(fake_google.token_requests[-1].content.decode())
        assert body["code"] == ["test-code"]
        assert body["redirect_uri"] == ["http://testserver/callback"]
        assert body["code_verifier"]

    def test_refuses_a_wrong_state(
        self, fake_google: FakeGoogle, start_google_login: StartGoogleLogin, google_app: TestClient
    ) -> None:
        params = start_google_login()
        fake_google.respond_with_id_token(params["nonce"])

        response = google_app.get("/callback", params={"code": "test-code", "state": "wrong-state"})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert fake_google.token_requests == []

    def test_refuses_a_callback_without_a_login(self, google_app: TestClient) -> None:
        response = google_app.get("/callback", params={"code": "test-code", "state": "any-state"})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_refuses_a_state_that_was_used(
        self, fake_google: FakeGoogle, start_google_login: StartGoogleLogin, google_app: TestClient
    ) -> None:
        params = start_google_login()
        fake_google.respond_with_id_token(params["nonce"])
        callback = {"code": "test-code", "state": params["state"]}
        google_app.get("/callback", params=callback)

        response = google_app.get("/callback", params=callback)

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_refuses_an_error_from_google(
        self, fake_google: FakeGoogle, start_google_login: StartGoogleLogin, google_app: TestClient
    ) -> None:
        params = start_google_login()

        response = google_app.get("/callback", params={"error": "access_denied", "state": params["state"]})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert fake_google.token_requests == []

    def test_refuses_a_failed_code_exchange(
        self, fake_google: FakeGoogle, start_google_login: StartGoogleLogin, google_app: TestClient
    ) -> None:
        params = start_google_login()
        fake_google.respond(status.HTTP_400_BAD_REQUEST, {"error": "invalid_grant"})

        response = google_app.get("/callback", params={"code": "test-code", "state": params["state"]})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_refuses_a_token_response_without_an_id_token(
        self, fake_google: FakeGoogle, start_google_login: StartGoogleLogin, google_app: TestClient
    ) -> None:
        params = start_google_login()
        fake_google.respond(status.HTTP_200_OK, {"access_token": "test-access-token", "token_type": "Bearer"})

        response = google_app.get("/callback", params={"code": "test-code", "state": params["state"]})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_refuses_an_id_token_signed_with_another_key(
        self,
        fake_google: FakeGoogle,
        start_google_login: StartGoogleLogin,
        google_app: TestClient,
        other_rsa_key: RsaKey,
    ) -> None:
        params = start_google_login()
        fake_google.respond_with_id_token(params["nonce"], key=other_rsa_key)

        response = google_app.get("/callback", params={"code": "test-code", "state": params["state"]})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.parametrize(
        "overrides",
        [
            pytest.param({"iss": "https://evil.example.com"}, id="wrong-issuer"),
            pytest.param({"aud": "another-client-id"}, id="wrong-audience"),
            pytest.param({"nonce": "wrong-nonce"}, id="wrong-nonce"),
            pytest.param({"exp": 1_000_000_000, "iat": 999_996_400}, id="expired"),
        ],
    )
    def test_refuses_an_id_token_with_a_wrong_claim(
        self,
        fake_google: FakeGoogle,
        start_google_login: StartGoogleLogin,
        google_app: TestClient,
        overrides: dict[str, Any],
    ) -> None:
        params = start_google_login()
        fake_google.respond_with_id_token(params["nonce"], **overrides)

        response = google_app.get("/callback", params={"code": "test-code", "state": params["state"]})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_refuses_an_id_token_for_another_audience(
        self,
        fake_google: FakeGoogle,
        start_google_login: StartGoogleLogin,
        google_app: TestClient,
        google_settings: Settings,
    ) -> None:
        # Authlib alone accepts this token: it only asks for an `azp` claim when `aud` is not the client ID.
        params = start_google_login()
        fake_google.respond_with_id_token(
            params["nonce"], aud="another-client-id", azp=google_settings.GOOGLE_CLIENT_ID
        )

        response = google_app.get("/callback", params={"code": "test-code", "state": params["state"]})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.parametrize("claim", ["sub", "email", "nonce"])
    def test_refuses_an_id_token_without_a_required_claim(
        self,
        fake_google: FakeGoogle,
        start_google_login: StartGoogleLogin,
        google_app: TestClient,
        omit: object,
        claim: str,
    ) -> None:
        params = start_google_login()
        fake_google.respond_with_id_token(params["nonce"], **{claim: omit})

        response = google_app.get("/callback", params={"code": "test-code", "state": params["state"]})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
