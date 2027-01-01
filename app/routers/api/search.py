from typing import Annotated

from aiohttp import ClientSession
from fastapi import APIRouter, Depends, HTTPException, Query, Security
from sqlmodel import Session

from app.internal.audible.search import (
    get_search_suggestions,
    search_audible_books,
    upsert_books,
)
from app.internal.audible.types import (
    audible_region_type,
    audible_regions,
    get_region_from_settings,
)
from app.internal.audiobookshelf.client import abs_mark_downloaded_flags
from app.internal.auth.authentication import AnyAuth, DetailedUser
from app.internal.models import AudiobookWithRequests, hide_other_requests
from app.util.connection import get_connection
from app.util.db import get_session

router = APIRouter(prefix="/search", tags=["Search"])


@router.get("", response_model=list[AudiobookWithRequests])
async def search_books(
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
    query: Annotated[
        str | None,
        Query(alias="q", description="Search term (title, author, narrator)."),
    ] = None,
    num_results: Annotated[
        int, Query(ge=1, le=100, description="Number of results to return.")
    ] = 20,
    page: Annotated[int, Query(ge=0, description="Page number, starting at 0.")] = 0,
    region: Annotated[
        audible_region_type | None,
        Query(description="Audible region. Defaults to the configured region."),
    ] = None,
):
    if region is None:
        region = get_region_from_settings()
    if audible_regions.get(region) is None:
        raise HTTPException(status_code=400, detail="Invalid region")
    if query:
        results = await search_audible_books(
            client_session=client_session,
            query=query,
            num_results=num_results,
            page=page,
            audible_region=region,
        )
    else:
        results = []

    # refreshes the "requests" without overwriting fulfilled/admin_note
    merged = upsert_books(session, results)

    # Check ABS for existing books and mark as fulfilled if found
    await abs_mark_downloaded_flags(session, client_session, merged)

    return hide_other_requests(
        [
            AudiobookWithRequests(
                book=book,
                requests=book.requests,
                username=user.username,
            )
            for book in merged
        ],
        user,
    )


@router.get("/suggestions", response_model=list[str])
async def search_suggestions(
    query: Annotated[str, Query(alias="q", description="Search term.")],
    _: Annotated[DetailedUser, Security(AnyAuth())],
    region: Annotated[
        audible_region_type | None,
        Query(description="Audible region. Defaults to the configured region."),
    ] = None,
):
    if region is None:
        region = get_region_from_settings()
    async with ClientSession() as client_session:
        return await get_search_suggestions(client_session, query, region)
