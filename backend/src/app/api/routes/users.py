import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentSuperuser, CurrentUser, UserServiceDep
from app.models import IdentityPublic, User, UserPublic, UsersPublic, UserUpdate, UserUpdateMe

router = APIRouter(prefix="/users", tags=["users"])

# The largest page that GET /users returns.
MAX_PAGE_SIZE = 100


@router.get("/me", response_model=UserPublic)
def read_me(user: CurrentUser) -> User:
    """Get the signed-in user's profile."""
    return user


@router.patch("/me", response_model=UserPublic)
def update_me(update: UserUpdateMe, user: CurrentUser, user_service: UserServiceDep) -> User:
    """Change the signed-in user's name. The provider owns the email."""
    return user_service.update_me(user, update)


@router.get("/me/identities", response_model=list[IdentityPublic])
def read_my_identities(user: CurrentUser, user_service: UserServiceDep) -> list[IdentityPublic]:
    """Get the provider accounts linked to the signed-in user."""
    return [IdentityPublic.model_validate(identity) for identity in user_service.list_identities(user)]


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(user: CurrentUser, user_service: UserServiceDep) -> None:
    """Delete the signed-in user's account. A superuser cannot delete their own account."""
    user_service.delete_me(user)


@router.get("", response_model=UsersPublic)
def read_users(
    _: CurrentSuperuser,
    user_service: UserServiceDep,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = MAX_PAGE_SIZE,
) -> UsersPublic:
    """Get one page of users, oldest first. Superusers only."""
    return user_service.list_users(skip=skip, limit=limit)


@router.get("/{user_id}", response_model=UserPublic)
def read_user(user_id: uuid.UUID, _: CurrentSuperuser, user_service: UserServiceDep) -> User:
    """Get one user. Superusers only."""
    return user_service.get_user(user_id)


@router.patch("/{user_id}", response_model=UserPublic)
def update_user(user_id: uuid.UUID, update: UserUpdate, actor: CurrentSuperuser, user_service: UserServiceDep) -> User:
    """Change a user's name and flags. Superusers only, and not to deactivate or demote themselves."""
    return user_service.update_user(actor, user_id, update)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: uuid.UUID, actor: CurrentSuperuser, user_service: UserServiceDep) -> None:
    """Delete a user and their identities. Superusers only, and not their own account."""
    user_service.delete_user(actor, user_id)
