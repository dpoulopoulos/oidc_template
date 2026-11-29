from collections.abc import Callable

from app.models import Identity, OAuthProvider, User
from app.repositories import IdentityRepository

MakeUser = Callable[..., User]
MakeIdentity = Callable[..., Identity]


def test_get_by_provider_subject_finds_the_identity(
    identity_repository: IdentityRepository, make_identity: MakeIdentity
) -> None:
    identity = make_identity(provider_subject="google-123")

    assert identity_repository.get_by_provider_subject(OAuthProvider.GOOGLE, "google-123") == identity


def test_get_by_provider_subject_returns_none_when_missing(
    identity_repository: IdentityRepository, make_identity: MakeIdentity
) -> None:
    make_identity(provider_subject="google-123")

    assert identity_repository.get_by_provider_subject(OAuthProvider.GOOGLE, "google-456") is None


def test_list_by_user_returns_only_that_users_identities(
    identity_repository: IdentityRepository, make_user: MakeUser, make_identity: MakeIdentity
) -> None:
    user = make_user()
    identities = [make_identity(user=user), make_identity(user=user)]
    make_identity()

    assert identity_repository.list_by_user(user.id) == identities


def test_list_by_user_returns_an_empty_list_for_a_user_without_identities(
    identity_repository: IdentityRepository, make_user: MakeUser
) -> None:
    assert identity_repository.list_by_user(make_user().id) == []
