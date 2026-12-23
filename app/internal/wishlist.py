"""Book requests and manual requests merged into one wishlist item type."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlmodel import Session

from app.internal.db_queries import get_all_manual_requests, get_wishlist_results
from app.internal.models import (
    Audiobook,
    AudiobookRequest,
    ManualBookRequest,
    User,
)
from app.internal.prowlarr.util import prowlarr_source_cache
from app.internal.query import querying, ranked_counts


@dataclass
class Requester:
    username: str
    requested_at: datetime

    @property
    def ago(self) -> str:
        days = (datetime.now() - self.requested_at.replace(tzinfo=None)).days
        if days <= 0:
            return "today"
        if days == 1:
            return "1 day ago"
        return f"{days} days ago"


@dataclass
class WishlistItem:
    id: str
    is_manual: bool
    title: str
    subtitle: str | None
    authors: list[str]
    narrators: list[str]
    cover_image: str | None
    release_date: datetime | None
    publish_date: str | None
    runtime_length_hrs: float | None
    additional_info: str | None
    admin_note: str | None
    fulfilled: bool
    requesters: list[Requester]

    @property
    def requested_at(self) -> datetime:
        return self.requesters[0].requested_at

    @property
    def requested_ago(self) -> str:
        return self.requesters[0].ago

    @property
    def unreleased(self) -> bool:
        return (
            self.release_date is not None
            and self.release_date.replace(tzinfo=None) > datetime.now()
        )


def _from_book(book: Audiobook, requests: list[AudiobookRequest]) -> WishlistItem:
    return WishlistItem(
        id=book.asin,
        is_manual=False,
        title=book.title,
        subtitle=book.subtitle,
        authors=book.authors,
        narrators=book.narrators,
        cover_image=book.cover_image,
        release_date=book.release_date,
        publish_date=None,
        runtime_length_hrs=book.runtime_length_hrs,
        additional_info=None,
        admin_note=book.admin_note,
        fulfilled=book.fulfilled,
        requesters=sorted(
            (Requester(r.user_username, r.updated_at) for r in requests),
            key=lambda r: r.requested_at,
        ),
    )


def _from_manual(m: ManualBookRequest) -> WishlistItem:
    return WishlistItem(
        id=str(m.id),
        is_manual=True,
        title=m.title,
        subtitle=m.subtitle,
        authors=m.authors,
        narrators=m.narrators,
        cover_image=None,
        release_date=None,
        publish_date=m.publish_date,
        runtime_length_hrs=None,
        additional_info=m.additional_info,
        admin_note=m.admin_note,
        fulfilled=m.fulfilled,
        requesters=[Requester(m.user_username, m.updated_at)],
    )


def _visible(user: User, requests: list[AudiobookRequest]) -> list[AudiobookRequest]:
    if user.is_admin():
        return requests
    return [r for r in requests if r.user_username == user.username]


def load_items(session: Session, user: User) -> list[WishlistItem]:
    username = None if user.is_admin() else user.username
    books = [
        _from_book(r.book, _visible(user, r.requests))
        for r in get_wishlist_results(session, username, "all")
    ]
    return books + [_from_manual(m) for m in get_all_manual_requests(session, user)]


def get_item(session: Session, user: User, item_id: str) -> WishlistItem | None:
    book = session.get(Audiobook, item_id)
    if book:
        requests = _visible(user, book.requests)
        return _from_book(book, requests) if requests else None
    try:
        manual = session.get(ManualBookRequest, uuid.UUID(item_id))
    except ValueError:
        return None
    if not manual or not (user.is_admin() or manual.user_username == user.username):
        return None
    return _from_manual(manual)


def sources_hint(item: WishlistItem, source_ttl: int) -> str | None:
    if item.id in querying:
        return "searching"
    if prowlarr_source_cache.get(source_ttl, item.title) is None:
        return None
    count = ranked_counts.get(item.id)
    if count is None:
        return None
    if count == 0:
        return "no sources"
    if count == 1:
        return "1 source"
    return f"{count} sources"


def _epoch(value: datetime) -> int:
    # stored dates are naive local or tz-aware; naive ones count as local time
    return int(value.timestamp())


def item_data(
    item: WishlistItem, is_admin: bool, hint: str | None
) -> dict[str, object]:
    """One request as the wishlist page's browser-side list sees it."""
    return {
        "id": item.id,
        "title": item.title,
        "author": item.authors[0] if item.authors else "",
        "narrator": item.narrators[0] if item.narrators else "",
        "length": item.runtime_length_hrs,
        "search": " ".join(
            [item.title, item.subtitle or "", *item.authors, *item.narrators]
        ).lower(),  # not casefold: the browser matches with toLowerCase
        "cover": item.cover_image,
        "manual": item.is_manual,
        "fulfilled": item.fulfilled,
        "unreleased": item.unreleased,
        "note": bool(item.admin_note),
        "requesters": [r.username for r in item.requesters] if is_admin else [],
        "requested": _epoch(item.requested_at),
        "ago": item.requested_ago,
        "release": _epoch(item.release_date) if item.release_date else None,
        "hint": hint,
    }
