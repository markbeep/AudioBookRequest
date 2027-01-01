from fastapi.responses import RedirectResponse
from starlette.datastructures import URL

from app.internal.env_settings import Settings


class BaseUrlRedirectResponse(RedirectResponse):
    """
    Redirects while preserving the base URL
    """

    def __init__(self, url: str | URL, status_code: int = 302) -> None:
        if (
            isinstance(url, str)
            and url.startswith("/")
            or isinstance(url, URL)
            and url.path.startswith("/")
        ):
            url = f"{Settings().app.base_url.rstrip('/')}{url}"
        super().__init__(
            url=url,
            status_code=status_code,
        )


def safe_redirect_path(target: str) -> str:
    """Return target if it is a local path, otherwise "/"."""
    # Browsers read "\" as "/" and drop tabs and newlines, so "/\host" and
    # "/<tab>/host" would leave the site like "//host" does.
    if (
        target.startswith("/")
        and not target.startswith("//")
        and "\\" not in target
        and all(ord(c) >= 0x20 for c in target)
    ):
        return target
    return "/"
