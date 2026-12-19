"""Unit tests for the merged wishlist data module."""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from sqlmodel import Session

from app.internal.models import User
from app.internal.prowlarr.util import prowlarr_source_cache
from app.internal.query import querying, ranked_counts
from app.internal.wishlist import (
    Requester,
    WishlistItem,
    get_item,
    item_data,
    load_items,
    sources_hint,
)
from app.util.cache import SimpleCache
from tests.constants import ASIN, FULFILLED_ASIN, MANUAL_ID


def req(username: str, days_ago: int = 0) -> Requester:
    return Requester(
        username=username, requested_at=datetime.now() - timedelta(days=days_ago)
    )


def item(id: str, **overrides: object) -> WishlistItem:
    base = WishlistItem(
        id=id,
        is_manual=False,
        title=id,
        subtitle=None,
        authors=[],
        narrators=[],
        cover_image=None,
        release_date=datetime(2020, 1, 1),
        publish_date=None,
        runtime_length_hrs=None,
        additional_info=None,
        admin_note=None,
        fulfilled=False,
        requesters=[req("someone")],
    )
    return replace(base, **overrides)


def test_load_items_merges_both_kinds(db: Session) -> None:
    root = db.get(User, "root")
    assert root is not None
    ids = {i.id for i in load_items(db, root)}
    assert ids == {ASIN, FULFILLED_ASIN, str(MANUAL_ID)}


def test_load_items_non_admin_sees_only_own(db: Session) -> None:
    trusted = db.get(User, "trusted")
    assert trusted is not None
    items = load_items(db, trusted)
    assert {i.id for i in items} == {ASIN, FULFILLED_ASIN}
    assert all([r.username for r in i.requesters] == ["trusted"] for i in items)


def test_get_item_hides_other_users_requests(db: Session) -> None:
    trusted = db.get(User, "trusted")
    root = db.get(User, "root")
    assert trusted is not None and root is not None
    assert get_item(db, trusted, str(MANUAL_ID)) is None
    assert get_item(db, root, str(MANUAL_ID)) is not None
    assert get_item(db, root, "NOPE") is None


def test_sources_hint() -> None:
    book = item("a", title="Hint Book")
    ranked_counts["a"] = 3
    assert sources_hint(book, 3600) is None  # no live raw cache entry
    del ranked_counts["a"]
    prowlarr_source_cache.set([], "Hint Book")
    assert sources_hint(book, 3600) is None  # not ranked yet
    for count, hint in ((0, "no sources"), (1, "1 source"), (3, "3 sources")):
        ranked_counts["a"] = count
        assert sources_hint(book, 3600) == hint
    querying.add("a")
    try:
        assert sources_hint(book, 3600) == "searching"
    finally:
        querying.discard("a")


def test_cached_at() -> None:
    cache = SimpleCache[list[int], str]()
    assert cache.cached_at(60, "k") is None
    cache.set([1], "k")
    cached = cache.cached_at(60, "k")
    assert cached is not None
    assert abs(cached - time.time()) < 5


def test_item_data() -> None:
    future = datetime.now() + timedelta(days=30)
    book = item(
        "a",
        title="Project Hail Mary",
        authors=["Andy Weir", "Someone Else"],
        narrators=["Ray Porter"],
        admin_note="later",
        release_date=future.replace(tzinfo=UTC),
        requesters=[req("old", days_ago=3), req("new", days_ago=1)],
    )
    data = item_data(book, is_admin=True, hint="2 sources")
    assert set(data) == {
        "id", "title", "author", "narrator", "length", "search", "cover", "manual", "fulfilled",
        "unreleased", "note", "requesters", "requested", "ago", "release", "hint",
    }  # fmt: skip
    assert data["author"] == "Andy Weir" and data["narrator"] == "Ray Porter"
    assert data["requesters"] == ["old", "new"]
    assert data["note"] is True and data["unreleased"] is True
    assert data["hint"] == "2 sources"
    assert isinstance(data["requested"], int) and isinstance(data["release"], int)
    search = data["search"]
    assert isinstance(search, str) and search == search.lower()
    assert "andy weir" in search and "ray porter" in search

    # the browser matches with toLowerCase, which keeps "ß"
    assert "große" in str(
        item_data(item("g", title="Der Große Gatsby"), True, None)["search"]
    )

    assert item_data(book, is_admin=False, hint=None)["requesters"] == []
    naive = item_data(item("b", release_date=future), is_admin=True, hint=None)
    assert isinstance(naive["release"], int)
    manual = item_data(
        item("m", is_manual=True, release_date=None), is_admin=True, hint=None
    )
    assert manual["release"] is None and manual["manual"] is True
    assert manual["author"] == "" and manual["note"] is False
    assert manual["narrator"] == "" and manual["length"] is None
