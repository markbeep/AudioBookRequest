from collections.abc import Sequence
from typing import Annotated

from aiohttp import ClientSession
from fastapi import APIRouter, Depends, Query, Security
from sqlmodel import Session

from app.internal.audible.category import (
    list_category_audible_books,
    list_combined_audible_books,
)
from app.internal.audible.types import (
    audible_region_type,
    get_region_from_settings,
    is_valid_asin,
)
from app.internal.auth.authentication import AnyAuth, DetailedUser
from app.internal.models import AudiobookWithRequests, hide_other_requests
from app.internal.recommendations.local import (
    AudiobookPopularity,
    get_most_popular_authors,
    get_popular_books,
    get_recently_requested_books,
)
from app.internal.recommendations.user_recommendations import (
    UserSimsRecommendation,
    get_user_sims_recommendations,
)
from app.util.connection import get_connection
from app.util.db import get_session

router = APIRouter(prefix="/recommendations", tags=["Recommendations"])


def _resolve_exclude_fulfilled(
    exclude_fulfilled: bool, exclude_downloaded: bool | None
) -> bool:
    return exclude_fulfilled if exclude_downloaded is None else exclude_downloaded


# each seed costs up to two Audible requests
MAX_SEED_ASINS = 20


def parse_seed_asins(seed_asins: list[str] | None) -> list[str] | None:
    """Accept both repeated `seed_asins` params and one comma-separated value."""
    if seed_asins is None:
        return None
    return [
        asin.strip()
        for value in seed_asins
        for asin in value.split(",")
        if is_valid_asin(asin.strip())
    ][:MAX_SEED_ASINS]


@router.get("/user", response_model=UserSimsRecommendation)
async def get_user_recommendations(
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
    seed_asins: Annotated[
        list[str] | None,
        Query(
            alias="seed_asins",
            description="ASINs to seed recommendations with. Repeat the parameter or pass a comma-separated list.",
        ),
    ] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=100, description="Maximum number of recommendations to return."),
    ] = 20,
    offset: Annotated[
        int, Query(ge=0, description="Number of recommendations to skip.")
    ] = 0,
) -> UserSimsRecommendation:
    recommendations = await get_user_sims_recommendations(
        session=session,
        client_session=client_session,
        user=user,
        seed_asins=parse_seed_asins(seed_asins),
        limit=limit,
        offset=offset,
    )
    return hide_other_requests(recommendations, user)


@router.get("/popular", response_model=list[AudiobookPopularity])
async def get_popular_recommendations(
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
    min_requests: Annotated[int, Query(ge=1, le=1000000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    exclude_fulfilled: Annotated[
        bool, Query(description="Exclude requests that are already fulfilled.")
    ] = True,
    exclude_downloaded: Annotated[
        bool | None,
        Query(
            description="Deprecated: use `exclude_fulfilled`.",
            deprecated=True,
        ),
    ] = None,
) -> list[AudiobookPopularity]:
    return hide_other_requests(
        get_popular_books(
            session=session,
            limit=limit,
            min_requests=min_requests,
            exclude_fulfilled=_resolve_exclude_fulfilled(
                exclude_fulfilled, exclude_downloaded
            ),
            exclude_requested_username=user.username,
        ),
        user,
    )


@router.get("/recent", response_model=Sequence[AudiobookWithRequests])
async def get_recently_requested_recommendations(
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    days_back: Annotated[int, Query(ge=1, le=3650)] = 30,
    exclude_fulfilled: Annotated[
        bool, Query(description="Exclude requests that are already fulfilled.")
    ] = True,
    exclude_downloaded: Annotated[
        bool | None,
        Query(
            description="Deprecated: use `exclude_fulfilled`.",
            deprecated=True,
        ),
    ] = None,
) -> Sequence[AudiobookWithRequests]:
    return hide_other_requests(
        get_recently_requested_books(
            session=session,
            limit=limit,
            days_back=days_back,
            exclude_fulfilled=_resolve_exclude_fulfilled(
                exclude_fulfilled, exclude_downloaded
            ),
            exclude_requested_username=user.username,
        ),
        user,
    )


@router.get("/fallback", response_model=list[AudiobookWithRequests])
async def get_fallback_recommendations(
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    audible_region: audible_region_type | None = None,
) -> list[AudiobookWithRequests]:
    """Get fallback popular recommendations from Audible search. Does not take into account user history or preference."""

    if audible_region is None:
        audible_region = get_region_from_settings()

    popular_search_terms = [
        "bestseller",
        "james clear",
        "atomic habits",
        "stephen king",
        "psychology",
        "biography",
        "business",
        "self help",
    ]
    return hide_other_requests(
        await list_combined_audible_books(
            session=session,
            client_session=client_session,
            search_terms=popular_search_terms,
            num_results=limit,
            audible_region=audible_region,
            exclude_requested_username=user.username,
        ),
        user,
    )


@router.get("/categories", response_model=dict[str, list[AudiobookWithRequests]])
async def get_category_recommendations(
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
    audible_region: audible_region_type | None = None,
) -> dict[str, list[AudiobookWithRequests]]:
    """Get recommendations by popular categories from Audible search."""

    if audible_region is None:
        audible_region = get_region_from_settings()

    return hide_other_requests(
        await list_category_audible_books(
            session=session,
            client_session=client_session,
            audible_region=audible_region,
            excluded_requested_username=user.username,
        ),
        user,
    )


@router.get("/authors", response_model=list[AudiobookWithRequests])
async def get_popular_authors_recommendations(
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    exclude_fulfilled: Annotated[
        bool, Query(description="Exclude requests that are already fulfilled.")
    ] = True,
    exclude_downloaded: Annotated[
        bool | None,
        Query(
            description="Deprecated: use `exclude_fulfilled`.",
            deprecated=True,
        ),
    ] = None,
    audible_region: audible_region_type | None = None,
    personal_favorites: bool = True,
) -> list[AudiobookWithRequests]:
    if audible_region is None:
        audible_region = get_region_from_settings()

    author_narrators = get_most_popular_authors(
        session=session,
        limit=limit,
        exclude_fulfilled=_resolve_exclude_fulfilled(
            exclude_fulfilled, exclude_downloaded
        ),
        username=user.username if personal_favorites else None,
    )
    return hide_other_requests(
        await list_combined_audible_books(
            session=session,
            client_session=client_session,
            search_terms=author_narrators.authors,
            num_results=limit,
            audible_region=audible_region,
        ),
        user,
    )


@router.get("/narrators", response_model=list[AudiobookWithRequests])
async def get_popular_narrators_recommendations(
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    exclude_fulfilled: Annotated[
        bool, Query(description="Exclude requests that are already fulfilled.")
    ] = True,
    exclude_downloaded: Annotated[
        bool | None,
        Query(
            description="Deprecated: use `exclude_fulfilled`.",
            deprecated=True,
        ),
    ] = None,
    audible_region: audible_region_type | None = None,
    personal_favorites: bool = True,
) -> list[AudiobookWithRequests]:
    if audible_region is None:
        audible_region = get_region_from_settings()

    author_narrators = get_most_popular_authors(
        session=session,
        limit=limit,
        exclude_fulfilled=_resolve_exclude_fulfilled(
            exclude_fulfilled, exclude_downloaded
        ),
        username=user.username if personal_favorites else None,
    )
    return hide_other_requests(
        await list_combined_audible_books(
            session=session,
            client_session=client_session,
            search_terms=author_narrators.narrators,
            num_results=limit,
            audible_region=audible_region,
        ),
        user,
    )
