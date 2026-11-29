import uuid

from sqlmodel import Session

from app.exceptions import NotFoundError, ValidationError
from app.models import Identity, User, UserPublic, UsersPublic, UserUpdate, UserUpdateMe
from app.repositories import IdentityRepository, UserRepository

# These columns cannot be null, so a null in an update means "no change".
NON_NULL_FLAGS = ("is_active", "is_superuser")


class UserService:
    """Read and manage users.

    A superuser cannot deactivate, demote or delete their own account, so the last superuser cannot lock
    everyone out.
    """

    def __init__(self, session: Session) -> None:
        """Initialize the service.

        Args:
            session: The database session. The service commits it.
        """
        self.session = session
        self.users = UserRepository(session)
        self.identities = IdentityRepository(session)

    def get_user(self, user_id: uuid.UUID) -> User:
        """Get a user.

        Args:
            user_id: The user's ID.

        Returns:
            The user.

        Raises:
            NotFoundError: If the user does not exist.
        """
        user = self.users.get_by_id(user_id)
        if user is None:
            raise NotFoundError("User")
        return user

    def list_users(self, skip: int, limit: int) -> UsersPublic:
        """Get one page of users, oldest first.

        Args:
            skip: The number of users to skip.
            limit: The largest number of users to return.

        Returns:
            The users on the page, and the total number of users.
        """
        users, count = self.users.get_all_paginated(skip=skip, limit=limit)
        return UsersPublic(data=[UserPublic.model_validate(user) for user in users], count=count)

    def list_identities(self, user: User) -> list[Identity]:
        """Get the provider accounts linked to a user.

        Args:
            user: The user.

        Returns:
            The user's identities, oldest first.
        """
        return self.identities.list_by_user(user.id)

    def update_me(self, user: User, update: UserUpdateMe) -> User:
        """Change the signed-in user's own account.

        Args:
            user: The signed-in user.
            update: The fields to change. Fields that are not sent keep their value.

        Returns:
            The updated user.
        """
        return self._apply(user, update.model_dump(exclude_unset=True))

    def update_user(self, actor: User, user_id: uuid.UUID, update: UserUpdate) -> User:
        """Change any user's account, as a superuser.

        Args:
            actor: The superuser who makes the change.
            user_id: The ID of the user to change.
            update: The fields to change. Fields that are not sent, and flags sent as null, keep their value.

        Returns:
            The updated user.

        Raises:
            NotFoundError: If the user does not exist.
            ValidationError: If the superuser tries to deactivate or demote themselves.
        """
        user = self.get_user(user_id)
        changes = update.model_dump(exclude_unset=True)
        for flag in NON_NULL_FLAGS:
            if flag in changes and changes[flag] is None:
                del changes[flag]
        if user.id == actor.id and (changes.get("is_active") is False or changes.get("is_superuser") is False):
            raise ValidationError("You cannot deactivate or demote your own account.")
        return self._apply(user, changes)

    def delete_me(self, user: User) -> None:
        """Delete the signed-in user's own account, and its identities.

        Args:
            user: The signed-in user.

        Raises:
            ValidationError: If the user is a superuser.
        """
        if user.is_superuser:
            raise ValidationError("A superuser cannot delete their own account.")
        self._delete(user)

    def delete_user(self, actor: User, user_id: uuid.UUID) -> None:
        """Delete any user's account, and its identities, as a superuser.

        Args:
            actor: The superuser who deletes the account.
            user_id: The ID of the user to delete.

        Raises:
            NotFoundError: If the user does not exist.
            ValidationError: If the superuser tries to delete themselves.
        """
        user = self.get_user(user_id)
        if user.id == actor.id:
            raise ValidationError("A superuser cannot delete their own account.")
        self._delete(user)

    def _apply(self, user: User, changes: dict[str, object]) -> User:
        """Write changes to a user, and commit.

        Args:
            user: The user.
            changes: The new values, by field name.

        Returns:
            The updated user.
        """
        user.sqlmodel_update(changes)
        self.users.add(user)
        self.session.commit()
        self.users.refresh(user)
        return user

    def _delete(self, user: User) -> None:
        """Delete a user, and commit. The database deletes the user's identities.

        Args:
            user: The user.
        """
        self.users.delete(user)
        self.session.commit()
