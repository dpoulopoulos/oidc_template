from sqlmodel import Session, col, func, select

from app.models import User

from .base import BaseRepository


class UserRepository(BaseRepository[User]):
    """Read and write users."""

    def __init__(self, session: Session) -> None:
        """Initialize the repository.

        Args:
            session: The database session.
        """
        super().__init__(session=session, model_class=User)

    def get_by_email(self, email: str) -> User | None:
        """Get a user by email, ignoring letter case.

        Emails are stored in lowercase, so a lowercase lookup uses the unique email index.

        Args:
            email: The email, in any letter case.

        Returns:
            The user, or None if no user has this email.
        """
        return self.session.exec(select(User).where(User.email == email.lower())).first()

    def get_all_paginated(self, skip: int, limit: int) -> tuple[list[User], int]:
        """Get one page of users, oldest first, and the total number of users.

        Args:
            skip: The number of users to skip.
            limit: The largest number of users to return.

        Returns:
            The users on the page, and the total number of users.
        """
        count = self.session.exec(select(func.count()).select_from(User)).one()
        # The ID breaks ties, so every user appears on exactly one page.
        query = select(User).order_by(col(User.created_at), col(User.id)).offset(skip).limit(limit)
        return list(self.session.exec(query).all()), count
