import threading
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Response
from sqlmodel import Session, func, select

from app.internal.auth.authentication import (
    create_user,
    raise_for_invalid_password,
    validate_username,
)
from app.internal.auth.config import auth_config
from app.internal.auth.login_types import LoginTypeEnum
from app.internal.env_settings import Settings
from app.internal.models import GroupEnum, User
from app.util.censor import censor
from app.util.db import get_session
from app.util.log import logger
from app.util.redirect import BaseUrlRedirectResponse
from app.util.templates import catalog_response
from app.util.toast import ToastException


def require_no_users(session: Annotated[Session, Depends(get_session)]):
    # Checked against the DB on every request: these routes create a root admin unauthenticated
    if session.exec(select(func.count()).select_from(User)).one() > 0:
        raise HTTPException(status_code=403, detail="Already initialized")


_init_lock = threading.Lock()


def _create_root(
    session: Session, username: str, password: str, login_type: LoginTypeEnum
):
    with _init_lock:
        # the lock serialises setup in this process; the re-count after flush rejects a user committed meanwhile
        require_no_users(session)
        session.add(create_user(username, password, GroupEnum.admin, root=True))
        session.flush()
        if session.exec(select(func.count()).select_from(User)).one() > 1:
            session.rollback()
            raise HTTPException(status_code=403, detail="Already initialized")
        auth_config.set_login_type(session, login_type)
        session.commit()


router = APIRouter(prefix="/init", dependencies=[Depends(require_no_users)])


@router.get("")
def read_init(session: Annotated[Session, Depends(get_session)]):
    init_username = Settings().app.init_root_username.strip()
    init_password = Settings().app.init_root_password.strip()
    if init_username:
        try:
            _ = validate_username(init_username)
        except ValueError as e:
            logger.error(f"Invalid initial root username: {e}")
            init_username = ""

    try:
        login_type = Settings().app.get_force_login_type()
        if login_type == LoginTypeEnum.oidc and (
            not init_username.strip() or not init_password.strip()
        ):
            raise ValueError(
                "OIDC login type is not supported for initial setup without an initial username/password."
            )
    except ValueError as e:
        logger.error(f"Invalid force login type: {e}")
        login_type = None

    if init_username and init_password:
        if len(init_password) < auth_config.get_min_password_length(session):
            logger.warning(
                "Initial root password is shorter than the minimum password length",
                min_length=auth_config.get_min_password_length(session),
            )
        logger.info(
            "Initial root credentials provided. Skipping init page.",
            username=censor(init_username),
            login_type=login_type,
        )
        if login_type is None:
            logger.warning(
                "No login type set. Defaulting to 'forms'.",
                username=censor(init_username),
            )
            login_type = LoginTypeEnum.forms

        _create_root(session, init_username, init_password, login_type)
        if login_type == LoginTypeEnum.oidc:
            return BaseUrlRedirectResponse("/login?backup=1")
        else:
            return BaseUrlRedirectResponse("/login")

    elif init_username or init_password:
        logger.warning(
            "Initial root credentials provided but missing either username or password. Skipping initialization through environment variables.",
            set_username=bool(init_username),
            set_password=bool(init_password),
        )

    return catalog_response("Init", force_login_type=login_type)


@router.post("/hx-init")
def create_init(
    login_type: Annotated[LoginTypeEnum, Form()],
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    confirm_password: Annotated[str, Form()],
    session: Annotated[Session, Depends(get_session)],
):
    username = username.strip()
    if username == "":
        raise ToastException("Username cannot be empty", type="error")
    try:
        _ = validate_username(username)
    except ValueError as e:
        raise ToastException(str(e), type="error") from None
    if login_type == LoginTypeEnum.api_key:
        raise ToastException("Invalid login type", type="error")
    try:
        login_type = Settings().app.get_force_login_type() or login_type
    except ValueError as e:
        logger.error(f"Invalid force login type: {e}")

    try:
        raise_for_invalid_password(session, password, confirm_password)
    except HTTPException as e:
        raise ToastException(e.detail, type="error") from e

    _create_root(session, username, password, login_type)

    return Response(status_code=201, headers={"HX-Redirect": "/"})
