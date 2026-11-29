from collections.abc import Callable

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models import Identity, IdentityPublic, OAuthProvider, OAuthUserInfo, User

MakeUser = Callable[..., User]
MakeIdentity = Callable[..., Identity]


def test_the_provider_is_stored_by_its_value(make_identity: MakeIdentity, db_session: Session) -> None:
    identity = make_identity(provider=OAuthProvider.GOOGLE)

    query = text("SELECT provider FROM identity WHERE id = :id")
    provider = db_session.connection().execute(query, {"id": identity.id}).scalar_one()

    assert provider == "google"


def test_the_provider_and_subject_pair_is_unique(make_user: MakeUser, make_identity: MakeIdentity) -> None:
    make_identity(provider_subject="google-123")

    with pytest.raises(IntegrityError, match="uq_identity_provider_subject"):
        make_identity(user=make_user(), provider_subject="google-123")


def test_a_user_can_have_many_identities(make_user: MakeUser, make_identity: MakeIdentity) -> None:
    user = make_user()
    first = make_identity(user=user)
    second = make_identity(user=user)

    assert {identity.id for identity in user.identities} == {first.id, second.id}
    assert first.user == user


def test_the_email_is_not_authoritative_by_default(make_identity: MakeIdentity) -> None:
    assert make_identity().email_authoritative is False


def test_a_row_written_with_sql_is_not_authoritative(make_user: MakeUser, db_session: Session) -> None:
    user = make_user()

    query = text(
        "INSERT INTO identity (id, user_id, provider, provider_subject, email) "
        "VALUES (gen_random_uuid(), :user_id, 'google', 'google-sql', 'ada@example.com') "
        "RETURNING email_authoritative"
    )
    authoritative = db_session.connection().execute(query, {"user_id": user.id}).scalar_one()

    assert authoritative is False


def test_an_identity_needs_an_existing_user(db_session: Session) -> None:
    with pytest.raises(IntegrityError):
        db_session.connection().execute(
            text(
                "INSERT INTO identity (id, user_id, provider, provider_subject, email) "
                "VALUES (gen_random_uuid(), gen_random_uuid(), 'google', 'google-123', 'ada@example.com')"
            )
        )


def test_deleting_a_user_deletes_their_identities(
    make_user: MakeUser, make_identity: MakeIdentity, db_session: Session
) -> None:
    user = make_user()
    identity_id = make_identity(user=user).id

    db_session.delete(user)
    db_session.flush()
    db_session.expire_all()

    assert db_session.exec(select(Identity).where(Identity.id == identity_id)).first() is None


def test_the_database_deletes_the_identities_of_a_deleted_user(
    make_user: MakeUser, make_identity: MakeIdentity, db_session: Session
) -> None:
    user = make_user()
    identity_id = make_identity(user=user).id

    # Delete with SQL only, so the ON DELETE CASCADE rule does the work, not the ORM.
    db_session.connection().execute(text('DELETE FROM "user" WHERE id = :id'), {"id": user.id})
    db_session.expire_all()

    assert db_session.exec(select(Identity).where(Identity.id == identity_id)).first() is None


def test_the_public_schema_does_not_show_the_provider_subject(make_identity: MakeIdentity) -> None:
    public = IdentityPublic.model_validate(make_identity())

    assert public.provider == OAuthProvider.GOOGLE
    assert "provider_subject" not in public.model_dump()


def test_the_user_info_needs_a_valid_email() -> None:
    with pytest.raises(ValidationError):
        OAuthUserInfo(subject="google-123", email="not-an-email", email_verified=True)
