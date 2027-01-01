"""Auto download only takes sources by the requested author, if enabled."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.internal.models import (
    Audiobook,
    BookMetadata,
    EventEnum,
    Notification,
    NotificationBodyTypeEnum,
    TorrentSource,
)
from app.internal.ranking.download_ranking import pick_auto_download
from app.internal.ranking.quality import quality_config
from tests.constants import ASIN
from tests.http import json_object
from tests.mock_services import MockServer


def _source(title: str, authors: list[str] | None = None) -> TorrentSource:
    return TorrentSource(
        guid=title,
        indexer_id=1,
        indexer="MockIndexer",
        title=title,
        size=100_000_000,
        publish_date=datetime(2026, 1, 1, tzinfo=UTC),
        info_url=None,
        indexer_flags=[],
        seeders=5,
        leechers=0,
        book_metadata=BookMetadata(authors=authors or []),
    )


def _book(authors: list[str]) -> Audiobook:
    return Audiobook(
        asin="B000000000",
        title="The Lighthouse",
        subtitle=None,
        authors=authors,
        narrators=[],
        cover_image=None,
        release_date=datetime(2020, 1, 1, tzinfo=UTC),
        runtime_length_min=600,
    )


WRONG = _source("The Lighthouse Keeper by Otto Brandt [ENG / M4B]")


@pytest.mark.parametrize(
    "right",
    [
        _source("The Lighthouse by Mara Quill [ENG / MP3]"),
        _source("Mara.Quill-The.Lighthouse-AUDIOBOOK"),
        _source("The Lighthouse m4b", authors=["Mara Quill"]),
    ],
)
def test_skips_sources_by_other_authors(db: Session, right: TorrentSource) -> None:
    quality_config.set_require_author_match(db, True)
    assert pick_auto_download(db, [WRONG, right], _book(["Mara Quill"])) == right


def test_one_of_several_authors_is_enough(db: Session) -> None:
    quality_config.set_require_author_match(db, True)
    right = _source("The Lighthouse by Mara Quill [ENG / MP3]")
    book = _book(["Ines Fontaine", "Mara Quill"])
    assert pick_auto_download(db, [WRONG, right], book) == right


def test_ignores_accents(db: Session) -> None:
    quality_config.set_require_author_match(db, True)
    right = _source("The Lighthouse by Zoe Munoz [ENG / MP3]")
    assert pick_auto_download(db, [WRONG, right], _book(["Zoë Muñoz"])) == right


def test_picks_nothing_without_a_match(db: Session) -> None:
    quality_config.set_require_author_match(db, True)
    assert pick_auto_download(db, [WRONG], _book(["Mara Quill"])) is None


def test_takes_first_source_if_disabled_or_author_unknown(db: Session) -> None:
    assert pick_auto_download(db, [WRONG], _book(["Mara Quill"])) == WRONG
    quality_config.set_require_author_match(db, True)
    assert pick_auto_download(db, [WRONG], _book([])) == WRONG


def test_auto_download_without_match_grabs_nothing_and_notifies(
    admin_client: TestClient, prowlarr: MockServer, db: Session
) -> None:
    quality_config.set_require_author_match(db, True)
    db.add(
        Notification(
            name="failed",
            url=f"{prowlarr.base_url}/notify/failed",
            event=EventEnum.on_failed_fulfillment,
            body_type=NotificationBodyTypeEnum.text,
            body="{errorReason}",
            enabled=True,
        )
    )
    db.commit()

    # The default mock source has no author in its title
    response = admin_client.post(f"/api/requests/{ASIN}/auto-download")
    assert response.status_code == 404
    assert "author" in str(json_object(response)["detail"])
    assert not any(
        request["method"] == "POST"
        for request in prowlarr.requests_to("/prowlarr/api/v1/search")
    )
    assert len(prowlarr.state["notification_payloads"]) == 1

    db.expire_all()
    book = db.get(Audiobook, ASIN)
    assert book is not None
    assert book.fulfilled is False


def test_setting_is_kept_if_not_sent(admin_client: TestClient, db: Session) -> None:
    quality_range = {"from_kbits": 1, "to_kbits": 1000}
    body: dict[str, object] = {
        "auto_download": True,
        "flac_range": quality_range,
        "m4b_range": quality_range,
        "mp3_range": quality_range,
        "unknown_audio_range": quality_range,
        "unknown_range": quality_range,
        "min_seeders": 2,
        "name_ratio": 75,
        "title_ratio": 90,
    }
    url = "/api/settings/download"
    assert json_object(admin_client.get(url))["require_author_match"] is False

    admin_client.patch(url, json=body | {"require_author_match": True})
    assert quality_config.get_require_author_match(db) is True
    admin_client.patch(url, json=body)
    assert quality_config.get_require_author_match(db) is True
