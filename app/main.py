import json
from collections.abc import Awaitable, Callable
from typing import cast
from urllib.parse import quote_plus, urlencode, urlsplit

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware import Middleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import func
from sqlmodel import select
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import Content

from app.internal.audible.search import clear_old_book_caches
from app.internal.auth.authentication import RequiresLoginException
from app.internal.auth.config import auth_config, initialize_force_login_type
from app.internal.auth.oidc_config import InvalidOIDCConfiguration
from app.internal.auth.session_middleware import DynamicSessionMiddleware
from app.internal.env_settings import Settings
from app.internal.models import User
from app.internal.prowlarr.util import ProwlarrMisconfigured
from app.routers import api, pages
from app.util.body_limit import BodySizeLimitMiddleware
from app.util.db import get_session
from app.util.fetch_js import fetch_scripts
from app.util.log import logger
from app.util.redirect import BaseUrlRedirectResponse
from app.util.templates import catalog_response
from app.util.toast import ToastException

# intialize js dependencies or throw an error if not in debug mode
fetch_scripts(Settings().app.debug)

with next(get_session()) as session:
    # generate the secret once on a fresh database
    _ = auth_config.get_auth_secret(session)
    initialize_force_login_type(session)
    clear_old_book_caches(session)


app = FastAPI(
    title="AudioBookRequest",
    debug=Settings().app.debug,
    openapi_url="/openapi.json" if Settings().app.openapi_enabled else None,
    description="API for AudiobookRequest",
    middleware=[
        Middleware(DynamicSessionMiddleware),
    ],
    redirect_slashes=False,
)

app.include_router(pages.router, include_in_schema=False)
app.include_router(api.router)

user_exists = False


@app.exception_handler(RequiresLoginException)
async def redirect_to_login(request: Request, exc: RequiresLoginException):
    if request.method == "GET":
        params: dict[str, str] = {}
        if exc.detail:
            params["error"] = exc.detail
        path = request.url.path.removeprefix(Settings().app.base_url.rstrip("/"))
        if path != "/" and not path.startswith("/login"):
            params["redirect_uri"] = path
        return BaseUrlRedirectResponse("/login?" + urlencode(params))
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


@app.exception_handler(InvalidOIDCConfiguration)
async def redirect_to_invalid_oidc(request: Request, exc: InvalidOIDCConfiguration):
    _ = request
    path = "/auth/oidc/invalid"
    if exc.detail:
        path += f"?error={quote_plus(exc.detail)}"
    if request.headers.get("HX-Request"):
        return Response(status_code=400, headers={"HX-Redirect": path})
    return BaseUrlRedirectResponse(path)


@app.exception_handler(ProwlarrMisconfigured)
async def redirect_to_invalid_prowlarr(request: Request, exc: ProwlarrMisconfigured):
    _ = exc
    path = "/settings/prowlarr?prowlarr_misconfigured=1"
    if request.headers.get("HX-Request"):
        return Response(status_code=400, headers={"HX-Redirect": path})
    return BaseUrlRedirectResponse(path)


@app.exception_handler(ToastException)
async def raise_toast(request: Request, exc: ToastException):
    _ = request
    toast_error = toast_success = toast_info = None
    if exc.type == "error":
        toast_error = exc.message
    elif exc.type == "success":
        toast_success = exc.message
    elif exc.type == "info":
        toast_info = exc.message

    return catalog_response(
        "ToastBlock",
        toast_error=toast_error,
        toast_success=toast_success,
        toast_info=toast_info,
        headers={"HX-Retarget": "#toast-block"}
        | ({"HX-Refresh": "true"} if exc.force_refresh else {}),
    )


@app.middleware("http")
async def block_cross_site(
    request: Request,
    call_next: Callable[[Request], Awaitable[StreamingResponse]],
):
    """Reject browser requests that change state from another site (CSRF)"""
    if request.method not in ("GET", "HEAD", "OPTIONS") and not request.headers.get(
        "Authorization", ""
    ).startswith("Bearer "):
        fetch_site = request.headers.get("Sec-Fetch-Site")
        origin = request.headers.get("Origin")
        host = request.headers.get("Host", "").lower()
        if fetch_site is not None:
            blocked = fetch_site not in ("same-origin", "none")
        elif "HX-Request" in request.headers:
            # a cross-site page cannot set a custom header without a CORS preflight, which is never answered
            blocked = False
        elif origin is not None:
            # host[:port] only: behind a TLS-terminating proxy the schemes differ
            blocked = urlsplit(origin).netloc.lower() != host or not host
        else:
            blocked = False
        if blocked:
            logger.warning(
                "Cross-site request blocked",
                origin=origin,
                host=host,
                fetch_site=fetch_site,
                path=request.url.path,
            )
            return JSONResponse(
                {
                    "detail": "Cross-site request blocked. Behind a reverse proxy, forward the original Host header."
                },
                status_code=status.HTTP_403_FORBIDDEN,
            )
    return await call_next(request)


@app.middleware("http")
async def redirect_to_init(
    request: Request,
    call_next: Callable[[Request], Awaitable[StreamingResponse]],
):
    """
    Initial redirect if no user exists. We force the user to create a new login
    """
    global user_exists
    path = request.url.path.removeprefix(Settings().app.base_url.rstrip("/"))
    if (
        not user_exists
        and path != "/init"
        and not path.startswith("/static")
        and request.method == "GET"
    ):
        with next(get_session()) as session:
            user_count = session.exec(select(func.count()).select_from(User)).one()
            if user_count == 0:
                return BaseUrlRedirectResponse("/init")
            else:
                user_exists = True
    elif user_exists and path.startswith("/init"):
        return BaseUrlRedirectResponse("/")
    response = await call_next(request)
    return response


@app.middleware("http")
async def throw_toast_exception(
    request: Request,
    call_next: Callable[[Request], Awaitable[StreamingResponse]],
):
    """On htmx requests, convert HTTPExceptions/other errors into ToastExceptions"""
    response = await call_next(request)
    if (
        400 <= response.status_code
        and not response.headers.get("HX-Redirect")  # already handled
        and request.headers.get("HX-Request") == "true"
    ):

        def to_string(b: Content) -> str:
            if isinstance(b, bytes):
                return b.decode("utf-8")
            elif isinstance(b, str):
                return b
            else:
                return str(b)

        body = "".join([to_string(x) async for x in response.body_iterator])

        # 4xx are client errors anyone can trigger, keep them out of the error log
        log = logger.error if response.status_code >= 500 else logger.debug
        log(
            "Error response",
            status_code=response.status_code,
            path=request.url.path,
            method=request.method,
            detail=body,
        )
        try:
            parsed = json.loads(body)  # pyright: ignore[reportAny]
            if "detail" not in parsed or not isinstance(parsed["detail"], str):
                raise ValueError()
            error_message = cast(str, parsed["detail"])
        except json.JSONDecodeError, ValueError:
            error_message = f"An error occurred while processing your request. status={response.status_code}"

        return await raise_toast(request, ToastException(error_message, type="error"))
    return response


_CONTENT_SECURITY_POLICY = "form-action 'self'; base-uri 'self'; object-src 'none'"


@app.middleware("http")
async def add_security_headers(
    request: Request,
    call_next: Callable[[Request], Awaitable[StreamingResponse]],
):
    response = await call_next(request)
    path = request.url.path.removeprefix(Settings().app.base_url.rstrip("/"))
    headers = response.headers
    _ = headers.setdefault("X-Content-Type-Options", "nosniff")
    _ = headers.setdefault("Referrer-Policy", "same-origin")
    if not path.startswith("/static"):
        _ = headers.setdefault("Cache-Control", "private")
        _ = headers.setdefault("Content-Security-Policy", _CONTENT_SECURITY_POLICY)
    return response


# outside throw_toast_exception, which reads the response body as text
app.add_middleware(GZipMiddleware)
app.add_middleware(
    BodySizeLimitMiddleware, max_body_bytes=Settings().app.max_body_bytes
)

_allowed_hosts = [h.strip() for h in Settings().app.allowed_hosts.split(",")]
if _allowed_hosts != ["*"]:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_allowed_hosts)
