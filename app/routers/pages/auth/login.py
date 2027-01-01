import secrets
import threading
import time
from typing import Annotated
from urllib.parse import urlencode

import jwt
from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlmodel import Session

from app.internal.auth.authentication import (
    ABRAuth,
    RequiresLoginException,
    authenticate_user,
    password_fingerprint,
)
from app.internal.auth.config import auth_config
from app.internal.auth.login_types import LoginTypeEnum
from app.internal.auth.oidc_config import InvalidOIDCConfiguration, oidc_config
from app.internal.env_settings import Settings
from app.util.db import get_session
from app.util.log import logger
from app.util.redirect import BaseUrlRedirectResponse, safe_redirect_path
from app.util.templates import catalog_response
from app.util.toast import ToastException

router = APIRouter(prefix="/login")

MAX_FAILED_LOGINS = 10
FAILED_LOGIN_WINDOW = 5 * 60
# shortcut: per process, keyed on client IP and username; move to the DB if that matters
failed_logins: dict[tuple[str, str], list[float]] = {}
_failed_logins_lock = threading.Lock()


def _register_attempt(key: tuple[str, str]) -> bool:
    """Count a login attempt before verifying it; False if the key is throttled"""
    now = time.time()
    cutoff = now - FAILED_LOGIN_WINDOW
    with _failed_logins_lock:
        for k in [k for k, v in failed_logins.items() if v[-1] <= cutoff]:
            del failed_logins[k]
        attempts = [t for t in failed_logins.get(key, []) if t > cutoff]
        if len(attempts) >= MAX_FAILED_LOGINS:
            return False
        failed_logins[key] = attempts + [now]
        return True


@router.get("")
async def login(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    redirect_uri: str = "/",
    backup: bool = False,
):
    redirect_uri = safe_redirect_path(redirect_uri)
    login_type = auth_config.get(session, "login_type")
    if login_type in [LoginTypeEnum.basic, LoginTypeEnum.none]:
        return BaseUrlRedirectResponse(redirect_uri)
    if login_type != LoginTypeEnum.oidc and backup:
        backup = False

    try:
        await ABRAuth()(request, session)
        # already logged in
        return BaseUrlRedirectResponse(redirect_uri)
    except HTTPException, RequiresLoginException:
        pass

    if login_type == LoginTypeEnum.forms or backup:
        title = "Backup Login" if backup else "Login"
        return catalog_response(
            "Auth.Login",
            title=title,
            backup=backup,
            redirect_uri=redirect_uri,
        )

    # OIDC login

    authorize_endpoint = oidc_config.get(session, "oidc_authorize_endpoint")
    client_id = oidc_config.get(session, "oidc_client_id")
    scope = oidc_config.get(session, "oidc_scope") or "openid"
    if not authorize_endpoint:
        raise InvalidOIDCConfiguration("Missing OIDC endpoint")
    if not client_id:
        raise InvalidOIDCConfiguration("Missing OIDC client ID")

    auth_redirect_uri = str(request.url_for("login_oidc"))
    scheme = oidc_config.get_redirect_scheme(session)

    if scheme == "https":
        auth_redirect_uri = auth_redirect_uri.replace("http:", "https:")
    elif scheme == "http":
        auth_redirect_uri = auth_redirect_uri.replace("https:", "http:")
    elif scheme == "auto":
        logger.debug(
            "Using auto scheme for OIDC redirect URI, using request scheme",
            request_scheme=request.url.scheme,
            forwarded_proto=request.headers.get("X-Forwarded-Proto"),
        )

    logger.info(
        "Redirecting to OIDC login",
        authorize_endpoint=authorize_endpoint,
        redirect_uri=auth_redirect_uri,
        redirect_scheme=scheme,
    )

    nonce = secrets.token_urlsafe(32)
    state = jwt.encode(
        {
            "redirect_uri": redirect_uri,
            "nonce": nonce,
            "exp": int(time.time()) + 600,
        },
        auth_config.get_auth_secret(session),
        algorithm="HS256",
    )

    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": auth_redirect_uri,
        "scope": scope,
        "state": state,
    }
    response = BaseUrlRedirectResponse(f"{authorize_endpoint}?" + urlencode(params))
    # the SameSite=Strict session cookie is not sent on the IdP's redirect back
    response.set_cookie(
        "oidc_state",
        nonce,
        max_age=600,
        path="/",
        secure=request.url.scheme == "https",
        httponly=True,
        samesite="lax",
    )
    return response


@router.post("/hx-login")
def login_access_token(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    redirect_uri: Annotated[str, Form()] = "/",
):
    key = (request.client.host if request.client else "", form_data.username.lower())
    if not _register_attempt(key):
        raise ToastException("Too many failed logins, try again later", "error")

    user = authenticate_user(session, form_data.username, form_data.password)
    # only admins can use the backup forms login
    if not user or (
        auth_config.get_login_type(session) == LoginTypeEnum.oidc and not user.root
    ):
        raise ToastException("Invalid login", "error")

    with _failed_logins_lock:
        _ = failed_logins.pop(key, None)

    request.session.clear()
    request.session["sub"] = user.username
    request.session["pwd"] = password_fingerprint(user)

    # enforce a refresh and redirect on the client side
    return Response(
        status_code=status.HTTP_200_OK,
        headers={
            "HX-Redirect": Settings().app.base_url.rstrip("/")
            + safe_redirect_path(redirect_uri)
        },
    )
