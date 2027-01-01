import time
from typing import final

from starlette.middleware.sessions import SessionMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from app.internal.auth.config import auth_config
from app.util.db import get_session

REFRESH_SECONDS = 5
"""How long the secret and expiry read from the database are reused"""


@final
class DynamicSessionMiddleware:
    """
    A wrapper around the Starlette SessionMiddleware that reads the secret and
    expiry from the database at most every REFRESH_SECONDS, so a secret reset or
    expiry change applies within 5 seconds (per worker process) without a restart.
    https://www.starlette.io/middleware/#sessionmiddleware
    """

    def __init__(self, app: ASGIApp):
        self.app = app
        self._db_options: tuple[str, int] | None = None
        self._read_at = 0.0
        self._options: tuple[str, int, bool] | None = None
        self._session_middleware: SessionMiddleware | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)

        now = time.monotonic()
        if self._db_options is None or now - self._read_at >= REFRESH_SECONDS:
            with next(get_session()) as session:
                self._db_options = (
                    auth_config.get_auth_secret(session),
                    auth_config.get_access_token_expiry_minutes(session) * 60,
                )
            self._read_at = now
        options: tuple[str, int, bool] = (
            *self._db_options,
            scope.get("scheme") == "https",
        )
        if self._session_middleware is None or options != self._options:
            self._session_middleware = SessionMiddleware(
                self.app,
                options[0],
                same_site="strict",
                max_age=options[1],
                https_only=options[2],
            )
            self._options = options
        return await self._session_middleware(scope, receive, send)
