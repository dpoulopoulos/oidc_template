import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from pydantic import EmailStr
from sqlalchemy import CheckConstraint, event
from sqlmodel import Field, Relationship, SQLModel

from .mixins import CreatedAtMixin, PrimaryKeyMixin, UpdatedAtMixin

if TYPE_CHECKING:
    from .identity import Identity

EMAIL_MAX_LENGTH = 255
NAME_MAX_LENGTH = 255
URL_MAX_LENGTH = 2048


class UserBase(SQLModel):
    """The fields that the user table and its public schema share."""

    email: EmailStr = Field(max_length=EMAIL_MAX_LENGTH)
    full_name: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)
    avatar_url: str | None = Field(default=None, max_length=URL_MAX_LENGTH)
    is_active: bool = True
    is_superuser: bool = False


class User(UserBase, PrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, table=True):
    """A person who can sign in. There is no password: the OAuth providers prove who the user is."""

    __table_args__ = (
        # The application stores emails in lowercase (see below). The check keeps that true for
        # rows written with SQL too, so the unique email index also ignores letter case.
        CheckConstraint("email = lower(email)", name="ck_user_email_lowercase"),
    )

    email: EmailStr = Field(max_length=EMAIL_MAX_LENGTH, unique=True, index=True)

    # The database deletes the identities of a deleted user (ON DELETE CASCADE), so the ORM
    # does not load them first.
    identities: list["Identity"] = Relationship(back_populates="user", cascade_delete=True, passive_deletes=True)


@event.listens_for(User, "before_insert")
@event.listens_for(User, "before_update")
def _lowercase_email(_mapper: Any, _connection: Any, user: User) -> None:
    """Store the email in lowercase.

    This runs at flush time. SQLModel table models skip Pydantic validation, and SQLAlchemy
    attribute validators do not run on them either.

    Args:
        _mapper: The User mapper.
        _connection: The connection that runs the flush.
        user: The user being written.
    """
    user.email = user.email.lower()


class UserPublic(UserBase):
    """A user, as the API returns it."""

    id: uuid.UUID
    created_at: datetime


class UsersPublic(SQLModel):
    """One page of users, and the total number of users."""

    data: list[UserPublic]
    count: int


class UserUpdateMe(SQLModel):
    """The fields that users can change on their own account. The provider owns the email."""

    full_name: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)


class UserUpdate(SQLModel):
    """The fields that a superuser can change on any account."""

    full_name: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)
    is_active: bool | None = None
    is_superuser: bool | None = None
