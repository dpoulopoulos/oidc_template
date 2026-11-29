from uuid import UUID

from sqlmodel import Session, col, select

from app.models import Identity, OAuthProvider

from .base import BaseRepository


class IdentityRepository(BaseRepository[Identity]):
    """Read and write the links between users and provider accounts."""

    def __init__(self, session: Session) -> None:
        """Initialize the repository.

        Args:
            session: The database session.
        """
        super().__init__(session=session, model_class=Identity)

    def get_by_provider_subject(self, provider: OAuthProvider, subject: str) -> Identity | None:
        """Get the identity for one provider account.

        Args:
            provider: The provider.
            subject: The provider's stable ID for the account.

        Returns:
            The identity, or None if no user has linked this account yet.
        """
        query = select(Identity).where(Identity.provider == provider, Identity.provider_subject == subject)
        return self.session.exec(query).first()

    def list_by_user(self, user_id: UUID) -> list[Identity]:
        """Get every identity of one user, oldest first.

        Args:
            user_id: The user's ID.

        Returns:
            The user's identities. The list is empty if the user has none.
        """
        query = select(Identity).where(Identity.user_id == user_id).order_by(col(Identity.created_at), col(Identity.id))
        return list(self.session.exec(query).all())
