from collections.abc import Callable

from app.models import User
from app.repositories import UserRepository

MakeUser = Callable[..., User]


def test_get_by_email_finds_the_user(user_repository: UserRepository, make_user: MakeUser) -> None:
    user = make_user(email="ada@example.com")

    assert user_repository.get_by_email("ada@example.com") == user


def test_get_by_email_ignores_letter_case(user_repository: UserRepository, make_user: MakeUser) -> None:
    user = make_user(email="ada@example.com")

    assert user_repository.get_by_email("Ada@Example.COM") == user


def test_get_by_email_returns_none_when_missing(user_repository: UserRepository) -> None:
    assert user_repository.get_by_email("nobody@example.com") is None


def test_get_all_paginated_returns_a_page_and_the_total(user_repository: UserRepository, make_user: MakeUser) -> None:
    users = [make_user() for _ in range(3)]

    first_page, first_count = user_repository.get_all_paginated(skip=0, limit=2)
    second_page, second_count = user_repository.get_all_paginated(skip=2, limit=2)

    assert first_page == users[:2]
    assert second_page == users[2:]
    assert first_count == second_count == 3


def test_get_all_paginated_returns_an_empty_page_past_the_end(
    user_repository: UserRepository, make_user: MakeUser
) -> None:
    make_user()

    page, count = user_repository.get_all_paginated(skip=5, limit=2)

    assert page == []
    assert count == 1
