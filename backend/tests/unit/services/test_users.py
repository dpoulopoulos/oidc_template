import uuid
from collections.abc import Callable

import pytest

from app.exceptions import NotFoundError, ValidationError
from app.models import Identity, User, UserUpdate, UserUpdateMe
from app.repositories import IdentityRepository, UserRepository
from app.services import UserService

MakeUser = Callable[..., User]
MakeIdentity = Callable[..., Identity]


class TestGetUser:
    def test_returns_the_user(self, user_service: UserService, make_user: MakeUser) -> None:
        user = make_user()

        assert user_service.get_user(user.id).id == user.id

    def test_refuses_an_unknown_user(self, user_service: UserService) -> None:
        with pytest.raises(NotFoundError):
            user_service.get_user(uuid.uuid4())


class TestListUsers:
    def test_returns_one_page_and_the_total(
        self, user_service: UserService, make_user: MakeUser, user_repository: UserRepository
    ) -> None:
        for _ in range(3):
            make_user()
        _, total = user_repository.get_all_paginated(skip=0, limit=1)

        page = user_service.list_users(skip=1, limit=2)

        assert len(page.data) == 2
        assert page.count == total


class TestListIdentities:
    def test_returns_the_identities_of_the_user(
        self, user_service: UserService, make_user: MakeUser, make_identity: MakeIdentity
    ) -> None:
        user = make_user()
        identity = make_identity(user=user)
        make_identity()

        assert [found.id for found in user_service.list_identities(user)] == [identity.id]


class TestUpdateMe:
    def test_changes_the_name(self, user_service: UserService, make_user: MakeUser) -> None:
        user = make_user(full_name="Ada")

        updated = user_service.update_me(user, UserUpdateMe(full_name="Ada Lovelace"))

        assert updated.full_name == "Ada Lovelace"

    def test_keeps_the_name_when_it_is_not_sent(self, user_service: UserService, make_user: MakeUser) -> None:
        user = make_user(full_name="Ada")

        updated = user_service.update_me(user, UserUpdateMe())

        assert updated.full_name == "Ada"


class TestUpdateUser:
    def test_changes_the_sent_fields(self, user_service: UserService, make_user: MakeUser) -> None:
        actor = make_user(is_superuser=True)
        user = make_user(full_name="Ada")

        updated = user_service.update_user(actor, user.id, UserUpdate(is_active=False, is_superuser=True))

        assert updated.is_active is False
        assert updated.is_superuser is True
        assert updated.full_name == "Ada"

    def test_treats_a_null_flag_as_no_change(self, user_service: UserService, make_user: MakeUser) -> None:
        actor = make_user(is_superuser=True)
        user = make_user()

        updated = user_service.update_user(actor, user.id, UserUpdate(is_active=None, full_name="Ada"))

        assert updated.is_active is True
        assert updated.full_name == "Ada"

    def test_lets_a_superuser_change_their_own_name(self, user_service: UserService, make_user: MakeUser) -> None:
        actor = make_user(is_superuser=True)

        updated = user_service.update_user(actor, actor.id, UserUpdate(full_name="Ada", is_active=True))

        assert updated.full_name == "Ada"

    @pytest.mark.parametrize("update", [UserUpdate(is_active=False), UserUpdate(is_superuser=False)])
    def test_refuses_to_deactivate_or_demote_yourself(
        self, user_service: UserService, make_user: MakeUser, update: UserUpdate
    ) -> None:
        actor = make_user(is_superuser=True)

        with pytest.raises(ValidationError):
            user_service.update_user(actor, actor.id, update)

        assert actor.is_active is True
        assert actor.is_superuser is True

    def test_refuses_an_unknown_user(self, user_service: UserService, make_user: MakeUser) -> None:
        with pytest.raises(NotFoundError):
            user_service.update_user(make_user(is_superuser=True), uuid.uuid4(), UserUpdate(full_name="Ada"))


class TestDeleteMe:
    def test_deletes_the_user_and_their_identities(
        self,
        user_service: UserService,
        make_identity: MakeIdentity,
        user_repository: UserRepository,
        identity_repository: IdentityRepository,
    ) -> None:
        identity = make_identity()
        user = identity.user

        user_service.delete_me(user)

        assert user_repository.get_by_id(user.id) is None
        assert identity_repository.list_by_user(user.id) == []

    def test_refuses_a_superuser(
        self, user_service: UserService, make_user: MakeUser, user_repository: UserRepository
    ) -> None:
        user = make_user(is_superuser=True)

        with pytest.raises(ValidationError):
            user_service.delete_me(user)

        assert user_repository.get_by_id(user.id) is not None


class TestDeleteUser:
    def test_deletes_the_user(
        self, user_service: UserService, make_user: MakeUser, user_repository: UserRepository
    ) -> None:
        user = make_user()

        user_service.delete_user(make_user(is_superuser=True), user.id)

        assert user_repository.get_by_id(user.id) is None

    def test_refuses_to_delete_yourself(
        self, user_service: UserService, make_user: MakeUser, user_repository: UserRepository
    ) -> None:
        actor = make_user(is_superuser=True)

        with pytest.raises(ValidationError):
            user_service.delete_user(actor, actor.id)

        assert user_repository.get_by_id(actor.id) is not None

    def test_refuses_an_unknown_user(self, user_service: UserService, make_user: MakeUser) -> None:
        with pytest.raises(NotFoundError):
            user_service.delete_user(make_user(is_superuser=True), uuid.uuid4())
