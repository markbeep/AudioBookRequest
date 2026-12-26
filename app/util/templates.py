# pyright: reportUnknownMemberType=false

import hashlib
import html
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import markdown
from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader
from jinja2_fragments.fastapi import Jinja2Blocks
from jinja2_htmlmin import minify_loader
from jinjax import Catalog
from jinjax.jinjax import JinjaX
from markupsafe import Markup
from starlette.background import BackgroundTask

from app.internal.audible.types import audible_regions
from app.internal.env_settings import Settings

templates = Jinja2Blocks(
    env=Environment(
        autoescape=True,
        loader=minify_loader(
            FileSystemLoader("templates"),
            remove_comments=True,  # pyrefly: ignore[bad-argument-type]
            remove_empty_space=True,  # pyrefly: ignore[bad-argument-type]
            remove_all_empty_space=True,  # pyrefly: ignore[bad-argument-type]
            reduce_boolean_attributes=True,  # pyrefly: ignore[bad-argument-type]
        ),
    )
)


def _asset_version() -> str:
    css = Path("static/globals.css")
    if not css.exists():
        return Settings().app.version
    return hashlib.sha1(css.read_bytes()).hexdigest()[:10]


def _to_js_string(val: str | float) -> Markup:
    # JSON literal, HTML-escaped for use inside a double-quoted attribute. Markup
    # keeps autoescape from escaping it a second time, which browsers would show
    # verbatim to Alpine.
    return Markup(html.escape(json.dumps(val)))


# filters
templates.env.filters["toJSstring"] = _to_js_string
# globals
templates.env.globals["getattr"] = getattr  # pyright: ignore[reportArgumentType]
templates.env.globals["version"] = Settings().app.version  # pyright: ignore[reportArgumentType]
templates.env.globals["asset_version"] = _asset_version()  # pyright: ignore[reportArgumentType]
templates.env.globals["json_regexp"] = (  # pyright: ignore[reportArgumentType]
    r'^\{\s*(?:"[^"\\]*(?:\\.[^"\\]*)*"\s*:\s*"[^"\\]*(?:\\.[^"\\]*)*"\s*(?:,\s*"[^"\\]*(?:\\.[^"\\]*)*"\s*:\s*"[^"\\]*(?:\\.[^"\\]*)*"\s*)*)?\}$'
)
templates.env.globals["base_url"] = Settings().app.base_url.rstrip("/")  # pyright: ignore[reportArgumentType]
templates.env.globals["audible_regions"] = audible_regions  # pyright: ignore[reportArgumentType]

with open("CHANGELOG.md", "r") as file:
    changelog_content = file.read()
templates.env.globals["changelog"] = markdown.markdown(changelog_content)  # pyright: ignore[reportArgumentType]


templates.env.add_extension(JinjaX)
catalog = Catalog(jinja_env=templates.env)
catalog.add_folder("templates/components")
catalog.add_folder("templates/pages")
catalog.add_folder("templates/layouts")


def catalog_response(
    name: str,
    status_code: int = 200,
    headers: Mapping[str, str] | None = None,
    media_type: str | None = None,
    background: BackgroundTask | None = None,
    **kwargs: Any,  # pyright: ignore[reportExplicitAny, reportAny]
):
    return HTMLResponse(
        catalog.render(name, **kwargs),  # pyright: ignore[reportAny]
        status_code=status_code,
        headers=headers,
        media_type=media_type,
        background=background,
    )


def catalog_response_toast(
    name: str,
    message: str,
    toast_type: Literal["error", "success", "info"],
    status_code: int = 200,
    headers: dict[str, str] | None = None,
    media_type: str | None = None,
    background: BackgroundTask | None = None,
    **kwargs: Any,  # pyright: ignore[reportExplicitAny, reportAny]
):
    if headers is None:
        headers = {}
    headers["HX-Trigger"] = json.dumps(
        {"toast": {"type": toast_type, "message": message}}
    )

    return catalog_response(
        name,
        status_code=status_code,
        headers=headers,
        media_type=media_type,
        background=background,
        **kwargs,
    )
