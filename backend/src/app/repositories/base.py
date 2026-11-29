from uuid import UUID

from sqlmodel import Session, SQLModel


class BaseRepository[T: SQLModel]:
    """Provide common database operations for one SQLModel table.

    Repositories add, flush and refresh, but never commit. The service layer owns the transaction,
    so one service call can change several tables and commit them together.
    """

    def __init__(self, session: Session, model_class: type[T]) -> None:
        """Initialize the repository.

        Args:
            session: The database session.
            model_class: The table model this repository manages.
        """
        self.session = session
        self.model_class = model_class

    def get_by_id(self, entity_id: UUID) -> T | None:
        """Get an entity by its primary key.

        Args:
            entity_id: The primary key.

        Returns:
            The entity, or None if it does not exist.
        """
        return self.session.get(self.model_class, entity_id)

    def add(self, entity: T) -> None:
        """Add an entity to the session, without flushing.

        Args:
            entity: The entity to add.
        """
        self.session.add(entity)

    def save(self, entity: T) -> T:
        """Add an entity, flush it and reload database-generated values. Does not commit.

        Args:
            entity: The entity to create or update.

        Returns:
            The same entity, refreshed from the database.
        """
        self.add(entity)
        self.flush()
        self.refresh(entity)
        return entity

    def delete(self, entity: T) -> None:
        """Mark an entity for deletion, without flushing.

        Args:
            entity: The entity to delete.
        """
        self.session.delete(entity)

    def flush(self) -> None:
        """Send pending changes to the database, inside the current transaction."""
        self.session.flush()

    def refresh(self, entity: T) -> None:
        """Reload an entity's state from the database.

        Args:
            entity: The entity to reload.
        """
        self.session.refresh(entity)
