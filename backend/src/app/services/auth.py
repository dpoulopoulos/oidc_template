import uuid

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.core.security import TokenType, create_link_code, create_session_token, decode_link_code, decode_token
from app.exceptions import AuthenticationError, IdentityInUseError
from app.models import Identity, OAuthProvider, OAuthUserInfo, User
from app.repositories import IdentityRepository, UserRepository


class AuthService:
    """Sign users in with a provider's profile, and swap login codes for session tokens."""

    def __init__(self, session: Session) -> None:
        """Initialize the service.

        Args:
            session: The database session. The service commits it.
        """
        self.session = session
        self.users = UserRepository(session)
        self.identities = IdentityRepository(session)

    def sign_in(self, provider: OAuthProvider, info: OAuthUserInfo) -> User:
        """Find or create the user for a provider's verified profile.

        The identity (provider and subject) is the first match. If there is none, the identity is linked
        to the user with the same email, or to a new user. Linking by email needs authoritative emails on
        both sides (see _can_link_by_email). Otherwise the user must link the identity from a session.

        Args:
            provider: The provider that signed the user in.
            info: The profile from the provider's ID token.

        Returns:
            The signed-in user.

        Raises:
            AuthenticationError: If the email is not verified, the email matches a user that the identity
                may not join, the user is inactive, or a concurrent sign-in created the same user or
                identity first. Nothing is written.
        """
        if not info.email_verified:
            raise AuthenticationError

        try:
            user = self._find_or_link_user(provider, info)
            self.session.commit()
        except IntegrityError as exc:
            # A concurrent sign-in for the same account or email committed first. Its rows are safe; this
            # one fails, and the user can sign in again.
            self.session.rollback()
            raise AuthenticationError from exc
        self.users.refresh(user)
        return user

    def _find_or_link_user(self, provider: OAuthProvider, info: OAuthUserInfo) -> User:
        """Find the user of a profile, and stage the identity changes. Does not commit.

        Args:
            provider: The provider that signed the user in.
            info: The profile from the provider's ID token, with a verified email.

        Returns:
            The user.

        Raises:
            AuthenticationError: If the email matches a user that the identity may not join, or the user is
                inactive.
            sqlalchemy.exc.IntegrityError: If a concurrent sign-in created the same user or identity.
        """
        identity = self.identities.get_by_provider_subject(provider, info.subject)
        if identity is not None:
            self._check_active(identity.user)
            # The provider owns the identity's email, so keep it up to date.
            identity.email = info.email
            identity.email_authoritative = info.email_authoritative
            self.identities.add(identity)
            return identity.user

        existing = self.users.get_by_email(info.email)
        if existing is not None and not self._can_link_by_email(existing, info):
            raise AuthenticationError
        user = existing or self._create_user(info)
        self._check_active(user)
        self.identities.add(
            Identity(
                user_id=user.id,
                provider=provider,
                provider_subject=info.subject,
                email=info.email,
                email_authoritative=info.email_authoritative,
            )
        )
        return user

    def _can_link_by_email(self, user: User, info: OAuthUserInfo) -> bool:
        """Tell whether a new identity may join a user only because the emails match.

        Both sides must prove the mailbox owner. The new profile must have an authoritative email, or the
        mailbox may have a new owner since the provider checked it. And every identity of the user must
        have had an authoritative email, or someone may have made the account with a stale mailbox
        before its real owner arrived.

        Args:
            user: The user with the same email.
            info: The new profile.

        Returns:
            True if the identity may be linked to the user.
        """
        return info.email_authoritative and all(
            identity.email_authoritative for identity in self.identities.list_by_user(user.id)
        )

    def exchange_login_code(self, code: str) -> str:
        """Swap a login code for a session token.

        Args:
            code: The login code from the callback redirect.

        Returns:
            A new session token for the code's user.

        Raises:
            AuthenticationError: If the code is not a valid login code, or its user no longer exists or
                is inactive.
        """
        user = self._active_user(decode_token(code, TokenType.LOGIN_CODE))
        return create_session_token(user.id)

    def get_session_user(self, token: str) -> User:
        """Find the user of a session token. Runs on every request that needs a signed-in user.

        The user is read from the database each time, so deleting or deactivating a user ends their
        sessions at once.

        Args:
            token: The session token from the Authorization header.

        Returns:
            The user.

        Raises:
            AuthenticationError: If the token is not a valid session token, or its user no longer exists
                or is inactive.
        """
        return self._active_user(decode_token(token, TokenType.SESSION))

    def _active_user(self, user_id: uuid.UUID) -> User:
        """Load a user that must exist and be active.

        Args:
            user_id: The user's ID, from a checked token.

        Returns:
            The user.

        Raises:
            AuthenticationError: If the user does not exist or is inactive.
        """
        user = self.users.get_by_id(user_id)
        if user is None:
            raise AuthenticationError
        self._check_active(user)
        return user

    def issue_link_code(self, user_id: uuid.UUID, provider: OAuthProvider, info: OAuthUserInfo) -> str:
        """Create the link code that the callback gives the frontend after a link.

        Args:
            user_id: The user who started the link, from the session cookie.
            provider: The provider of the new identity.
            info: The profile from the provider's ID token.

        Returns:
            The link code.

        Raises:
            AuthenticationError: If the email is not verified.
        """
        if not info.email_verified:
            raise AuthenticationError
        return create_link_code(user_id, provider, info)

    def confirm_link(self, user: User, code: str) -> Identity:
        """Add the identity in a link code to the signed-in user.

        Explicit linking needs no matching or authoritative email: the user proved both accounts.

        Args:
            user: The signed-in user, from the Bearer token.
            code: The link code from the callback redirect.

        Returns:
            The linked identity.

        Raises:
            AuthenticationError: If the code is not a valid link code, or another user started the link.
                The second case is linking CSRF: someone sent this browser a link they started.
            IdentityInUseError: If the provider account is linked to another user.
        """
        link = decode_link_code(code)
        if link.user_id != user.id:
            raise AuthenticationError

        identity = self.identities.get_by_provider_subject(link.provider, link.provider_subject)
        if identity is not None and identity.user_id != user.id:
            raise IdentityInUseError(link.provider.value)
        if identity is None:
            identity = Identity(
                user_id=user.id,
                provider=link.provider,
                provider_subject=link.provider_subject,
                email=link.email,
                email_authoritative=link.email_authoritative,
            )
        else:
            identity.email = link.email
            identity.email_authoritative = link.email_authoritative

        try:
            self.identities.add(identity)
            self.session.commit()
        except IntegrityError as exc:
            # A concurrent sign-in or link for the same account committed first.
            self.session.rollback()
            raise IdentityInUseError(link.provider.value) from exc
        self.identities.refresh(identity)
        return identity

    def _create_user(self, info: OAuthUserInfo) -> User:
        """Create a user from a provider's profile. Flushes, but does not commit.

        Args:
            info: The profile.

        Returns:
            The new user.
        """
        return self.users.save(User(email=info.email, full_name=info.full_name, avatar_url=info.avatar_url))

    @staticmethod
    def _check_active(user: User) -> None:
        """Refuse an inactive user.

        Args:
            user: The user.

        Raises:
            AuthenticationError: If the user is inactive.
        """
        if not user.is_active:
            raise AuthenticationError
