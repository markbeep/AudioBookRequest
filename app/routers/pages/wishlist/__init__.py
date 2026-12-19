import json
import time
import uuid
from urllib.parse import urlencode
from typing import Annotated, Literal, TypedDict

from aiohttp import ClientSession
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Form,
    HTTPException,
    Security,
)
from fastapi.responses import Response
from sqlmodel import Session

from app.internal.audiobookshelf.client import background_abs_trigger_scan
from app.internal.audiobookshelf.config import abs_config
from app.internal.auth.authentication import ABRAuth, DetailedUser
from app.internal.download_backend import get_download_backend
from app.internal.models import GroupEnum
from app.internal.prowlarr.util import (
    ProwlarrMisconfigured,
    prowlarr_config,
    prowlarr_source_cache,
)
from app.internal.query import QueryResult, background_start_query, query_sources
from app.internal.wishlist import (
    WishlistItem,
    get_item,
    item_data,
    load_items,
    sources_hint,
)
from app.routers.api.requests import (
    AdminNote,
    DownloadSourceBody,
    auto_download,
    delete_manual_request,
    delete_request,
    download_book,
    mark_fulfilled,
    mark_manual_fulfilled,
    mark_manual_pending,
    mark_pending,
    update_manual_request_note,
    update_request_note,
)
from app.util.connection import get_connection
from app.util.db import get_session
from app.util.redirect import BaseUrlRedirectResponse
from app.util.templates import catalog_response

router = APIRouter(prefix="/wishlist")


def _shows_sources(session: Session, user: DetailedUser) -> bool:
    return user.is_admin() and get_download_backend(session) == "prowlarr"


def _hint_trigger(item_id: str, hint: str | None) -> str:
    return json.dumps({"wishlist-hint": {"id": item_id, "hint": hint}})


class SourcesView(TypedDict):
    result: QueryResult | None
    cached_at: str | None
    misconfigured: bool


def _found_ago(cached_at: int | None) -> str | None:
    if cached_at is None:
        return None
    minutes = int(time.time() - cached_at) // 60
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    if minutes < 24 * 60:
        return f"{minutes // 60} h ago"
    days = minutes // (24 * 60)
    return "1 day ago" if days == 1 else f"{days} days ago"


async def _sources_view(
    session: Session, client_session: ClientSession, item: WishlistItem
) -> SourcesView:
    """Cache-only: rendering a panel must never start a Prowlarr search."""
    try:
        result = await query_sources(
            item.id, session, client_session, only_return_if_cached=True
        )
    except ProwlarrMisconfigured:
        return SourcesView(result=None, cached_at=None, misconfigured=True)
    ttl = prowlarr_config.get_source_ttl(session)
    return SourcesView(
        result=result,
        cached_at=_found_ago(prowlarr_source_cache.cached_at(ttl, item.title)),
        misconfigured=False,
    )


@router.get("")
async def wishlist(
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    user: Annotated[DetailedUser, Security(ABRAuth())],
    selected: str = "",
):
    items = load_items(session, user)
    is_admin = user.is_admin()
    ttl = (
        prowlarr_config.get_source_ttl(session)
        if _shows_sources(session, user)
        else None
    )
    item = get_item(session, user, selected) if selected else None
    return catalog_response(
        "Wishlist.Index",
        user=user,
        data=[
            item_data(i, is_admin, None if ttl is None else sources_hint(i, ttl))
            for i in items
        ],
        item=item,
        missing=bool(selected) and item is None,
        sources=await _sources_view(session, client_session, item)
        if item and ttl is not None
        else None,
    )


@router.get("/hx-detail")
@router.get("/hx-detail/{item_id}")
async def detail(
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    user: Annotated[DetailedUser, Security(ABRAuth())],
    item_id: str = "",
):
    item = get_item(session, user, item_id) if item_id else None
    sources = (
        await _sources_view(session, client_session, item)
        if item and _shows_sources(session, user)
        else None
    )
    response = catalog_response(
        "Wishlist.Detail",
        item=item,
        user=user,
        missing=bool(item_id) and item is None,
        sources=sources,
    )
    if item and sources:
        hint = sources_hint(item, prowlarr_config.get_source_ttl(session))
        response.headers["HX-Trigger"] = _hint_trigger(item.id, hint)
    return response


@router.get("/hx-sources/{item_id}")
async def hx_sources(
    item_id: str,
    background_task: BackgroundTasks,
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    admin_user: Annotated[DetailedUser, Security(ABRAuth(GroupEnum.admin))],
    search: bool = False,
    force: bool = False,
):
    item = get_item(session, admin_user, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Request not found")
    view = await _sources_view(session, client_session, item)
    result = view["result"]
    hint = sources_hint(item, prowlarr_config.get_source_ttl(session))
    # The search runs behind the response, so the block and the row say
    # "searching" at once and the block polls for the result.
    if search and result and (force or result.state == "uncached"):
        if result.state != "querying":
            background_task.add_task(background_start_query, item_id, False, force)
        view["result"] = QueryResult(sources=None, book=result.book, state="querying")
        hint = "searching"
    return catalog_response(
        "Wishlist.Sources",
        headers={"HX-Trigger": _hint_trigger(item.id, hint)},
        item_id=item_id,
        autostart=False,
        **view,
    )


@router.get("/sources/{item_id}")
async def old_sources(item_id: str):
    return BaseUrlRedirectResponse(f"/wishlist?{urlencode({'selected': item_id})}")


@router.get("/fulfilled")
async def old_fulfilled():
    return BaseUrlRedirectResponse("/wishlist?status=fulfilled")


@router.get("/manual")
async def old_manual():
    return BaseUrlRedirectResponse("/wishlist")


def _manual_id(item_id: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(item_id)
    except ValueError:
        return None


def _changed(
    session: Session,
    user: DetailedUser,
    item_id: str,
    stay: bool = False,
    toast: tuple[Literal["success", "info"], str] | None = None,
) -> Response:
    """Tell the browser's list what became of the request after an action."""
    item = get_item(session, user, item_id)
    hint = (
        sources_hint(item, prowlarr_config.get_source_ttl(session))
        if item and _shows_sources(session, user)
        else None
    )
    data = item_data(item, user.is_admin(), hint) if item else None
    events: dict[str, object] = {
        "wishlist-changed": {"id": item_id, "item": data, "stay": stay}
    }
    if toast:
        events["toast"] = {"type": toast[0], "message": toast[1]}
    return Response(status_code=204, headers={"HX-Trigger": json.dumps(events)})


@router.patch("/hx-fulfilled/{item_id}")
async def hx_mark_fulfilled(
    item_id: str,
    session: Annotated[Session, Depends(get_session)],
    background_task: BackgroundTasks,
    admin_user: Annotated[DetailedUser, Security(ABRAuth(GroupEnum.admin))],
):
    if manual_id := _manual_id(item_id):
        await mark_manual_fulfilled(manual_id, session, background_task, admin_user)
    else:
        await mark_fulfilled(item_id, session, background_task, admin_user)
    if abs_config.is_valid(session):
        background_task.add_task(background_abs_trigger_scan)
    return _changed(session, admin_user, item_id)


@router.delete("/hx-fulfilled/{item_id}")
async def hx_mark_pending(
    item_id: str,
    session: Annotated[Session, Depends(get_session)],
    admin_user: Annotated[DetailedUser, Security(ABRAuth(GroupEnum.admin))],
):
    if manual_id := _manual_id(item_id):
        await mark_manual_pending(manual_id, session, admin_user)
    else:
        await mark_pending(item_id, session, admin_user)
    return _changed(session, admin_user, item_id)


@router.put("/hx-note/{item_id}")
async def hx_update_note(
    item_id: str,
    session: Annotated[Session, Depends(get_session)],
    admin_user: Annotated[DetailedUser, Security(ABRAuth(GroupEnum.admin))],
    note: Annotated[str, Form()] = "",
):
    body = AdminNote(note=note)
    if manual_id := _manual_id(item_id):
        await update_manual_request_note(manual_id, body, session, admin_user)
    else:
        await update_request_note(item_id, body, session, admin_user)
    return _changed(session, admin_user, item_id)


@router.delete("/hx-delete/{item_id}")
async def hx_delete_request(
    item_id: str,
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[DetailedUser, Security(ABRAuth())],
):
    if manual_id := _manual_id(item_id):
        await delete_manual_request(manual_id, session, user)
    else:
        await delete_request(item_id, session, user)
    return _changed(session, user, item_id)


@router.post("/hx-auto-download/{item_id}")
async def hx_auto_download(
    item_id: str,
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    user: Annotated[DetailedUser, Security(ABRAuth(GroupEnum.trusted))],
):
    if _manual_id(item_id):
        raise HTTPException(
            status_code=400, detail="Manual requests cannot be auto downloaded"
        )
    started = await auto_download(item_id, session, client_session, user)
    return _changed(
        session,
        user,
        item_id,
        stay=True,
        toast=("success", "Download started")
        if started
        else ("info", "No sources found"),
    )


@router.post("/hx-download/{item_id}")
async def hx_download(
    item_id: str,
    background_task: BackgroundTasks,
    guid: Annotated[str, Form()],
    indexer_id: Annotated[int, Form()],
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    admin_user: Annotated[DetailedUser, Security(ABRAuth(GroupEnum.admin))],
):
    await download_book(
        item_id,
        background_task,
        DownloadSourceBody(guid=guid, indexer_id=indexer_id),
        session,
        client_session,
        admin_user,
    )
    return _changed(session, admin_user, item_id)
