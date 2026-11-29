import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from pydantic import EmailStr
from sqlalchemy import Enum, UniqueConstraint, false
from sqlmodel import Field, Relationship, SQLModel

from .mixins import CreatedAtMixin, PrimaryKeyMixin, UpdatedAtMixin
from .user import EMAIL_MAX_LENGTH, NAME_MAX_LENGTH, URL_MAX_LENGTH

if TYPE_CHECKING:
    from .user import User

SUBJECT_MAX_LENGTH = 255


class OAuthProvider(StrEnum):
    """The OAuth providers that users can sign in with."""

    GOOGLE = "google"


class Identity(PrimaryKeyMixin, CreatedAtMixin, UpdatedAtMixin, SQLModel, table=True):
    """One user's account at one provider. A user can sign in with many identities."""

    __table_args__ = (
        # The provider's subject is its stable ID for the account. Emails can change.
        UniqueConstraint("provider", "provider_subject", name="uq_identity_provider_subject"),
    )

    user_id: uuid.UUID = Field(foreign_key="user.id", ondelete="CASCADE", index=True)
    # Stored by value ("google"), so the database labels match the API.
    provider: OAuthProvider = Field(
        sa_type=Enum(
            OAuthProvider, name="oauth_provider", values_callable=lambda enum: [member.value for member in enum]
        )
    )
    provider_subject: str = Field(max_length=SUBJECT_MAX_LENGTH)
    # The email that the provider reported at the last sign-in.
    email: EmailStr = Field(max_length=EMAIL_MAX_LENGTH)
    # Whether the provider was authoritative for that email (see OAuthUserInfo). Sign-in links a new
    # identity to a user by email only when all of the user's identities were authoritative. The server
    # default also fills the rows that existed before this column.
    email_authoritative: bool = Field(default=False, sa_column_kwargs={"server_default": false()})

    user: "User" = Relationship(back_populates="identities")


class IdentityPublic(SQLModel):
    """An identity, as the API returns it. The provider's subject stays private."""

    id: uuid.UUID
    provider: OAuthProvider
    email: EmailStr
    created_at: datetime


class OAuthUserInfo(SQLModel):
    """The profile that every provider returns after a sign-in."""

    subject: str = Field(max_length=SUBJECT_MAX_LENGTH)
    email: EmailStr
    email_verified: bool
    full_name: str | None = Field(default=None, max_length=NAME_MAX_LENGTH)
    avatar_url: str | None = Field(default=None, max_length=URL_MAX_LENGTH)
    # True only when the provider owns the email's domain. A verified email at another domain only shows
    # that the user owned the mailbox when the provider checked it: the mailbox can have a new owner now.
    email_authoritative: bool = False
