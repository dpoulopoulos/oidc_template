from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from app.core.security import TokenType, create_login_code, create_token
from app.models import User
from app.repositories import UserRepository

MakeUser = Callable[..., User]
MakeAuthHeaders = Callable[[User], dict[str, str]]


class TestCurrentUser:
    def test_accepts_a_session_token(
        self, protected_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        user = make_user()

        response = protected_client.get("/me", headers=make_auth_headers(user))

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == str(user.id)

    def test_refuses_a_request_without_a_token(self, protected_client: TestClient) -> None:
        response = protected_client.get("/me")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.headers["www-authenticate"] == "Bearer"

    @pytest.mark.parametrize("authorization", ["Bearer not-a-token", "Basic dXNlcjpwYXNz", "not-a-scheme"])
    def test_refuses_a_bad_authorization_header(self, protected_client: TestClient, authorization: str) -> None:
        response = protected_client.get("/me", headers={"Authorization": authorization})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_refuses_a_login_code(self, protected_client: TestClient, make_user: MakeUser) -> None:
        code = create_login_code(make_user().id)

        response = protected_client.get("/me", headers={"Authorization": f"Bearer {code}"})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_refuses_an_expired_token(self, protected_client: TestClient, make_user: MakeUser) -> None:
        token = create_token(make_user().id, TokenType.SESSION, timedelta(seconds=-1))

        response = protected_client.get("/me", headers={"Authorization": f"Bearer {token}"})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_refuses_a_deleted_user(
        self,
        protected_client: TestClient,
        make_user: MakeUser,
        make_auth_headers: MakeAuthHeaders,
        user_repository: UserRepository,
    ) -> None:
        user = make_user()
        headers = make_auth_headers(user)
        user_repository.delete(user)
        user_repository.flush()

        response = protected_client.get("/me", headers=headers)

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_refuses_an_inactive_user(
        self, protected_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        response = protected_client.get("/me", headers=make_auth_headers(make_user(is_active=False)))

        assert response.status_code == status.HTTP_401_UNAUTHORIZED


class TestCurrentSuperuser:
    def test_accepts_a_superuser(
        self, protected_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        user = make_user(is_superuser=True)

        response = protected_client.get("/admin", headers=make_auth_headers(user))

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == str(user.id)

    def test_refuses_a_user_who_is_not_a_superuser(
        self, protected_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        response = protected_client.get("/admin", headers=make_auth_headers(make_user()))

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.json() == {"detail": "You do not have permission to do this."}

    def test_refuses_a_request_without_a_token(self, protected_client: TestClient) -> None:
        response = protected_client.get("/admin")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_refuses_an_inactive_superuser(
        self, protected_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        user = make_user(is_superuser=True, is_active=False)

        response = protected_client.get("/admin", headers=make_auth_headers(user))

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
