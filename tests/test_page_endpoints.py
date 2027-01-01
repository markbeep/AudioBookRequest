"""Exercise the HTML/page endpoints, including static assets."""

from __future__ import annotations

import base64
import json
import re
from typing import cast

from fastapi.testclient import TestClient
from httpx2 import Response
from sqlmodel import Session, select

import app.main
from app.internal.auth.config import auth_config
from app.internal.auth.login_types import LoginTypeEnum
from app.internal.models import APIKey, Audiobook, ManualBookRequest, User
from app.util.log import logger
from tests.constants import ASIN, FULFILLED_ASIN, MANUAL_ID
from tests.http import as_dict, as_list, json_list
from tests.mock_services import MockServer


# -- index / recommendations ----------------------------------------------
def test_index(admin_client: TestClient) -> None:
    response = admin_client.get("/")
    assert response.status_code == 200


# -- init / auth -----------------------------------------------------------
def test_init_redirect(admin_client: TestClient) -> None:
    response = admin_client.get("/init", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/"


def test_init_post_blocked_after_setup(anon_client: TestClient) -> None:
    response = anon_client.post(
        "/init/hx-init",
        data={
            "login_type": "basic",
            "username": "second-root",
            "password": "pw",
            "confirm_password": "pw",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert response.headers["location"] == "/"


def test_init_blocked_after_restart(anon_client: TestClient, db: Session) -> None:
    # A fresh process has not yet seen that users exist
    app.main.user_exists = False
    response = anon_client.post(
        "/init/hx-init",
        data={
            "login_type": "none",
            "username": "second-root",
            "password": "SecondPass123!",
            "confirm_password": "SecondPass123!",
        },
        follow_redirects=False,
    )
    assert response.status_code == 403
    assert anon_client.get("/init", follow_redirects=False).status_code == 403
    assert db.get(User, "second-root") is None
    assert auth_config.get_login_type(db) == LoginTypeEnum.basic


def test_login_pages(anon_client: TestClient) -> None:
    response = anon_client.get("/login", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/auth/login"

    response = anon_client.get("/auth/login", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/"

    response = anon_client.post(
        "/auth/login/hx-login",
        data={"username": "root", "password": "rootpass", "redirect_uri": "/"},
    )
    assert response.status_code == 200
    assert response.headers["HX-Redirect"] == "/"


def test_logout(admin_client: TestClient) -> None:
    response = admin_client.post("/auth/logout")
    assert response.status_code == 204


def test_oidc_flow(anon_client: TestClient, oidc_service: MockServer) -> None:
    response = anon_client.get("/auth/oidc?code=abc")
    assert response.status_code == 200, response.text
    assert oidc_service.requests_to("/oidc/token")
    assert oidc_service.requests_to("/oidc/userinfo")


def test_oidc_invalid_page(admin_client: TestClient, db: Session) -> None:
    assert admin_client.get("/auth/oidc/invalid").status_code == 404

    auth_config.set_login_type(db, LoginTypeEnum.oidc)
    response = admin_client.get("/auth/oidc/invalid?error=boom")
    assert response.status_code == 200
    assert "boom" in response.text


# -- recommendations page --------------------------------------------------
def test_for_you_page(trusted_client: TestClient) -> None:
    response = trusted_client.get("/recommendations/for-you")
    assert response.status_code == 200, response.text


# -- search / request ------------------------------------------------------
def test_search_pages(admin_client: TestClient) -> None:
    assert admin_client.get("/search").status_code == 200
    assert admin_client.get("/search?q=harry+potter&num_results=1").status_code == 200
    assert admin_client.get("/search/hx-suggestions?q=harry").status_code == 200
    assert admin_client.get("/search/manual").status_code == 200


def test_add_request_page(admin_client: TestClient) -> None:
    response = admin_client.post(f"/request/hx-add/{ASIN}", data={"region": "us"})
    assert response.status_code == 200, response.text


def test_add_manual_page(admin_client: TestClient) -> None:
    response = admin_client.post(
        "/search/manual/hx-add",
        data={"title": "UI Manual", "author": "Author"},
    )
    assert response.status_code == 200, response.text


# -- wishlist --------------------------------------------------------------
def wishlist_data(text: str) -> dict[str, dict[str, object]]:
    match = re.search(r'id="?wishlist-data"?[^>]*>(.*?)</script>', text, re.DOTALL)
    assert match, "no embedded wishlist data"
    return {
        cast(str, d["id"]): d
        for d in map(as_dict, as_list(cast(object, json.loads(match[1]))))
    }


def trigger(response: Response, event: str) -> dict[str, object]:
    events = as_dict(cast(object, json.loads(response.headers["HX-Trigger"])))
    return as_dict(events[event])


def changed(response: Response) -> dict[str, object]:
    assert response.status_code == 204, response.text
    return trigger(response, "wishlist-changed")


def test_wishlist_page_data_for_admin(admin_client: TestClient) -> None:
    page = admin_client.get("/wishlist")
    assert page.status_code == 200
    data = wishlist_data(page.text)
    assert set(data) == {ASIN, FULFILLED_ASIN, str(MANUAL_ID)}
    book, manual = data[ASIN], data[str(MANUAL_ID)]
    assert book["title"] == "Test Book" and book["author"] == "Mock Author"
    assert book["requesters"] == ["trusted"] and book["manual"] is False
    assert data[FULFILLED_ASIN]["fulfilled"] is True
    assert manual["title"] == "Manual Book" and manual["manual"] is True
    assert manual["requesters"] == ["root"] and manual["release"] is None
    assert "name=user" in page.text.replace('"', "") and "Requested by" in page.text
    assert "value=requesters" in page.text.replace('"', "")
    assert book["narrator"] == "Mock Narrator" and book["length"] == 10.0
    for sort in ("author", "narrator", "length"):
        assert f"value={sort}" in page.text.replace('"', "")


def test_wishlist_page_data_for_non_admin(trusted_client: TestClient) -> None:
    page = trusted_client.get("/wishlist")
    data = wishlist_data(page.text)
    assert set(data) == {ASIN, FULFILLED_ASIN}
    assert all(d["requesters"] == [] for d in data.values())
    assert "name=user" not in page.text.replace('"', "")
    assert "value=requesters" not in page.text.replace('"', "")


def test_wishlist_tolerates_bad_filter_values(admin_client: TestClient) -> None:
    page = admin_client.get("/wishlist?status=bogus&page=0&sort=x&dir=sideways")
    assert page.status_code == 200


def test_wishlist_detail(admin_client: TestClient) -> None:
    detail = admin_client.get(f"/wishlist/hx-detail/{ASIN}")
    assert detail.status_code == 200
    assert f"detail-{ASIN}" in detail.text and "Test Book" in detail.text
    assert "trusted" in detail.text  # requester shown to admins
    assert "Audible ID" in detail.text

    selected = admin_client.get(f"/wishlist?status=fulfilled&selected={ASIN}")
    assert f"detail-{ASIN}" in selected.text  # shown although the filter hides its row

    assert "Select a request" in admin_client.get("/wishlist/hx-detail").text


def test_wishlist_detail_hides_other_users_requests(trusted_client: TestClient) -> None:
    for response in (
        trusted_client.get(f"/wishlist/hx-detail/{MANUAL_ID}"),
        trusted_client.get(f"/wishlist?selected={MANUAL_ID}"),
        trusted_client.get("/wishlist?selected=NOPE"),
    ):
        assert response.status_code == 200
        assert "Request not found" in response.text
        assert "Manual Book" not in response.text.split("wishlist-detail", 1)[-1]
        assert "Back to list" in response.text


def test_wishlist_order_has_no_default_option(admin_client: TestClient) -> None:
    assert "Default</option>" not in admin_client.get("/wishlist").text


def test_wishlist_old_urls_redirect(admin_client: TestClient) -> None:
    fulfilled = admin_client.get("/wishlist/fulfilled", follow_redirects=False)
    assert fulfilled.status_code == 302
    assert fulfilled.headers["location"].endswith("/wishlist?status=fulfilled")
    manual = admin_client.get("/wishlist/manual", follow_redirects=False)
    assert manual.status_code == 302
    assert manual.headers["location"].endswith("/wishlist")


def test_wishlist_fulfil_and_pending(admin_client: TestClient, db: Session) -> None:
    done = changed(admin_client.patch(f"/wishlist/hx-fulfilled/{ASIN}"))
    assert done["id"] == ASIN and done["stay"] is False
    assert as_dict(done["item"])["fulfilled"] is True
    book = db.get(Audiobook, ASIN)
    assert book is not None and book.fulfilled is True

    back = changed(admin_client.delete(f"/wishlist/hx-fulfilled/{ASIN}"))
    assert back["id"] == ASIN and as_dict(back["item"])["fulfilled"] is False
    db.refresh(book)
    assert book.fulfilled is False

    manual = changed(admin_client.patch(f"/wishlist/hx-fulfilled/{MANUAL_ID}"))
    assert manual["id"] == str(MANUAL_ID)
    assert as_dict(manual["item"])["fulfilled"] is True


def test_wishlist_fulfil_is_admin_only(trusted_client: TestClient) -> None:
    assert trusted_client.patch(f"/wishlist/hx-fulfilled/{ASIN}").status_code == 403
    assert trusted_client.delete(f"/wishlist/hx-fulfilled/{ASIN}").status_code == 403


def test_wishlist_note_actions(
    admin_client: TestClient, trusted_client: TestClient
) -> None:
    forbidden = trusted_client.put(f"/wishlist/hx-note/{ASIN}", data={"note": "no"})
    assert forbidden.status_code == 403
    saved = changed(
        admin_client.put(
            f"/wishlist/hx-note/{FULFILLED_ASIN}", data={"note": "Cannot find a source"}
        )
    )
    assert saved["id"] == FULFILLED_ASIN and as_dict(saved["item"])["note"] is True
    visible = trusted_client.get(f"/wishlist/hx-detail/{FULFILLED_ASIN}")
    assert "Cannot find a source" in visible.text
    manual = changed(
        admin_client.put(
            f"/wishlist/hx-note/{MANUAL_ID}", data={"note": "Waiting for upload"}
        )
    )
    assert as_dict(manual["item"])["note"] is True
    assert (
        "Waiting for upload"
        in admin_client.get(f"/wishlist/hx-detail/{MANUAL_ID}").text
    )


def test_wishlist_remove(
    admin_client: TestClient, trusted_client: TestClient, db: Session
) -> None:
    assert trusted_client.delete(f"/wishlist/hx-delete/{MANUAL_ID}").status_code == 403
    removed = changed(trusted_client.delete(f"/wishlist/hx-delete/{ASIN}"))
    assert removed["id"] == ASIN and removed["item"] is None
    assert ASIN not in wishlist_data(admin_client.get("/wishlist").text)
    gone = changed(admin_client.delete(f"/wishlist/hx-delete/{MANUAL_ID}"))
    assert gone["id"] == str(MANUAL_ID) and gone["item"] is None
    assert db.get(ManualBookRequest, MANUAL_ID) is None


def test_wishlist_auto_download(
    admin_client: TestClient, trusted_client: TestClient, prowlarr: MockServer
) -> None:
    assert prowlarr.base_url
    response = trusted_client.post(f"/wishlist/hx-auto-download/{ASIN}")
    started = changed(response)
    assert started["id"] == ASIN and started["stay"] is True
    assert started["item"] is not None
    assert trigger(response, "toast") == {
        "type": "success",
        "message": "Download started",
    }
    assert (
        admin_client.post(f"/wishlist/hx-auto-download/{MANUAL_ID}").status_code == 400
    )
    stale = trusted_client.post(
        f"/wishlist/hx-auto-download/{ASIN}", headers={"HX-Request": "true"}
    )
    assert "toast(" in stale.text and "already fulfilled" in stale.text
    assert stale.headers["HX-Retarget"] == "#toast-block"
    assert stale.headers["HX-Reswap"] == "innerHTML"


def test_wishlist_auto_download_without_sources(
    admin_client: TestClient, prowlarr: MockServer
) -> None:
    prowlarr.state["search_results"] = []
    response = admin_client.post(f"/wishlist/hx-auto-download/{ASIN}")
    assert changed(response)["item"] is not None
    assert trigger(response, "toast") == {
        "type": "info",
        "message": "No sources found",
    }


def test_wishlist_auto_download_refuses_untrusted(prowlarr: MockServer) -> None:
    assert prowlarr.base_url
    auth = base64.b64encode(b"untrusted:untrustedpass").decode()
    with TestClient(
        app.main.app,
        headers={"Authorization": f"Basic {auth}"},
        raise_server_exceptions=False,
    ) as untrusted_client:
        response = untrusted_client.post(f"/wishlist/hx-auto-download/{ASIN}")
    assert response.status_code == 403


def test_wishlist_detail_actions_by_role(
    admin_client: TestClient, trusted_client: TestClient
) -> None:
    admin = admin_client.get(f"/wishlist/hx-detail/{FULFILLED_ASIN}").text
    assert (
        "hx-auto-download" in admin
        and "Mark as pending" in admin
        and "Save note" in admin
    )
    user = trusted_client.get(f"/wishlist/hx-detail/{ASIN}").text
    assert "hx-auto-download" in user and "hx-fulfilled" not in user
    done = trusted_client.get(f"/wishlist/hx-detail/{FULFILLED_ASIN}").text
    assert "hx-auto-download" not in done
    assert "Remove request" in user
    assert "hx-confirm" in admin and "hx-confirm" in user
    for text in (admin, user):
        assert "hx-swap=none" in text.replace('"', "")
        assert "hx-target" not in text


def test_wishlist_sources_block(
    admin_client: TestClient, trusted_client: TestClient, prowlarr: MockServer
) -> None:
    assert prowlarr.base_url
    assert trusted_client.get(f"/wishlist/hx-sources/{ASIN}").status_code == 403

    fresh = admin_client.get(f"/wishlist/hx-detail/{ASIN}")
    assert f"sources-{ASIN}" in fresh.text
    assert "search=1" in fresh.text and "delay:1s" in fresh.text  # starts on its own
    assert "Not searched yet" in fresh.text and "Searching Prowlarr" not in fresh.text
    assert "mock-guid-1" not in fresh.text
    hint = trigger(fresh, "wishlist-hint")
    assert hint == {"id": ASIN, "hint": None}

    not_started = admin_client.get(f"/wishlist/hx-sources/{ASIN}").text
    assert "delay:1s" not in not_started  # never loops
    # no result and no search running is not the same as "no sources"
    assert "did not finish" in not_started and "No sources found" not in not_started

    # Answers at once and says so on the row; the search runs behind the response.
    searched = admin_client.get(f"/wishlist/hx-sources/{ASIN}?search=1")
    assert searched.status_code == 200, searched.text
    assert "delay:3s" in searched.text and "mock-guid-1" not in searched.text
    assert "Searching Prowlarr" in searched.text
    hint = trigger(searched, "wishlist-hint")
    assert hint == {"id": ASIN, "hint": "searching"}

    done = admin_client.get(f"/wishlist/hx-sources/{ASIN}")
    assert "mock-guid-1" in done.text
    hint = trigger(done, "wishlist-hint")
    assert hint["id"] == ASIN and hint["hint"] != "searching"

    cached = admin_client.get(f"/wishlist?selected={ASIN}").text
    assert "mock-guid-1" in cached and "delay:1s" not in cached

    assert (
        f"sources-{ASIN}" not in trusted_client.get(f"/wishlist/hx-detail/{ASIN}").text
    )


def test_wishlist_source_download(
    admin_client: TestClient,
    trusted_client: TestClient,
    prowlarr: MockServer,
    db: Session,
) -> None:
    assert prowlarr.base_url
    body = {"guid": "mock-guid-1", "indexer_id": "1"}
    assert (
        trusted_client.post(f"/wishlist/hx-download/{ASIN}", data=body).status_code
        == 403
    )
    downloaded = changed(admin_client.post(f"/wishlist/hx-download/{ASIN}", data=body))
    assert downloaded["id"] == ASIN and downloaded["stay"] is False
    assert as_dict(downloaded["item"])["fulfilled"] is True
    book = db.get(Audiobook, ASIN)
    assert book is not None and book.fulfilled is True


def test_wishlist_loads_when_prowlarr_is_not_configured(
    admin_client: TestClient,
) -> None:
    page = admin_client.get(f"/wishlist?selected={ASIN}", follow_redirects=False)
    assert page.status_code == 200
    assert "Prowlarr is not set up." in page.text and "/settings/prowlarr" in page.text
    block = admin_client.get(
        f"/wishlist/hx-sources/{ASIN}?search=1", follow_redirects=False
    )
    assert block.status_code == 200 and "/settings/prowlarr" in block.text


def test_wishlist_old_sources_url_redirects(admin_client: TestClient) -> None:
    response = admin_client.get(f"/wishlist/sources/{ASIN}", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"].endswith(f"/wishlist?selected={ASIN}")


def test_manual_request_fields_are_escaped(
    admin_client: TestClient, db: Session
) -> None:
    payload = '</script><img src=x onerror="document.title=1">'
    auth = base64.b64encode(b"untrusted:untrustedpass").decode()
    with TestClient(
        app.main.app,
        headers={"Authorization": f"Basic {auth}"},
        raise_server_exceptions=False,
    ) as untrusted_client:
        added = untrusted_client.post(
            "/search/manual/hx-add",
            data={"title": payload, "author": payload, "info": payload},
        )
        assert added.status_code == 200, added.text

    manual = db.exec(
        select(ManualBookRequest).where(ManualBookRequest.user_username == "untrusted")
    ).one()
    page = admin_client.get("/wishlist")
    assert page.status_code == 200
    assert "<img src=x" not in page.text
    # the data block is not closed early and carries the title unchanged
    data = wishlist_data(page.text)[str(manual.id)]
    assert data["title"] == payload and data["author"] == payload

    detail = admin_client.get(f"/wishlist/hx-detail/{manual.id}")
    assert detail.status_code == 200
    assert payload not in detail.text and "<img src=x" not in detail.text
    assert (
        "&lt;/script&gt;&lt;img src=x onerror=&#34;document.title=1&#34;&gt;"
        in detail.text
    )


# -- settings: account -----------------------------------------------------
def test_account_page(admin_client: TestClient, db: Session) -> None:
    assert admin_client.get("/settings/account").status_code == 200

    key_response = admin_client.post(
        "/settings/account/hx-api-key", data={"name": "ui-key"}
    )
    assert key_response.status_code == 200, key_response.text
    key = db.exec(select(APIKey).where(APIKey.name == "ui-key")).one()

    toggled = admin_client.patch(f"/settings/account/hx-api-key/{key.id}/toggle")
    assert toggled.status_code == 200
    deleted = admin_client.delete(f"/settings/account/hx-api-key/{key.id}")
    assert deleted.status_code == 200

    changed = admin_client.post(
        "/settings/account/hx-password",
        data={
            "old_password": "rootpass",
            "password": "newrootpass",
            "confirm_password": "newrootpass",
        },
    )
    assert changed.status_code == 200, changed.text


# -- settings: audiobookshelf ---------------------------------------------
def test_audiobookshelf_page(admin_client: TestClient, abs_service: MockServer) -> None:
    assert admin_client.get("/settings/audiobookshelf").status_code == 200
    assert (
        admin_client.put(
            "/settings/audiobookshelf/hx-base-url",
            data={"base_url": f"{abs_service.base_url}/abs"},
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/settings/audiobookshelf/hx-api-token", data={"api_token": "mock-token"}
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/settings/audiobookshelf/hx-library", data={"library_id": "lib-1"}
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/settings/audiobookshelf/hx-check-downloaded",
            data={"check_downloaded": "true"},
        ).status_code
        == 204
    )


# -- settings: download ----------------------------------------------------
def test_download_page(admin_client: TestClient) -> None:
    assert admin_client.get("/settings/download").status_code == 200

    sliders = admin_client.post(
        "/settings/download/hx-sliders",
        data={
            "flac_from": "1",
            "flac_to": "1000",
            "m4b_from": "1",
            "m4b_to": "1000",
            "mp3_from": "1",
            "mp3_to": "1000",
            "unknown_audio_from": "1",
            "unknown_audio_to": "1000",
            "unknown_from": "1",
            "unknown_to": "1000",
            "min_seeders": "2",
            "name_ratio": "75",
            "title_ratio": "90",
            "auto_download": "on",
        },
    )
    assert sliders.status_code == 200, sliders.text

    flag = admin_client.post(
        "/settings/download/hx-flags", data={"flag": "freeleech", "score": "5"}
    )
    assert flag.status_code == 200, flag.text
    assert (
        admin_client.delete("/settings/download/hx-flags/freeleech").status_code == 200
    )
    assert admin_client.delete("/settings/download").status_code == 204


# -- settings: indexers ----------------------------------------------------
def test_indexers_page(admin_client: TestClient) -> None:
    assert admin_client.get("/settings/indexers").status_code == 200

    saved = admin_client.post(
        "/settings/indexers/hx-save",
        data={"indexer_select": "MyAnonamouse", "mam_session_id": "x", "enabled": "on"},
    )
    assert saved.status_code == 200, saved.text

    unknown = admin_client.post(
        "/settings/indexers/hx-save",
        data={"indexer_select": "Unknown", "x": "y"},
    )
    assert unknown.status_code == 200

    bad_file = admin_client.post(
        "/settings/indexers/hx-read-file", data={"file_path": "/does/not/exist"}
    )
    assert bad_file.status_code == 200


# -- settings: notifications ----------------------------------------------
def test_notifications_page(admin_client: TestClient, mock_server: MockServer) -> None:
    assert admin_client.get("/settings/notifications").status_code == 200

    created = admin_client.post(
        "/settings/notifications/hx-add",
        data={
            "name": "mock",
            "url": f"{mock_server.base_url}/notify/page",
            "event_type": "onNewRequest",
            "body_type": "text",
            "body": "hello",
            "headers": '{"X-Test": "yes"}',
        },
    )
    assert created.status_code == 200, created.text
    page = admin_client.get("/settings/notifications")
    assert page.status_code == 200
    # Edit form JSON must survive once-escaped; double escaping breaks Alpine.
    assert "\\&quot;X-Test\\&quot;: \\&quot;yes\\&quot;" in page.text
    assert "&amp;quot;" not in page.text

    listed = json_list(admin_client.get("/api/settings/notifications"))
    notif_id = as_dict(listed[0])["id"]

    tested = admin_client.post(f"/settings/notifications/hx-test/{notif_id}")
    assert tested.status_code == 204, tested.text
    assert mock_server.requests_to("/notify/page")

    updated = admin_client.put(
        f"/settings/notifications/hx-update/{notif_id}",
        data={
            "name": "mock2",
            "url": f"{mock_server.base_url}/notify/page",
            "event_type": "onNewRequest",
            "body_type": "text",
            "body": "hello2",
            "headers": "{}",
        },
    )
    assert updated.status_code == 200, updated.text

    toggled = admin_client.patch(f"/settings/notifications/hx-enable/{notif_id}")
    assert toggled.status_code == 200

    deleted = admin_client.delete(f"/settings/notifications/hx-delete/{notif_id}")
    assert deleted.status_code == 200


# -- settings: prowlarr ----------------------------------------------------
def test_prowlarr_page(admin_client: TestClient, prowlarr: MockServer) -> None:
    assert admin_client.get("/settings/prowlarr").status_code == 200
    assert (
        admin_client.put(
            "/settings/prowlarr/hx-api-key", data={"api_key": "new-key"}
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/settings/prowlarr/hx-base-url",
            data={"base_url": f"{prowlarr.base_url}/prowlarr"},
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/settings/prowlarr/hx-category", data={"c": ["3030"]}
        ).status_code
        == 200
    )
    assert (
        admin_client.put(
            "/settings/prowlarr/hx-indexers", data={"i": ["1"]}
        ).status_code
        == 200
    )
    page = admin_client.get("/settings/prowlarr")
    assert page.status_code == 200
    # Indexer data feeds an x-data literal; it must not be escaped twice.
    assert "&quot;MockIndexer&quot;" in page.text
    assert "&amp;quot;" not in page.text


# -- settings: security ----------------------------------------------------
def test_security_page(admin_client: TestClient) -> None:
    assert admin_client.get("/settings/security").status_code == 200

    updated = admin_client.post(
        "/settings/security/hx-update",
        data={
            "login_type": "basic",
            "access_token_expiry": "120",
            "min_password_length": "3",
        },
    )
    assert updated.status_code == 200, updated.text

    reset = admin_client.post("/settings/security/hx-reset-auth")
    assert reset.status_code == 204


# -- settings: users -------------------------------------------------------
def test_users_page(admin_client: TestClient) -> None:
    assert admin_client.get("/settings/users").status_code == 200

    created = admin_client.post(
        "/settings/users/hx-add",
        data={"username": "ui-user", "password": "pw", "group": "trusted"},
    )
    assert created.status_code == 200, created.text

    updated = admin_client.patch(
        "/settings/users/hx-update/ui-user", data={"group": "untrusted"}
    )
    assert updated.status_code == 200, updated.text

    deleted = admin_client.delete("/settings/users/hx-delete/ui-user")
    assert deleted.status_code == 200, deleted.text


# -- settings: logs --------------------------------------------------------
def test_logs_page(admin_client: TestClient) -> None:
    logger.info("ui-logs-marker")
    logger.error("ui-logs-<b>marker</b>")

    response = admin_client.get("/settings/logs")
    assert response.status_code == 200
    assert "ui-logs-marker" in response.text
    assert "ui-logs-&lt;b&gt;marker&lt;/b&gt;" in response.text
    assert response.text.count('aria-pressed="true"') == 4

    filtered = admin_client.get("/settings/logs?level=error")
    assert "ui-logs-&lt;b&gt;marker&lt;/b&gt;" in filtered.text
    assert "ui-logs-marker" not in filtered.text

    for i in range(260):
        logger.error(f"log-page-marker-{i}")

    newest = admin_client.get("/settings/logs?level=error")
    assert "log-page-marker-259" in newest.text
    assert "log-page-marker-0" not in newest.text
    assert "Load more (older logs)" in newest.text

    older = admin_client.get("/settings/logs?level=error&offset=250")
    assert "log-page-marker-0" in older.text
    assert "log-page-marker-259" not in older.text
    assert "Show newer logs" in older.text
    assert "Top of the 10,000 log history reached" in older.text
    assert older.text.index('id="log-lines"') < older.text.index(
        "Top of the 10,000 log history reached"
    )
    assert "Load more (older logs)" not in older.text


# -- static ----------------------------------------------------------------
