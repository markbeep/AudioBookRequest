import uuid
from typing import Annotated, Literal

from aiohttp import ClientSession
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Response,
    Security,
)
from pydantic import BaseModel, Field
from sqlmodel import Session, asc, col, delete, select

from app.internal.audible.single import get_single_book
from app.internal.audible.types import (
    audible_region_type,
    audible_regions,
    get_region_from_settings,
)
from app.internal.audiobookshelf.client import background_abs_trigger_scan
from app.internal.audiobookshelf.config import abs_config
from app.internal.auth.authentication import AnyAuth, DetailedUser
from app.internal.db_queries import get_wishlist_results
from app.internal.download_backend import get_download_backend
from app.internal.models import (
    Audiobook,
    AudiobookRequest,
    AudiobookWishlistResult,
    AudiobookWithRequests,
    EventEnum,
    GroupEnum,
    ManualBookRequest,
)
from app.internal.notifications import (
    send_all_manual_notifications,
    send_all_notifications,
)
from app.internal.prowlarr.prowlarr import DownloadFailed, start_download
from app.internal.prowlarr.util import ProwlarrMisconfigured, prowlarr_config
from app.internal.query import QueryResult, background_start_query, query_sources
from app.internal.ranking.quality import quality_config
from app.util.censor import censor
from app.util.connection import get_connection
from app.util.db import get_session
from app.util.log import logger

router = APIRouter(prefix="/requests", tags=["Requests"])

WishlistFilter = Literal[
    "all", "fulfilled", "not_fulfilled", "downloaded", "not_downloaded"
]


def _resolve_filter(
    filter: WishlistFilter,
) -> Literal["all", "fulfilled", "not_fulfilled"]:
    match filter:
        case "downloaded":
            return "fulfilled"
        case "not_downloaded":
            return "not_fulfilled"
        case "fulfilled":
            return "fulfilled"
        case "not_fulfilled":
            return "not_fulfilled"
        case _:
            return "all"


class DownloadSourceBody(BaseModel):
    guid: str
    indexer_id: int


class ManualRequest(BaseModel):
    title: str
    author: str
    narrator: str | None = None
    subtitle: str | None = None
    publish_date: str | None = None
    info: str | None = None


class AdminNote(BaseModel):
    note: str = Field(default="", max_length=2000)


# Must be declared before /{asin_or_uuid}, otherwise "manual" is parsed as an ASIN.
@router.post("/manual", status_code=201)
async def create_manual_request(
    body: ManualRequest,
    session: Annotated[Session, Depends(get_session)],
    background_task: BackgroundTasks,
    user: Annotated[DetailedUser, Security(AnyAuth())],
):
    book_request = ManualBookRequest(
        user_username=user.username,
        title=body.title,
        authors=body.author.split(","),
        narrators=body.narrator.split(",") if body.narrator else [],
        subtitle=body.subtitle,
        publish_date=body.publish_date,
        additional_info=body.info,
    )
    session.add(book_request)
    session.commit()

    background_task.add_task(
        send_all_manual_notifications,
        event_type=EventEnum.on_new_request,
        book_request=ManualBookRequest.model_validate(book_request),
    )
    return Response(status_code=201)


@router.post("/{asin_or_uuid}", response_model=AudiobookWithRequests)
async def create_request(
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
    background_task: BackgroundTasks,
    asin_or_uuid: str,
    region: Annotated[
        audible_region_type | None,
        Query(description="Audible region. Defaults to the configured region."),
    ] = None,
) -> AudiobookWithRequests:
    if region is None:
        region = get_region_from_settings()
    if audible_regions.get(region) is None:
        raise HTTPException(status_code=400, detail="Invalid region")

    book = session.get(Audiobook, asin_or_uuid)
    if not book:
        try:
            book = await get_single_book(
                client_session,
                asin=asin_or_uuid,
                audible_region=region,
            )
            if book:
                session.add(book)
                session.commit()
        except Exception as e:
            logger.error(
                "Failed to fetch book details from Audible",
                asin=asin_or_uuid,
                error=str(e),
            )
        if not book:
            raise HTTPException(status_code=404, detail="Book not found")

    if not session.exec(
        select(AudiobookRequest).where(
            AudiobookRequest.asin == asin_or_uuid,
            AudiobookRequest.user_username == user.username,
        )
    ).first():
        book_request = AudiobookRequest(asin=asin_or_uuid, user_username=user.username)
        session.add(book_request)
        session.commit()
        logger.info(
            "Added new audiobook request",
            username=censor(user.username),
            asin=asin_or_uuid,
        )
    else:
        raise HTTPException(status_code=409, detail="Book already requested")

    background_task.add_task(
        send_all_notifications,
        event_type=EventEnum.on_new_request,
        book_asin=asin_or_uuid,
    )

    if quality_config.get_auto_download(session) and user.is_above(GroupEnum.trusted):
        # start querying and downloading if auto download is enabled
        background_task.add_task(
            background_start_query,
            asin_or_uuid=asin_or_uuid,
            auto_download=True,
        )

    # commit() expires the book; reload it so the response has its fields
    session.refresh(book)

    requests = session.exec(
        select(AudiobookRequest).where(AudiobookRequest.asin == asin_or_uuid)
    ).all()

    return AudiobookWithRequests(
        book=book,
        requests=list(requests),
        username=user.username,
    )


@router.get("", response_model=list[AudiobookWishlistResult])
async def list_requests(
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
    filter: Annotated[
        WishlistFilter,
        Query(
            description=(
                "Filter by request state. `downloaded` and `not_downloaded` are "
                "deprecated aliases for `fulfilled` and `not_fulfilled`."
            )
        ),
    ] = "all",
):
    username = None if user.is_admin() else user.username
    results = get_wishlist_results(session, username, _resolve_filter(filter))
    return results


@router.delete("/{asin_or_uuid}", status_code=204)
async def delete_request(
    asin_or_uuid: str,
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
):
    if user.is_admin():
        session.execute(
            delete(AudiobookRequest).where(col(AudiobookRequest.asin) == asin_or_uuid)
        )
    else:
        session.execute(
            delete(AudiobookRequest).where(
                (col(AudiobookRequest.asin) == asin_or_uuid)
                & (col(AudiobookRequest.user_username) == user.username)
            )
        )
    session.commit()
    return Response(status_code=204)


async def _mark_fulfilled(
    asin_or_uuid: str,
    session: Session,
    background_task: BackgroundTasks,
) -> Response:
    book = session.exec(select(Audiobook).where(Audiobook.asin == asin_or_uuid)).first()
    if book:
        book.fulfilled = True
        session.add(book)
        session.commit()

        background_task.add_task(
            send_all_notifications,
            event_type=EventEnum.on_fulfilled,
            book_asin=asin_or_uuid,
        )
        return Response(status_code=204)
    raise HTTPException(status_code=404, detail="Book not found")


@router.patch("/{asin_or_uuid}/fulfilled", status_code=204)
async def mark_fulfilled(
    asin_or_uuid: str,
    session: Annotated[Session, Depends(get_session)],
    background_task: BackgroundTasks,
    _: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    return await _mark_fulfilled(asin_or_uuid, session, background_task)


@router.delete("/{asin_or_uuid}/fulfilled", status_code=204)
async def mark_pending(
    asin_or_uuid: str,
    session: Annotated[Session, Depends(get_session)],
    _admin: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    book = session.get(Audiobook, asin_or_uuid)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    book.fulfilled = False
    session.add(book)
    session.commit()
    return Response(status_code=204)


@router.patch(
    "/{asin_or_uuid}/downloaded",
    status_code=204,
    deprecated=True,
    summary="Deprecated: use /{asin_or_uuid}/fulfilled",
)
async def mark_downloaded(
    asin_or_uuid: str,
    session: Annotated[Session, Depends(get_session)],
    background_task: BackgroundTasks,
    _: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    response = await _mark_fulfilled(asin_or_uuid, session, background_task)
    response.headers["Deprecation"] = "true"
    return response


@router.put("/{asin_or_uuid}/note", status_code=204)
async def update_request_note(
    asin_or_uuid: str,
    body: AdminNote,
    session: Annotated[Session, Depends(get_session)],
    _: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    book = session.get(Audiobook, asin_or_uuid)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    book.admin_note = body.note.strip() or None
    session.add(book)
    session.commit()
    return Response(status_code=204)


@router.get("/manual", response_model=list[ManualBookRequest])
async def list_manual_requests(
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
):
    return session.exec(
        select(ManualBookRequest)
        .where(
            user.is_admin() or ManualBookRequest.user_username == user.username,
            col(ManualBookRequest.user_username).is_not(None),
        )
        .order_by(asc(ManualBookRequest.fulfilled))
    ).all()


@router.put("/manual/{id}", status_code=204)
async def update_manual_request(
    id: uuid.UUID,
    body: ManualRequest,
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
):
    book_request = session.get(ManualBookRequest, id)
    if not book_request:
        raise HTTPException(status_code=404, detail="Book request not found")

    if not user.is_admin() and book_request.user_username != user.username:
        raise HTTPException(status_code=403, detail="Not authorized")

    book_request.title = body.title
    book_request.subtitle = body.subtitle
    book_request.authors = body.author.split(",")
    book_request.narrators = body.narrator.split(",") if body.narrator else []
    book_request.publish_date = body.publish_date
    book_request.additional_info = body.info

    session.add(book_request)
    session.commit()
    return Response(status_code=204)


@router.put("/manual/{id}/note", status_code=204)
async def update_manual_request_note(
    id: uuid.UUID,
    body: AdminNote,
    session: Annotated[Session, Depends(get_session)],
    _: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    book_request = session.get(ManualBookRequest, id)
    if not book_request:
        raise HTTPException(status_code=404, detail="Book request not found")
    book_request.admin_note = body.note.strip() or None
    session.add(book_request)
    session.commit()
    return Response(status_code=204)


async def _mark_manual_fulfilled(
    id: uuid.UUID,
    session: Session,
    background_task: BackgroundTasks,
) -> Response:
    book_request = session.get(ManualBookRequest, id)
    if book_request:
        book_request.fulfilled = True
        session.add(book_request)
        session.commit()

        background_task.add_task(
            send_all_manual_notifications,
            event_type=EventEnum.on_fulfilled,
            book_request=ManualBookRequest.model_validate(book_request),
        )
        return Response(status_code=204)
    raise HTTPException(status_code=404, detail="Request not found")


@router.patch("/manual/{id}/fulfilled", status_code=204)
async def mark_manual_fulfilled(
    id: uuid.UUID,
    session: Annotated[Session, Depends(get_session)],
    background_task: BackgroundTasks,
    _: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    return await _mark_manual_fulfilled(id, session, background_task)


@router.delete("/manual/{id}/fulfilled", status_code=204)
async def mark_manual_pending(
    id: uuid.UUID,
    session: Annotated[Session, Depends(get_session)],
    _admin: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    book_request = session.get(ManualBookRequest, id)
    if not book_request:
        raise HTTPException(status_code=404, detail="Request not found")
    book_request.fulfilled = False
    session.add(book_request)
    session.commit()
    return Response(status_code=204)


@router.patch(
    "/manual/{id}/downloaded",
    status_code=204,
    deprecated=True,
    summary="Deprecated: use /manual/{id}/fulfilled",
)
async def mark_manual_downloaded(
    id: uuid.UUID,
    session: Annotated[Session, Depends(get_session)],
    background_task: BackgroundTasks,
    _: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    response = await _mark_manual_fulfilled(id, session, background_task)
    response.headers["Deprecation"] = "true"
    return response


@router.delete("/manual/{id}", status_code=204)
async def delete_manual_request(
    id: uuid.UUID,
    session: Annotated[Session, Depends(get_session)],
    user: Annotated[DetailedUser, Security(AnyAuth())],
):
    book = session.get(ManualBookRequest, id)
    if not book:
        raise HTTPException(status_code=404, detail="Request not found")
    if not user.is_admin() and book.user_username != user.username:
        raise HTTPException(status_code=403, detail="Not authorized")
    session.delete(book)
    session.commit()
    return Response(status_code=204)


@router.post(
    "/{asin_or_uuid}/refresh",
    status_code=202,
    description="Refresh the sources from prowlarr for a book",
)
async def refresh_source(
    asin_or_uuid: str,
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    admin_user: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
    force_refresh: Annotated[
        bool, Query(description="Ignore cached sources and query Prowlarr again.")
    ] = False,
):
    _ = admin_user
    if get_download_backend(session) == "chaptarr":
        raise HTTPException(
            status_code=400,
            detail="Sources require the Prowlarr download backend",
        )
    # causes the sources to be placed into cache once they're done
    await query_sources(
        asin_or_uuid=asin_or_uuid,
        session=session,
        client_session=client_session,
        force_refresh=force_refresh,
    )
    return Response(status_code=202)


@router.get("/{asin_or_uuid}/sources", response_model=QueryResult)
async def list_sources(
    asin_or_uuid: str,
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    admin_user: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
    only_cached: Annotated[
        bool, Query(description="Return cached sources without querying Prowlarr.")
    ] = False,
):
    _ = admin_user
    if get_download_backend(session) == "chaptarr":
        raise HTTPException(
            status_code=400,
            detail="Sources require the Prowlarr download backend",
        )
    try:
        prowlarr_config.raise_if_invalid(session)
    except ProwlarrMisconfigured:
        raise HTTPException(status_code=400, detail="Prowlarr misconfigured")

    result = await query_sources(
        asin_or_uuid,
        session=session,
        client_session=client_session,
        only_return_if_cached=only_cached,
    )
    return result


@router.post("/{asin_or_uuid}/download", status_code=204)
async def download_book(
    asin_or_uuid: str,
    background_task: BackgroundTasks,
    body: DownloadSourceBody,
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    admin_user: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    _ = admin_user
    if get_download_backend(session) == "chaptarr":
        raise HTTPException(
            status_code=400,
            detail="Sources require the Prowlarr download backend",
        )
    try:
        await start_download(
            session=session,
            client_session=client_session,
            guid=body.guid,
            indexer_id=body.indexer_id,
            asin_or_uuid=asin_or_uuid,
        )
    except DownloadFailed as e:
        raise HTTPException(status_code=500, detail=e.message) from e
    except ProwlarrMisconfigured as e:
        raise HTTPException(status_code=500, detail=str(e)) from e

    if abs_config.is_valid(session):
        background_task.add_task(background_abs_trigger_scan)

    return Response(status_code=204)


async def auto_download(
    asin_or_uuid: str,
    session: Session,
    client_session: ClientSession,
    user: DetailedUser,
) -> bool:
    """Returns whether a download started; False means no source was found."""
    if not user.is_admin():
        if not session.get(AudiobookRequest, (asin_or_uuid, user.username)):
            raise HTTPException(status_code=404, detail="Book not found")
        book = session.get(Audiobook, asin_or_uuid)
        if book and book.fulfilled:
            raise HTTPException(
                status_code=409, detail="This request is already fulfilled"
            )

    result = await query_sources(
        asin_or_uuid=asin_or_uuid,
        start_auto_download=True,
        session=session,
        client_session=client_session,
        download_if_fulfilled=user.is_admin(),
    )
    # a search already running for this book means nothing was downloaded
    if result.state == "querying":
        raise HTTPException(
            status_code=409,
            detail="A search for this book is still running. Try again when it has finished.",
        )
    return result.downloaded


@router.post("/{asin_or_uuid}/auto-download", status_code=204)
async def start_auto_download_endpoint(
    asin_or_uuid: str,
    session: Annotated[Session, Depends(get_session)],
    client_session: Annotated[ClientSession, Depends(get_connection)],
    user: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.trusted))],
):
    if not await auto_download(asin_or_uuid, session, client_session, user):
        raise HTTPException(status_code=404, detail="No sources found")
    return Response(status_code=204)
