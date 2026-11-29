import uuid
from datetime import datetime
from typing import Any

from sqlmodel import Session, select

from app.repositories import BaseRepository

# The Widget model is defined in conftest.py and reaches the tests through the widget_model fixture.
WidgetRepository = BaseRepository[Any]


def test_save_inserts_the_row_with_mixin_defaults(
    repository: WidgetRepository, widget_model: Any, db_session: Session
) -> None:
    widget = repository.save(widget_model(name="gear"))

    row = db_session.exec(select(widget_model).where(widget_model.id == widget.id)).one()
    assert row.name == "gear"
    assert isinstance(row.id, uuid.UUID)
    assert isinstance(row.created_at, datetime)
    assert row.updated_at is None


def test_save_on_an_existing_row_sets_updated_at(repository: WidgetRepository, widget_model: Any) -> None:
    widget = repository.save(widget_model(name="gear"))

    widget.name = "cog"
    widget = repository.save(widget)

    assert widget.name == "cog"
    assert widget.updated_at is not None


def test_save_does_not_commit(repository: WidgetRepository, widget_model: Any, db_session: Session) -> None:
    widget = repository.save(widget_model(name="gear"))
    widget_id = widget.id

    # Only uncommitted work is undone by a rollback.
    db_session.rollback()

    assert repository.get_by_id(widget_id) is None


def test_get_by_id_returns_the_row(repository: WidgetRepository, widget_model: Any) -> None:
    widget = repository.save(widget_model(name="gear"))

    assert repository.get_by_id(widget.id) == widget


def test_get_by_id_returns_none_when_missing(repository: WidgetRepository) -> None:
    assert repository.get_by_id(uuid.uuid4()) is None


def test_add_does_not_flush(repository: WidgetRepository, widget_model: Any, db_session: Session) -> None:
    widget = widget_model(name="gear")

    repository.add(widget)

    assert widget in db_session.new


def test_delete_removes_the_row_after_a_flush(
    repository: WidgetRepository, widget_model: Any, db_session: Session
) -> None:
    widget = repository.save(widget_model(name="gear"))

    repository.delete(widget)
    assert widget in db_session.deleted

    repository.flush()
    assert repository.get_by_id(widget.id) is None
