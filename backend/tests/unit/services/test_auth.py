from collections.abc import Callable
from datetime import timedelta

import pytest
from sqlmodel import Session

from app.core.security import (
    TokenType,
    create_link_code,
    create_login_code,
    create_session_token,
    create_token,
    decode_link_code,
    decode_token,
)
from app.exceptions import AuthenticationError, IdentityInUseError
from app.models import Identity, OAuthProvider, OAuthUserInfo, User
from app.repositories import IdentityRepository, UserRepository
from app.services import AuthService

MakeUser = Callable[..., User]
MakeIdentity = Callable[..., Identity]
MakeUserInfo = Callable[..., OAuthUserInfo]


class TestSignIn:
    def test_creates_a_user_and_an_identity(
        self,
        auth_service: AuthService,
        make_user_info: MakeUserInfo,
        identity_repository: IdentityRepository,
    ) -> None:
        info = make_user_info(full_name="Ada Lovelace", avatar_url="https://example.com/ada.png")

        user = auth_service.sign_in(OAuthProvider.GOOGLE, info)

        assert user.email == info.email
        assert user.full_name == "Ada Lovelace"
        assert user.avatar_url == "https://example.com/ada.png"
        assert user.is_active is True
        assert user.is_superuser is False
        identity = identity_repository.get_by_provider_subject(OAuthProvider.GOOGLE, info.subject)
        assert identity is not None
        assert identity.user_id == user.id
        assert identity.email == info.email

    def test_uses_the_user_of_a_known_identity(
        self, auth_service: AuthService, make_user_info: MakeUserInfo, make_identity: MakeIdentity
    ) -> None:
        identity = make_identity()

        user = auth_service.sign_in(
            OAuthProvider.GOOGLE, make_user_info(subject=identity.provider_subject, email=identity.email)
        )

        assert user.id == identity.user_id

    def test_stores_the_new_email_of_a_known_identity(
        self, auth_service: AuthService, make_user_info: MakeUserInfo, make_identity: MakeIdentity
    ) -> None:
        identity = make_identity()

        user = auth_service.sign_in(
            OAuthProvider.GOOGLE, make_user_info(subject=identity.provider_subject, email="new@example.com")
        )

        assert identity.email == "new@example.com"
        # The provider owns the identity's email. The user's email does not change.
        assert user.email != "new@example.com"

    def test_links_a_new_identity_to_the_user_with_the_same_email(
        self,
        auth_service: AuthService,
        make_user_info: MakeUserInfo,
        make_user: MakeUser,
        identity_repository: IdentityRepository,
    ) -> None:
        existing = make_user(email="ada@example.com")

        user = auth_service.sign_in(OAuthProvider.GOOGLE, make_user_info(email="Ada@Example.com"))

        assert user.id == existing.id
        assert len(identity_repository.list_by_user(existing.id)) == 1

    def test_refuses_to_link_an_email_the_provider_is_not_authoritative_for(
        self,
        auth_service: AuthService,
        make_user_info: MakeUserInfo,
        make_user: MakeUser,
        identity_repository: IdentityRepository,
    ) -> None:
        # The mailbox may have a new owner since the provider verified it, so the email does not prove
        # that this person owns the existing account.
        existing = make_user()

        with pytest.raises(AuthenticationError):
            auth_service.sign_in(OAuthProvider.GOOGLE, make_user_info(email=existing.email, email_authoritative=False))

        assert identity_repository.list_by_user(existing.id) == []

    def test_creates_a_user_for_an_email_the_provider_is_not_authoritative_for(
        self, auth_service: AuthService, make_user_info: MakeUserInfo
    ) -> None:
        info = make_user_info(email_authoritative=False)

        user = auth_service.sign_in(OAuthProvider.GOOGLE, info)

        assert user.email == info.email

    @pytest.mark.parametrize("authoritative", [True, False])
    def test_stores_whether_the_email_was_authoritative(
        self,
        auth_service: AuthService,
        make_user_info: MakeUserInfo,
        identity_repository: IdentityRepository,
        authoritative: bool,
    ) -> None:
        info = make_user_info(email_authoritative=authoritative)

        auth_service.sign_in(OAuthProvider.GOOGLE, info)

        identity = identity_repository.get_by_provider_subject(OAuthProvider.GOOGLE, info.subject)
        assert identity is not None
        assert identity.email_authoritative is authoritative

    def test_updates_whether_the_email_of_a_known_identity_is_authoritative(
        self, auth_service: AuthService, make_user_info: MakeUserInfo, make_identity: MakeIdentity
    ) -> None:
        identity = make_identity(email_authoritative=False)

        auth_service.sign_in(OAuthProvider.GOOGLE, make_user_info(subject=identity.provider_subject))

        assert identity.email_authoritative is True

    def test_links_to_a_user_whose_identities_were_all_authoritative(
        self, auth_service: AuthService, make_user_info: MakeUserInfo, make_identity: MakeIdentity
    ) -> None:
        identity = make_identity(email_authoritative=True)

        user = auth_service.sign_in(OAuthProvider.GOOGLE, make_user_info(email=identity.email))

        assert user.id == identity.user_id

    def test_refuses_to_link_to_a_user_with_a_non_authoritative_identity(
        self,
        auth_service: AuthService,
        make_user_info: MakeUserInfo,
        make_identity: MakeIdentity,
        identity_repository: IdentityRepository,
    ) -> None:
        # The user may have signed up with a stale mailbox. An authoritative email now does not prove
        # that the same person made that account.
        identity = make_identity(email_authoritative=False)

        with pytest.raises(AuthenticationError):
            auth_service.sign_in(OAuthProvider.GOOGLE, make_user_info(email=identity.email))

        assert len(identity_repository.list_by_user(identity.user_id)) == 1

    def test_refuses_an_unverified_email(
        self, auth_service: AuthService, make_user_info: MakeUserInfo, user_repository: UserRepository
    ) -> None:
        info = make_user_info(email_verified=False)

        with pytest.raises(AuthenticationError):
            auth_service.sign_in(OAuthProvider.GOOGLE, info)

        assert user_repository.get_by_email(info.email) is None

    def test_does_not_link_an_unverified_email(
        self,
        auth_service: AuthService,
        make_user_info: MakeUserInfo,
        make_user: MakeUser,
        identity_repository: IdentityRepository,
    ) -> None:
        existing = make_user()

        with pytest.raises(AuthenticationError):
            auth_service.sign_in(OAuthProvider.GOOGLE, make_user_info(email=existing.email, email_verified=False))

        assert identity_repository.list_by_user(existing.id) == []

    def test_refuses_an_inactive_user_of_a_known_identity(
        self,
        auth_service: AuthService,
        make_user_info: MakeUserInfo,
        make_user: MakeUser,
        make_identity: MakeIdentity,
    ) -> None:
        identity = make_identity(user=make_user(is_active=False))

        with pytest.raises(AuthenticationError):
            auth_service.sign_in(OAuthProvider.GOOGLE, make_user_info(subject=identity.provider_subject))

    def test_refuses_to_link_an_inactive_user(
        self,
        auth_service: AuthService,
        make_user_info: MakeUserInfo,
        make_user: MakeUser,
        identity_repository: IdentityRepository,
    ) -> None:
        existing = make_user(is_active=False)

        with pytest.raises(AuthenticationError):
            auth_service.sign_in(OAuthProvider.GOOGLE, make_user_info(email=existing.email))

        assert identity_repository.list_by_user(existing.id) == []

    def test_refuses_an_identity_that_a_concurrent_sign_in_created(
        self,
        auth_service: AuthService,
        make_user_info: MakeUserInfo,
        make_identity: MakeIdentity,
        db_session: Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Another callback for the same account committed the identity after this one looked for it.
        identity = make_identity(email_authoritative=True)
        db_session.commit()
        monkeypatch.setattr(auth_service.identities, "get_by_provider_subject", lambda *_: None)

        with pytest.raises(AuthenticationError):
            auth_service.sign_in(
                OAuthProvider.GOOGLE, make_user_info(subject=identity.provider_subject, email=identity.email)
            )

        # The failed sign-in rolled back only its own changes, and the session still works.
        assert auth_service.identities.get_by_id(identity.id) is not None

    def test_refuses_a_user_that_a_concurrent_sign_in_created(
        self,
        auth_service: AuthService,
        make_user_info: MakeUserInfo,
        make_user: MakeUser,
        db_session: Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Another callback with the same email committed the user after this one looked for it.
        existing = make_user()
        db_session.commit()
        monkeypatch.setattr(auth_service.users, "get_by_email", lambda *_: None)

        with pytest.raises(AuthenticationError):
            auth_service.sign_in(OAuthProvider.GOOGLE, make_user_info(email=existing.email))

        assert auth_service.users.get_by_id(existing.id) is not None


class TestExchangeLoginCode:
    def test_returns_a_session_token_for_the_user(self, auth_service: AuthService, make_user: MakeUser) -> None:
        user = make_user()

        token = auth_service.exchange_login_code(create_login_code(user.id))

        assert decode_token(token, TokenType.SESSION) == user.id

    def test_refuses_an_expired_code(self, auth_service: AuthService, make_user: MakeUser) -> None:
        code = create_token(make_user().id, TokenType.LOGIN_CODE, timedelta(seconds=-1))

        with pytest.raises(AuthenticationError):
            auth_service.exchange_login_code(code)

    def test_refuses_a_session_token(self, auth_service: AuthService, make_user: MakeUser) -> None:
        with pytest.raises(AuthenticationError):
            auth_service.exchange_login_code(create_session_token(make_user().id))

    def test_refuses_a_code_for_a_deleted_user(
        self, auth_service: AuthService, make_user: MakeUser, user_repository: UserRepository
    ) -> None:
        user = make_user()
        code = create_login_code(user.id)
        user_repository.delete(user)
        user_repository.flush()

        with pytest.raises(AuthenticationError):
            auth_service.exchange_login_code(code)

    def test_refuses_a_code_for_an_inactive_user(self, auth_service: AuthService, make_user: MakeUser) -> None:
        code = create_login_code(make_user(is_active=False).id)

        with pytest.raises(AuthenticationError):
            auth_service.exchange_login_code(code)


class TestGetSessionUser:
    def test_returns_the_user_of_a_session_token(self, auth_service: AuthService, make_user: MakeUser) -> None:
        user = make_user()

        assert auth_service.get_session_user(create_session_token(user.id)).id == user.id

    def test_refuses_a_login_code(self, auth_service: AuthService, make_user: MakeUser) -> None:
        with pytest.raises(AuthenticationError):
            auth_service.get_session_user(create_login_code(make_user().id))

    def test_refuses_an_inactive_user(self, auth_service: AuthService, make_user: MakeUser) -> None:
        with pytest.raises(AuthenticationError):
            auth_service.get_session_user(create_session_token(make_user(is_active=False).id))


class TestIssueLinkCode:
    def test_carries_the_user_and_the_identity(
        self, auth_service: AuthService, make_user: MakeUser, make_user_info: MakeUserInfo
    ) -> None:
        user = make_user()
        info = make_user_info(email_authoritative=False)

        link = decode_link_code(auth_service.issue_link_code(user.id, OAuthProvider.GOOGLE, info))

        assert link.user_id == user.id
        assert link.provider_subject == info.subject
        assert link.email_authoritative is False

    def test_refuses_an_unverified_email(
        self, auth_service: AuthService, make_user: MakeUser, make_user_info: MakeUserInfo
    ) -> None:
        with pytest.raises(AuthenticationError):
            auth_service.issue_link_code(make_user().id, OAuthProvider.GOOGLE, make_user_info(email_verified=False))


class TestConfirmLink:
    def test_links_the_identity_to_the_user(
        self,
        auth_service: AuthService,
        make_user: MakeUser,
        make_user_info: MakeUserInfo,
        identity_repository: IdentityRepository,
    ) -> None:
        user = make_user()
        info = make_user_info(email="other@example.com", email_authoritative=False)

        identity = auth_service.confirm_link(user, create_link_code(user.id, OAuthProvider.GOOGLE, info))

        assert identity.user_id == user.id
        assert identity.provider_subject == info.subject
        assert identity.email == "other@example.com"
        assert identity.email_authoritative is False
        assert [found.id for found in identity_repository.list_by_user(user.id)] == [identity.id]

    def test_refuses_a_code_that_another_user_started(
        self,
        auth_service: AuthService,
        make_user: MakeUser,
        make_user_info: MakeUserInfo,
        identity_repository: IdentityRepository,
    ) -> None:
        # The code is in this browser, but someone else started the link: this is linking CSRF.
        user = make_user()
        code = create_link_code(make_user().id, OAuthProvider.GOOGLE, make_user_info())

        with pytest.raises(AuthenticationError):
            auth_service.confirm_link(user, code)

        assert identity_repository.list_by_user(user.id) == []

    def test_refuses_another_token_type(self, auth_service: AuthService, make_user: MakeUser) -> None:
        user = make_user()

        with pytest.raises(AuthenticationError):
            auth_service.confirm_link(user, create_login_code(user.id))

    def test_refuses_an_identity_linked_to_another_user(
        self,
        auth_service: AuthService,
        make_user: MakeUser,
        make_user_info: MakeUserInfo,
        make_identity: MakeIdentity,
    ) -> None:
        user = make_user()
        taken = make_identity()
        code = create_link_code(user.id, OAuthProvider.GOOGLE, make_user_info(subject=taken.provider_subject))

        with pytest.raises(IdentityInUseError):
            auth_service.confirm_link(user, code)

        assert taken.user_id != user.id

    def test_accepts_an_identity_the_user_already_has(
        self,
        auth_service: AuthService,
        make_user_info: MakeUserInfo,
        make_identity: MakeIdentity,
    ) -> None:
        identity = make_identity()
        info = make_user_info(subject=identity.provider_subject, email="new@example.com")

        linked = auth_service.confirm_link(
            identity.user, create_link_code(identity.user_id, OAuthProvider.GOOGLE, info)
        )

        assert linked.id == identity.id
        assert linked.email == "new@example.com"

    def test_refuses_an_identity_that_a_concurrent_link_created(
        self,
        auth_service: AuthService,
        make_user: MakeUser,
        make_user_info: MakeUserInfo,
        make_identity: MakeIdentity,
        db_session: Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        user = make_user()
        taken = make_identity()
        db_session.commit()
        monkeypatch.setattr(auth_service.identities, "get_by_provider_subject", lambda *_: None)
        code = create_link_code(user.id, OAuthProvider.GOOGLE, make_user_info(subject=taken.provider_subject))

        with pytest.raises(IdentityInUseError):
            auth_service.confirm_link(user, code)

        assert auth_service.identities.get_by_id(taken.id) is not None
