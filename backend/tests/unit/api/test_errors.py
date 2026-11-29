from collections.abc import Callable

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from app.exceptions import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ServiceError,
    ValidationError,
)

MakeErrorClient = Callable[..., TestClient]


@pytest.mark.parametrize(
    ("error", "status_code", "detail"),
    [
        (NotFoundError("User"), status.HTTP_404_NOT_FOUND, "User not found."),
        (ValidationError("Bad input."), status.HTTP_400_BAD_REQUEST, "Bad input."),
        (AuthenticationError(), status.HTTP_401_UNAUTHORIZED, "Could not validate the credentials."),
        (PermissionDeniedError(), status.HTTP_403_FORBIDDEN, "You do not have permission to do this."),
        (
            ConflictError("User", "a@b.com"),
            status.HTTP_409_CONFLICT,
            "User with unique identifier 'a@b.com' already exists.",
        ),
    ],
)
def test_maps_base_errors_to_json(
    make_error_client: MakeErrorClient, error: ServiceError, status_code: int, detail: str
) -> None:
    response = make_error_client(error).get("/boom")

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}


def test_asks_for_a_bearer_token_on_a_401(make_error_client: MakeErrorClient) -> None:
    response = make_error_client(AuthenticationError()).get("/boom")

    assert response.headers["www-authenticate"] == "Bearer"


def test_does_not_ask_for_a_token_on_other_errors(make_error_client: MakeErrorClient) -> None:
    response = make_error_client(PermissionDeniedError()).get("/boom")

    assert "www-authenticate" not in response.headers


def test_subclass_uses_the_parent_mapping(
    make_error_client: MakeErrorClient, widget_not_found_error: NotFoundError
) -> None:
    response = make_error_client(widget_not_found_error).get("/boom")

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json() == {"detail": "Widget not found."}


def test_specific_mapping_overrides_the_parent(
    make_error_client: MakeErrorClient, widget_not_found_error: NotFoundError
) -> None:
    mapping = {type(widget_not_found_error): status.HTTP_410_GONE}

    response = make_error_client(widget_not_found_error, mapping).get("/boom")

    assert response.status_code == status.HTTP_410_GONE


def test_unmapped_service_error_is_a_server_error(make_error_client: MakeErrorClient) -> None:
    response = make_error_client(ServiceError("Something broke.")).get("/boom")

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
