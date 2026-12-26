from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Security
from sqlmodel import Session, select

from app.internal.audible.languages import AUDIBLE_LANGUAGES
from app.internal.auth.authentication import ABRAuth, DetailedUser
from app.internal.auth.config import auth_config
from app.internal.auth.login_types import LoginTypeEnum
from app.internal.models import GroupEnum, User
from app.routers.api.users import (
    UserCreate,
    UserUpdate,
)
from app.routers.api.users import (
    create_new_user as api_create_new_user,
)
from app.routers.api.users import (
    delete_user as api_delete_user,
)
from app.routers.api.users import (
    update_user as api_update_user,
)
from app.util.db import get_session
from app.util.templates import catalog_response, catalog_response_toast
from app.util.toast import ToastException

router = APIRouter(prefix="/users")


@router.get("")
def read_users(
    session: Annotated[Session, Depends(get_session)],
    admin_user: Annotated[DetailedUser, Security(ABRAuth(GroupEnum.admin))],
):
    users = session.exec(select(User)).all()
    is_oidc = auth_config.get_login_type(session) == LoginTypeEnum.oidc

    return catalog_response(
        "Settings.Users.Index",
        user=admin_user,
        users=users,
        is_oidc=is_oidc,
        languages=AUDIBLE_LANGUAGES,
    )


@router.post("/hx-add")
def create_new_user(
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    group: Annotated[str, Form()],
    session: Annotated[Session, Depends(get_session)],
    admin_user: Annotated[DetailedUser, Security(ABRAuth(GroupEnum.admin))],
    language: Annotated[str, Form()] = "",
):
    if username.strip() == "":
        raise ToastException("Invalid username", "error")

    if group not in GroupEnum.__members__:
        raise ToastException("Invalid group selected", "error")

    try:
        api_create_new_user(
            UserCreate(
                username=username,
                password=password,
                group=GroupEnum[group],
                root=False,
                extra_data=None,
                language=None if language in ("", "any") else language,
            ),
            session,
            admin_user,
        )
    except HTTPException as e:
        raise ToastException(e.detail, "error")

    users = session.exec(select(User)).all()

    return catalog_response_toast(
        "Settings.Users.List",
        "Created user",
        "success",
        user=admin_user,
        users=users,
        languages=AUDIBLE_LANGUAGES,
    )


@router.delete("/hx-delete/{username}")
def delete_user(
    username: str,
    session: Annotated[Session, Depends(get_session)],
    admin_user: Annotated[DetailedUser, Security(ABRAuth(GroupEnum.admin))],
):
    try:
        api_delete_user(username, session, admin_user)
    except HTTPException as e:
        raise ToastException(e.detail, "error")

    users = session.exec(select(User)).all()

    return catalog_response_toast(
        "Settings.Users.List",
        "Deleted user",
        "success",
        user=admin_user,
        users=users,
        languages=AUDIBLE_LANGUAGES,
    )


@router.patch("/hx-update/{username}")
def update_user(
    username: str,
    session: Annotated[Session, Depends(get_session)],
    admin_user: Annotated[DetailedUser, Security(ABRAuth(GroupEnum.admin))],
    group: Annotated[GroupEnum | None, Form()] = None,
    extra_data: Annotated[str | None, Form()] = None,
    language: Annotated[str | None, Form()] = None,
):
    if language == "any":
        language = ""
    try:
        api_update_user(
            admin_user,
            session=session,
            username=username,
            user_data=UserUpdate(
                password=None,
                group=group,
                extra_data=extra_data,
                language=language,
            ),
        )
    except HTTPException as e:
        raise ToastException(e.detail, "error")

    changed = [
        name
        for name, value in (
            ("group", group),
            ("language", language),
            ("extra data", extra_data),
        )
        if value is not None
    ]
    if not changed:
        success_msg = "No changes made"
    elif len(changed) == 1:
        success_msg = f"Updated {changed[0]}"
    else:
        success_msg = f"Updated {' and '.join(changed)}"

    users = session.exec(select(User)).all()

    return catalog_response_toast(
        "Settings.Users.List",
        success_msg,
        "success",
        user=admin_user,
        users=users,
        languages=AUDIBLE_LANGUAGES,
    )
