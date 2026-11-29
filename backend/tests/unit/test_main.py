from collections.abc import Callable

from fastapi import status
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import custom_generate_unique_id

MakeRoute = Callable[[list[str]], APIRoute]


def test_unique_id_uses_the_first_tag(make_route: MakeRoute) -> None:
    assert custom_generate_unique_id(make_route(["things", "other"])) == "things-get_thing"


def test_unique_id_without_tags_uses_the_name(make_route: MakeRoute) -> None:
    assert custom_generate_unique_id(make_route([])) == "get_thing"


def test_serves_the_openapi_schema(client: TestClient) -> None:
    response = client.get(f"{settings.API_V1_STR}/openapi.json")

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["info"]["title"] == settings.PROJECT_NAME
