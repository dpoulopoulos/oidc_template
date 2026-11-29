import uuid
from collections.abc import Callable

from fastapi import status
from fastapi.testclient import TestClient

from app.core.config import settings
from app.models import Identity, User
from app.repositories import UserRepository

MakeUser = Callable[..., User]
MakeIdentity = Callable[..., Identity]
MakeAuthHeaders = Callable[[User], dict[str, str]]

USERS = f"{settings.API_V1_STR}/users"


class TestMe:
    def test_returns_the_own_profile(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        user = make_user(full_name="Ada Lovelace")

        response = db_client.get(f"{USERS}/me", headers=make_auth_headers(user))

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["id"] == str(user.id)
        assert body["email"] == user.email
        assert body["full_name"] == "Ada Lovelace"
        assert body["is_superuser"] is False

    def test_needs_a_signed_in_user(self, db_client: TestClient) -> None:
        assert db_client.get(f"{USERS}/me").status_code == status.HTTP_401_UNAUTHORIZED

    def test_changes_the_own_name(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        user = make_user()

        response = db_client.patch(f"{USERS}/me", headers=make_auth_headers(user), json={"full_name": "Ada"})

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["full_name"] == "Ada"

    def test_ignores_fields_a_user_cannot_change(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        user = make_user()

        response = db_client.patch(
            f"{USERS}/me", headers=make_auth_headers(user), json={"is_superuser": True, "email": "new@example.com"}
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["is_superuser"] is False
        assert response.json()["email"] == user.email

    def test_lists_the_own_identities_without_the_subject(
        self,
        db_client: TestClient,
        make_identity: MakeIdentity,
        make_auth_headers: MakeAuthHeaders,
    ) -> None:
        identity = make_identity()

        response = db_client.get(f"{USERS}/me/identities", headers=make_auth_headers(identity.user))

        assert response.status_code == status.HTTP_200_OK
        [body] = response.json()
        assert set(body) == {"id", "provider", "email", "created_at"}
        assert body["id"] == str(identity.id)
        assert body["provider"] == "google"
        assert body["email"] == identity.email

    def test_deletes_the_own_account(
        self,
        db_client: TestClient,
        make_user: MakeUser,
        make_auth_headers: MakeAuthHeaders,
        user_repository: UserRepository,
    ) -> None:
        user = make_user()

        response = db_client.delete(f"{USERS}/me", headers=make_auth_headers(user))

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert user_repository.get_by_id(user.id) is None

    def test_refuses_to_delete_a_superuser_account(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        response = db_client.delete(f"{USERS}/me", headers=make_auth_headers(make_user(is_superuser=True)))

        assert response.status_code == status.HTTP_400_BAD_REQUEST


class TestUsers:
    def test_lists_one_page_of_users(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        admin = make_user(is_superuser=True)
        make_user()

        response = db_client.get(USERS, headers=make_auth_headers(admin), params={"skip": 0, "limit": 1})

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert len(body["data"]) == 1
        assert body["count"] >= 2

    def test_caps_the_page_size(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        admin = make_user(is_superuser=True)

        response = db_client.get(USERS, headers=make_auth_headers(admin), params={"limit": 101})

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    def test_refuses_a_negative_skip(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        admin = make_user(is_superuser=True)

        response = db_client.get(USERS, headers=make_auth_headers(admin), params={"skip": -1})

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    def test_needs_a_superuser(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        user = make_user()
        headers = make_auth_headers(user)

        assert db_client.get(USERS, headers=headers).status_code == status.HTTP_403_FORBIDDEN
        assert db_client.get(f"{USERS}/{user.id}", headers=headers).status_code == status.HTTP_403_FORBIDDEN
        assert db_client.patch(f"{USERS}/{user.id}", headers=headers, json={}).status_code == status.HTTP_403_FORBIDDEN
        assert db_client.delete(f"{USERS}/{user.id}", headers=headers).status_code == status.HTTP_403_FORBIDDEN

    def test_returns_one_user(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        user = make_user()

        response = db_client.get(f"{USERS}/{user.id}", headers=make_auth_headers(make_user(is_superuser=True)))

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["id"] == str(user.id)

    def test_refuses_an_unknown_user(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        response = db_client.get(f"{USERS}/{uuid.uuid4()}", headers=make_auth_headers(make_user(is_superuser=True)))

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_changes_a_user(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        user = make_user()

        response = db_client.patch(
            f"{USERS}/{user.id}",
            headers=make_auth_headers(make_user(is_superuser=True)),
            json={"is_active": False, "is_superuser": True},
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["is_active"] is False
        assert response.json()["is_superuser"] is True

    def test_refuses_to_demote_yourself(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        admin = make_user(is_superuser=True)

        response = db_client.patch(
            f"{USERS}/{admin.id}", headers=make_auth_headers(admin), json={"is_superuser": False}
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_deletes_a_user(
        self,
        db_client: TestClient,
        make_user: MakeUser,
        make_auth_headers: MakeAuthHeaders,
        user_repository: UserRepository,
    ) -> None:
        user = make_user()

        response = db_client.delete(f"{USERS}/{user.id}", headers=make_auth_headers(make_user(is_superuser=True)))

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert user_repository.get_by_id(user.id) is None

    def test_refuses_to_delete_yourself(
        self, db_client: TestClient, make_user: MakeUser, make_auth_headers: MakeAuthHeaders
    ) -> None:
        admin = make_user(is_superuser=True)

        response = db_client.delete(f"{USERS}/{admin.id}", headers=make_auth_headers(admin))

        assert response.status_code == status.HTTP_400_BAD_REQUEST
