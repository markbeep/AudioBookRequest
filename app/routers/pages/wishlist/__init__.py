from typing import Annotated

from aiohttp import ClientSession
from fastapi import APIRouter, Depends, Form, Security
from sqlmodel import Session

from app.internal.auth.authentication import ABRAuth, DetailedUser
from app.internal.db_queries import get_wishlist_counts, get_wishlist_results
from app.internal.download_backend import get_download_backend
from app.internal.models import GroupEnum
from app.routers.api.requests import (
    AdminNote,
    start_auto_download_endpoint,
    update_request_note,
)
from app.routers.api.requests import (
    delete_request as api_delete_request,
)
from app.util.connection import get_connection
from app.util.db import get_session
from app.util.templates import catalog_response

from . import fulfilled, manual, sources

router = APIRouter(prefix="/wishlist")

router.include_router(fulfilled.router)
router.include_router(manual.router)
router.include_router(sources.router)


@router.get("")
async def wishlist(
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[DetailedUser, Security(ABRAuth())],
):
    username = None if user.is_admin() else user.username
    results = get_wishlist_results(session, username, "not_fulfilled")
    counts = get_wishlist_counts(session, user)
    return catalog_response(
        "Wishlist.Index",
        user=user,
        results=results,
        counts=counts,
        show_sources=get_download_backend(session) == "prowlarr",
    )


@router.post("/hx-auto-download/{asin:asin}")
async def start_auto_download(
    asin: str,
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    user: Annotated[DetailedUser, Security(ABRAuth(GroupEnum.trusted))],
):
    await start_auto_download_endpoint(asin, session, client_session, user)
    username = None if user.is_admin() else user.username
    results = get_wishlist_results(session, username, "not_fulfilled")
    counts = get_wishlist_counts(session, user)

    return catalog_response(
        "Wishlist.Wishlist",
        user=user,
        results=results,
        page="wishlist",
        counts=counts,
        show_sources=get_download_backend(session) == "prowlarr",
        update_tablist=True,
    )


@router.put("/hx-note/{asin:asin}")
async def update_note(
    asin: str,
    session: Annotated[Session, Depends(get_session)],
    admin_user: Annotated[DetailedUser, Security(ABRAuth(GroupEnum.admin))],
    note: Annotated[str, Form()] = "",
):
    await update_request_note(asin, AdminNote(note=note), session, admin_user)

    results = get_wishlist_results(session, None, "not_fulfilled")
    counts = get_wishlist_counts(session, admin_user)

    return catalog_response(
        "Wishlist.Wishlist",
        user=admin_user,
        results=results,
        page="wishlist",
        counts=counts,
        show_sources=get_download_backend(session) == "prowlarr",
        update_tablist=True,
    )


@router.delete("/hx-delete/{asin:asin}")
async def delete_request(
    asin: str,
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[DetailedUser, Security(ABRAuth())],
    fulfilled: bool | None = None,
):
    await api_delete_request(asin, session, user)

    counts = get_wishlist_counts(session, user)

    if fulfilled:  # fulfilled page
        results = get_wishlist_results(
            session,
            None if user.is_admin() else user.username,
            "fulfilled",
        )
        return catalog_response(
            "Wishlist.Wishlist",
            user=user,
            results=results,
            page="fulfilled",
            counts=counts,
            show_sources=get_download_backend(session) == "prowlarr",
            update_tablist=True,
        )
    else:
        results = get_wishlist_results(
            session,
            None if user.is_admin() else user.username,
            "not_fulfilled",
        )
        return catalog_response(
            "Wishlist.Wishlist",
            user=user,
            results=results,
            page="wishlist",
            counts=counts,
            show_sources=get_download_backend(session) == "prowlarr",
            update_tablist=True,
        )
