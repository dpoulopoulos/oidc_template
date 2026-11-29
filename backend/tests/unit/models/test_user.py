from collections.abc import Callable

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.models import User, UserPublic, UserUpdate, UserUpdateMe

MakeUser = Callable[..., User]


def stored_email(db_session: Session, user: User) -> str:
    """Read the email column as the database holds it, past the session's identity map."""
    query = text('SELECT email FROM "user" WHERE id = :id')
    return str(db_session.connection().execute(query, {"id": user.id}).scalar_one())


def test_a_new_user_is_active_and_not_a_superuser(make_user: MakeUser) -> None:
    user = make_user()

    assert user.is_active is True
    assert user.is_superuser is False
    assert user.created_at is not None


def test_the_email_is_stored_in_lowercase(make_user: MakeUser, db_session: Session) -> None:
    user = make_user(email="Ada.Lovelace@Example.COM")

    assert user.email == "ada.lovelace@example.com"
    assert stored_email(db_session, user) == "ada.lovelace@example.com"


def test_a_changed_email_is_stored_in_lowercase(make_user: MakeUser, db_session: Session) -> None:
    user = make_user()

    user.email = "New.Address@Example.COM"
    db_session.flush()

    assert stored_email(db_session, user) == "new.address@example.com"


def test_the_database_rejects_an_email_with_uppercase_letters(db_session: Session) -> None:
    with pytest.raises(IntegrityError, match="ck_user_email_lowercase"):
        db_session.connection().execute(
            text(
                'INSERT INTO "user" (id, email, is_active, is_superuser) '
                "VALUES (gen_random_uuid(), 'Ada@example.com', true, false)"
            )
        )


def test_the_email_is_unique(make_user: MakeUser) -> None:
    make_user(email="ada@example.com")

    with pytest.raises(IntegrityError):
        make_user(email="ada@example.com")


def test_the_email_is_unique_whatever_the_letter_case(make_user: MakeUser) -> None:
    make_user(email="ada@example.com")

    with pytest.raises(IntegrityError):
        make_user(email="ADA@example.com")


def test_the_public_schema_reads_a_user(make_user: MakeUser) -> None:
    user = make_user(email="ada@example.com", full_name="Ada Lovelace")

    public = UserPublic.model_validate(user)

    assert public.id == user.id
    assert public.email == "ada@example.com"
    assert public.full_name == "Ada Lovelace"


def test_a_user_can_change_only_their_name() -> None:
    assert set(UserUpdateMe.model_fields) == {"full_name"}


def test_an_admin_update_does_not_change_the_email() -> None:
    assert set(UserUpdate.model_fields) == {"full_name", "is_active", "is_superuser"}


def test_the_name_has_a_maximum_length() -> None:
    with pytest.raises(ValidationError):
        UserUpdateMe(full_name="a" * 256)
