import base64
import secrets
import time
from typing import Annotated, cast

import jwt
from aiohttp import ClientSession
from fastapi import (
    APIRouter,
    Depends,
    Request,
    Response,
    status,
)
from pydantic import BaseModel
from sqlmodel import Session, select

from app.internal.auth.authentication import (
    create_user,
    password_fingerprint,
    validate_username,
)
from app.internal.auth.config import auth_config
from app.internal.auth.login_types import LoginTypeEnum
from app.internal.auth.oidc_config import InvalidOIDCConfiguration, oidc_config
from app.internal.models import GroupEnum, User
from app.util.censor import censor
from app.util.connection import USER_AGENT, get_connection
from app.util.db import get_session
from app.util.log import logger
from app.util.redirect import safe_redirect_path
from app.util.templates import catalog_response

router = APIRouter(prefix="/oidc")


class _AccessTokenBody(BaseModel):
    access_token: str | None = None
    expires_in: int | None = None


@router.get("")
async def login_oidc(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    if auth_config.get_login_type(session) != LoginTypeEnum.oidc:
        return Response(status_code=status.HTTP_404_NOT_FOUND)

    if not code:
        raise InvalidOIDCConfiguration(error or "Missing authorization code")
    if not state:
        raise InvalidOIDCConfiguration("Missing state")
    try:
        decoded = cast(
            dict[str, object],
            jwt.decode(
                state,
                auth_config.get_auth_secret(session),
                algorithms=["HS256"],
                options={"require": ["exp", "nonce"]},
            ),
        )
    except jwt.InvalidTokenError as e:
        raise InvalidOIDCConfiguration("Invalid or expired state") from e
    nonce = decoded["nonce"]
    cookie_nonce = request.cookies.get("oidc_state")
    if (
        not isinstance(nonce, str)
        or not cookie_nonce
        or not secrets.compare_digest(nonce.encode(), cookie_nonce.encode())
    ):
        raise InvalidOIDCConfiguration("State does not match this browser")

    token_endpoint = oidc_config.get(session, "oidc_token_endpoint")
    userinfo_endpoint = oidc_config.get(session, "oidc_userinfo_endpoint")
    client_id = oidc_config.get(session, "oidc_client_id")
    client_secret = oidc_config.get(session, "oidc_client_secret")
    username_claim = oidc_config.get(session, "oidc_username_claim")
    group_claim = oidc_config.get(session, "oidc_group_claim")

    if not token_endpoint:
        raise InvalidOIDCConfiguration("Missing OIDC endpoint")
    if not userinfo_endpoint:
        raise InvalidOIDCConfiguration("Missing OIDC userinfo endpoint")
    if not client_id:
        raise InvalidOIDCConfiguration("Missing OIDC client ID")
    if not client_secret:
        raise InvalidOIDCConfiguration("Missing OIDC client secret")
    if not username_claim:
        raise InvalidOIDCConfiguration("Missing OIDC username claim")

    # M2M token validation
    auth_redirect_uri = str(request.url_for("login_oidc"))
    scheme = oidc_config.get_redirect_scheme(session)
    if scheme == "https":
        auth_redirect_uri = auth_redirect_uri.replace("http:", "https:")
    elif scheme == "http":
        auth_redirect_uri = auth_redirect_uri.replace("https:", "http:")

    data = {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": auth_redirect_uri,
    }

    try:
        async with client_session.post(
            token_endpoint,
            data=data,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": USER_AGENT,
            },
        ) as response:
            if not 200 <= response.status < 300:
                raise ValueError(f"Token endpoint returned status {response.status}")
            body = _AccessTokenBody.model_validate(await response.json())
    except Exception as e:
        logger.error("Failed to extract OIDC access token from body", error=str(e))
        raise InvalidOIDCConfiguration(
            "Failed to extract OIDC access token from body"
        ) from e

    if not body.access_token:
        return Response(status_code=status.HTTP_401_UNAUTHORIZED)

    async with client_session.get(
        userinfo_endpoint,
        headers={
            "Authorization": f"Bearer {body.access_token}",
            "User-Agent": USER_AGENT,
        },
    ) as response:
        if not 200 <= response.status < 300:
            logger.error("OIDC userinfo request failed", status=response.status)
            raise InvalidOIDCConfiguration("OIDC userinfo request failed")
        userinfo = cast(object, await response.json())
        if not isinstance(userinfo, dict):
            logger.error(
                "Invalid OIDC userinfo response",
                userinfo_type=type(userinfo).__name__,
            )
            raise InvalidOIDCConfiguration("Invalid OIDC userinfo response")

    username = userinfo.get(username_claim)  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
    if not username or not isinstance(username, str):
        raise InvalidOIDCConfiguration("Missing valid string username claim")

    sub = userinfo.get("sub")  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
    if not sub or not isinstance(sub, str):
        raise InvalidOIDCConfiguration("Missing valid string sub claim")

    if group_claim:
        groups = cast(object, userinfo.get(group_claim, []))  # pyright: ignore[reportUnknownMemberType]
        if isinstance(groups, str):
            groups = groups.split(" ")
        if not isinstance(groups, list):
            logger.warning(
                "Invalid OIDC group claim type, expected list or string. Defaulted to empty groups list",
                group_claim_type=type(groups).__name__,
                username=censor(username),
            )
            groups = []
        groups = [str(g) for g in groups if isinstance(g, str)]  # pyright: ignore[reportUnknownVariableType]
    else:
        groups = []

    user = session.exec(select(User).where(User.username == username)).first()
    if not user:
        try:
            _ = validate_username(username)
        except ValueError:
            raise InvalidOIDCConfiguration(
                "Username claim contains unsupported characters"
            ) from None
        user = create_user(
            username=username,
            # assign a random password to users created via OIDC
            password=base64.encodebytes(secrets.token_bytes(64)).decode("utf-8"),
        )
        user.oidc_sub = sub
    elif not user.oidc_sub:
        user.oidc_sub = sub
    elif user.oidc_sub != sub:
        logger.warning(
            "OIDC login refused, account is linked to a different identity",
            username=censor(username),
        )
        raise InvalidOIDCConfiguration("Account is linked to a different identity")

    # Don't overwrite the group if the user is root admin
    if group_claim and not user.root:
        claimed = {group.lower() for group in groups}
        if GroupEnum.admin.value in claimed:
            user.group = GroupEnum.admin
        elif GroupEnum.trusted.value in claimed:
            user.group = GroupEnum.trusted
        else:
            user.group = GroupEnum.untrusted

    session.add(user)
    session.commit()

    expires_in: int = (
        body.expires_in or auth_config.get_access_token_expiry_minutes(session) * 60
    )
    expires = int(time.time() + expires_in)

    request.session["sub"] = username
    request.session["exp"] = expires
    request.session["pwd"] = password_fingerprint(user)

    redirect_uri = decoded.get("redirect_uri")
    redirect_uri = (
        safe_redirect_path(redirect_uri) if isinstance(redirect_uri, str) else "/"
    )

    # NOTE: We can't redirect server side, because that results in an infinite loop.
    # The session token is never correctly set causing any other endpoint to
    # redirect to the login page which in turn starts the OIDC flow again.
    # The redirect page allows for the cookie to properly be set on the browser
    # and then redirects client-side.
    response = catalog_response("Redirect", redirect_uri=redirect_uri)
    response.delete_cookie("oidc_state", path="/")
    return response


@router.get("/invalid")
def invalid_oidc(
    session: Annotated[Session, Depends(get_session)],
    error: str | None = None,
):
    if auth_config.get_login_type(session) != LoginTypeEnum.oidc:
        return Response(status_code=status.HTTP_404_NOT_FOUND)
    return catalog_response("Auth.OIDC.Invalid", error=error)
