"""Exercise every /api endpoint against mock external services."""

from __future__ import annotations

import base64
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

import app.main
from app.internal.models import Audiobook, AudiobookRequest, ManualBookRequest
from app.internal.query import querying
from app.internal.ranking.quality import quality_config
from app.internal.recommendations.user_recommendations import UserSimsRecommendation
from tests.constants import ASIN, FULFILLED_ASIN, MANUAL_ID
from tests.http import as_dict, as_list, json_list, json_object
from tests.mock_services import MockServer


def test_health(admin_client: TestClient) -> None:
    assert admin_client.get("/api/health").status_code == 200


# -- users -----------------------------------------------------------------
def test_users(admin_client: TestClient, trusted_client: TestClient) -> None:
    assert admin_client.get("/api/users/").status_code == 200
    assert trusted_client.get("/api/users/").status_code == 403
    assert json_object(admin_client.get("/api/users/me"))["username"] == "root"
    assert admin_client.get("/api/users/root").status_code == 200
    assert admin_client.get("/api/users/missing").status_code == 404

    created = admin_client.post(
        "/api/users/",
        json={"username": "new", "password": "pw", "group": "trusted"},
    )
    assert created.status_code == 201
    assert json_object(created)["username"] == "new"

    duplicate = admin_client.post(
        "/api/users/", json={"username": "new", "password": "pw"}
    )
    assert duplicate.status_code == 409

    updated = admin_client.put(
        "/api/users/new", json={"group": "untrusted", "extra_data": "x"}
    )
    assert updated.status_code == 200
    assert json_object(updated)["group"] == "untrusted"

    assert (
        admin_client.put("/api/users/root", json={"group": "trusted"}).status_code
        == 400
    )
    assert admin_client.delete("/api/users/root").status_code == 400
    assert admin_client.delete("/api/users/new").status_code == 204
    assert admin_client.delete("/api/users/new").status_code == 404


# -- account ---------------------------------------------------------------
def test_account_api_keys(trusted_client: TestClient) -> None:
    assert json_list(trusted_client.get("/api/settings/account/api-keys")) == []

    created = trusted_client.post(
        "/api/settings/account/api-keys", json={"name": "test"}
    )
    assert created.status_code == 200
    key_id = json_object(created)["key"]
    assert key_id

    duplicate = trusted_client.post(
        "/api/settings/account/api-keys", json={"name": "test"}
    )
    assert duplicate.status_code == 400

    keys = json_list(trusted_client.get("/api/settings/account/api-keys"))
    assert len(keys) == 1
    kid = as_dict(keys[0])["id"]
    assert (
        trusted_client.patch(f"/api/settings/account/api-keys/{kid}/toggle").status_code
        == 204
    )
    assert (
        trusted_client.delete(f"/api/settings/account/api-keys/{kid}").status_code
        == 204
    )
    assert (
        trusted_client.patch(
            "/api/settings/account/api-keys/not-a-uuid/toggle"
        ).status_code
        == 400
    )
    assert (
        trusted_client.patch(
            f"/api/settings/account/api-keys/{uuid.uuid4()}/toggle"
        ).status_code
        == 404
    )


def test_account_password(trusted_client: TestClient) -> None:
    bad = trusted_client.put(
        "/api/settings/account/password",
        json={
            "old_password": "wrong",
            "new_password": "newpw",
            "confirm_password": "newpw",
        },
    )
    assert bad.status_code == 400

    changed = trusted_client.put(
        "/api/settings/account/password",
        json={
            "old_password": "trustedpass",
            "new_password": "newpw",
            "confirm_password": "newpw",
        },
    )
    assert changed.status_code == 204


# -- download settings -----------------------------------------------------
def test_download_settings(admin_client: TestClient) -> None:
    body = {
        "auto_download": True,
        "flac_range": {"from_kbits": 1, "to_kbits": 1000},
        "m4b_range": {"from_kbits": 1, "to_kbits": 1000},
        "mp3_range": {"from_kbits": 1, "to_kbits": 1000},
        "unknown_audio_range": {"from_kbits": 1, "to_kbits": 1000},
        "unknown_range": {"from_kbits": 1, "to_kbits": 1000},
        "min_seeders": 3,
        "name_ratio": 70,
        "title_ratio": 80,
    }
    assert admin_client.patch("/api/settings/download", json=body).status_code == 204
    got = json_object(admin_client.get("/api/settings/download"))
    assert got["auto_download"] is True
    assert got["min_seeders"] == 3
    assert got["name_ratio"] == 70


# -- security --------------------------------------------------------------
def test_security_basic(admin_client: TestClient) -> None:
    got = admin_client.get("/api/settings/security")
    assert got.status_code == 200
    assert json_object(got)["login_type"] == "basic"

    updated = admin_client.patch(
        "/api/settings/security",
        json={
            "login_type": "basic",
            "access_token_expiry": 120,
            "min_password_length": 3,
        },
    )
    assert updated.status_code == 204
    got = json_object(admin_client.get("/api/settings/security"))
    assert got["access_token_expiry"] == 120
    assert got["min_password_length"] == 3

    invalid = admin_client.patch(
        "/api/settings/security",
        json={"login_type": "basic", "min_password_length": 0},
    )
    assert invalid.status_code == 400

    assert admin_client.post("/api/settings/security/reset-auth").status_code == 204


def test_security_oidc(admin_client: TestClient, oidc_service: MockServer) -> None:
    body = {
        "login_type": "oidc",
        "oidc_endpoint": f"{oidc_service.base_url}/oidc/config",
        "oidc_client_id": "mock-client",
        "oidc_client_secret": "mock-secret",
        "oidc_scope": "openid profile",
        "oidc_username_claim": "preferred_username",
        "oidc_group_claim": "groups",
        "oidc_redirect_scheme": "auto",
    }
    response = admin_client.patch("/api/settings/security", json=body)
    assert response.status_code == 204, response.text
    assert oidc_service.requests_to("/oidc/config")


# -- audiobookshelf --------------------------------------------------------
def test_audiobookshelf(admin_client: TestClient, abs_service: MockServer) -> None:
    got = admin_client.get("/api/settings/audiobookshelf")
    assert got.status_code == 200
    assert len(as_list(json_object(got)["abs_libraries"])) == 1

    assert (
        admin_client.put(
            "/api/settings/audiobookshelf/base-url",
            data={"base_url": f"{abs_service.base_url}/abs"},
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/api/settings/audiobookshelf/api-token", data={"api_token": "mock-token"}
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/api/settings/audiobookshelf/library", data={"library_id": "lib-1"}
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/api/settings/audiobookshelf/check-downloaded",
            data={"check_downloaded": "true"},
        ).status_code
        == 204
    )

    # The same endpoints accept JSON bodies
    assert (
        admin_client.put(
            "/api/settings/audiobookshelf/base-url",
            json={"base_url": f"{abs_service.base_url}/abs"},
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/api/settings/audiobookshelf/api-token", json={"api_token": "mock-token"}
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/api/settings/audiobookshelf/library", json={"library_id": "lib-1"}
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/api/settings/audiobookshelf/check-downloaded",
            json={"check_downloaded": False},
        ).status_code
        == 204
    )
    got = json_object(admin_client.get("/api/settings/audiobookshelf"))
    assert got["abs_base_url"] == f"{abs_service.base_url}/abs"
    assert got["abs_api_token"] == "mock-token"
    assert got["abs_library_id"] == "lib-1"
    assert got["abs_check_downloaded"] is False
    assert (
        admin_client.put(
            "/api/settings/audiobookshelf/check-downloaded",
            json={"check_downloaded": True},
        ).status_code
        == 204
    )

    tested = admin_client.get("/api/settings/audiobookshelf/test-connection")
    assert tested.status_code == 200, tested.text
    tested_body = json_object(tested)
    assert tested_body["library_count"] == 1
    assert tested_body["triggered_scan"] is True


# -- prowlarr --------------------------------------------------------------
def test_prowlarr_settings(admin_client: TestClient, prowlarr: MockServer) -> None:
    got = admin_client.get("/api/settings/prowlarr")
    assert got.status_code == 200, got.text
    data = json_object(got)
    assert data["download_backend"] == "prowlarr"
    assert isinstance(data["base_url"], str)
    assert data["base_url"].endswith("/prowlarr")
    indexers = as_dict(data["indexers"])
    assert indexers["state"] == "ok"
    assert "1" in as_dict(indexers["indexers"])

    assert (
        admin_client.put(
            "/api/settings/prowlarr/api-key", json={"api_key": "new-key"}
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/api/settings/prowlarr/base-url",
            json={"base_url": prowlarr.base_url + "/prowlarr"},
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/api/settings/prowlarr/categories", json={"categories": [3030, 3040]}
        ).status_code
        == 204
    )
    assert (
        admin_client.put(
            "/api/settings/prowlarr/backend", json={"backend": "chaptarr"}
        ).status_code
        == 204
    )
    got = json_object(admin_client.get("/api/settings/prowlarr"))
    assert got["download_backend"] == "chaptarr"


def test_prowlarr_unconfigured(admin_client: TestClient) -> None:
    got = admin_client.get("/api/settings/prowlarr")
    assert got.status_code == 200
    indexers = as_dict(json_object(got)["indexers"])
    assert indexers["state"] == "failedFetch"


# -- notifications ---------------------------------------------------------
def test_notifications(admin_client: TestClient, mock_server: MockServer) -> None:
    assert admin_client.get("/api/settings/notifications").status_code == 200

    created = admin_client.post(
        "/api/settings/notifications",
        json={
            "name": "mock",
            "url": f"{mock_server.base_url}/notify/hook",
            "event_type": "onNewRequest",
            "body": '{"text": "{bookTitle}"}',
            "body_type": "json",
            "headers": '{"X-Test": "yes"}',
        },
    )
    assert created.status_code == 200, created.text
    notification = json_object(created)
    notif_id = notification["id"]
    assert notification["enabled"] is True

    assert len(json_list(admin_client.get("/api/settings/notifications"))) == 1

    tested = admin_client.post(f"/api/settings/notifications/{notif_id}/test")
    assert tested.status_code == 200, tested.text
    posted = mock_server.requests_to("/notify/hook")
    assert posted
    assert posted[-1]["headers"].get("X-Test") == "yes"

    toggled = admin_client.patch(f"/api/settings/notifications/{notif_id}/enable")
    assert toggled.status_code == 200
    assert json_object(toggled)["enabled"] is False

    inline = admin_client.post(
        "/api/settings/notifications/test",
        json={
            "name": "inline",
            "url": f"{mock_server.base_url}/notify/inline",
            "event_type": "onNewRequest",
            "body": "hello",
            "body_type": "text",
            "headers": "{}",
        },
    )
    assert inline.status_code == 200, inline.text
    assert mock_server.requests_to("/notify/inline")

    deleted = admin_client.delete(f"/api/settings/notifications/{notif_id}")
    assert deleted.status_code == 204
    assert (
        admin_client.delete(f"/api/settings/notifications/{notif_id}").status_code
        == 404
    )


def test_notifications_validation(admin_client: TestClient) -> None:
    invalid_headers = admin_client.post(
        "/api/settings/notifications",
        json={
            "name": "bad",
            "url": "http://example.com",
            "event_type": "onNewRequest",
            "body": "{}",
            "body_type": "json",
            "headers": "not json",
        },
    )
    assert invalid_headers.status_code == 400

    invalid_event = admin_client.post(
        "/api/settings/notifications",
        json={
            "name": "bad",
            "url": "http://example.com",
            "event_type": "nope",
            "body": "{}",
            "body_type": "json",
        },
    )
    assert invalid_event.status_code == 400

    invalid_body = admin_client.post(
        "/api/settings/notifications",
        json={
            "name": "bad",
            "url": "http://example.com",
            "event_type": "onNewRequest",
            "body": "[1]",
            "body_type": "json",
        },
    )
    assert invalid_body.status_code == 422


def test_notification_legacy_event_alias(admin_client: TestClient) -> None:
    cases = {
        "onSuccessfulDownload": "onFulfilled",
        "onFailedDownload": "onFailedFulfillment",
    }
    for legacy, current in cases.items():
        response = admin_client.post(
            "/api/settings/notifications",
            json={
                "name": legacy,
                "url": "http://example.com/notify",
                "event_type": legacy,
                "body": "hello",
                "body_type": "text",
            },
        )
        assert response.status_code == 200, response.text
        assert json_object(response)["event"] == current


# -- indexers --------------------------------------------------------------
def test_indexer_configurations(admin_client: TestClient) -> None:
    got = admin_client.get("/api/indexers/configurations")
    assert got.status_code == 200
    assert "MyAnonamouse" in json_object(got)


def test_update_indexer(admin_client: TestClient) -> None:
    updated = admin_client.patch(
        "/api/indexers/MyAnonamouse",
        json={"mam_session_id": "session", "enabled": "on"},
    )
    assert updated.status_code == 204, updated.text

    unknown = admin_client.patch("/api/indexers/Unknown", json={"x": "y"})
    assert unknown.status_code == 400

    bad_body = admin_client.patch("/api/indexers/MyAnonamouse", json=[1, 2])
    assert bad_body.status_code == 400


# -- requests --------------------------------------------------------------
def test_requests_list(admin_client: TestClient, trusted_client: TestClient) -> None:
    assert admin_client.get("/api/requests").status_code == 200
    assert admin_client.get("/api/requests?filter=fulfilled").status_code == 200
    assert admin_client.get("/api/requests?filter=not_fulfilled").status_code == 200
    # Deprecated aliases keep working.
    assert admin_client.get("/api/requests?filter=downloaded").status_code == 200
    assert admin_client.get("/api/requests?filter=not_downloaded").status_code == 200
    assert trusted_client.get("/api/requests").status_code == 200

    requests = [as_dict(item) for item in json_list(admin_client.get("/api/requests"))]
    book = as_dict(
        next(item for item in requests if as_dict(item["book"])["asin"] == ASIN)["book"]
    )
    assert book["fulfilled"] is False
    assert book["downloaded"] is False


def test_request_notes(admin_client: TestClient, trusted_client: TestClient) -> None:
    assert (
        trusted_client.put(
            f"/api/requests/{ASIN}/note", json={"note": "not allowed"}
        ).status_code
        == 403
    )
    assert (
        admin_client.put("/api/requests/missing/note", json={"note": "x"}).status_code
        == 404
    )
    assert (
        admin_client.put(
            f"/api/requests/{ASIN}/note", json={"note": "x" * 2001}
        ).status_code
        == 422
    )

    saved = admin_client.put(
        f"/api/requests/{ASIN}/note", json={"note": "  Cannot find a source  "}
    )
    assert saved.status_code == 204

    requests = [as_dict(item) for item in json_list(admin_client.get("/api/requests"))]
    book = next(
        as_dict(item["book"])
        for item in requests
        if as_dict(item["book"])["asin"] == ASIN
    )
    assert book["admin_note"] == "Cannot find a source"

    assert (
        admin_client.put(f"/api/requests/{ASIN}/note", json={"note": ""}).status_code
        == 204
    )
    requests = [as_dict(item) for item in json_list(admin_client.get("/api/requests"))]
    book = next(
        as_dict(item["book"])
        for item in requests
        if as_dict(item["book"])["asin"] == ASIN
    )
    assert book["admin_note"] is None

    assert (
        trusted_client.put(
            f"/api/requests/manual/{MANUAL_ID}/note", json={"note": "not allowed"}
        ).status_code
        == 403
    )
    assert (
        admin_client.put(
            "/api/requests/manual/00000000-0000-0000-0000-000000000000/note",
            json={"note": "x"},
        ).status_code
        == 404
    )
    assert (
        admin_client.put(
            f"/api/requests/manual/{MANUAL_ID}/note",
            json={"note": "Waiting for upload"},
        ).status_code
        == 204
    )
    manual = [
        as_dict(item) for item in json_list(admin_client.get("/api/requests/manual"))
    ]
    assert (
        next(item for item in manual if item["id"] == str(MANUAL_ID))["admin_note"]
        == "Waiting for upload"
    )


def test_create_request(admin_client: TestClient) -> None:
    created = admin_client.post(f"/api/requests/{ASIN}")
    assert created.status_code == 200, created.text
    assert as_dict(json_object(created)["book"])["asin"] == ASIN

    duplicate = admin_client.post(f"/api/requests/{ASIN}")
    assert duplicate.status_code == 409

    invalid_region = admin_client.post(f"/api/requests/{ASIN}?region=zz")
    assert invalid_region.status_code == 422

    missing = admin_client.post("/api/requests/B00MISSING")
    assert missing.status_code == 404


def test_manual_requests(admin_client: TestClient) -> None:
    created = admin_client.post(
        "/api/requests/manual",
        json={"title": "New Manual", "author": "A,B", "narrator": "C"},
    )
    assert created.status_code == 201

    listed = admin_client.get("/api/requests/manual")
    assert listed.status_code == 200
    ids = [as_dict(item)["id"] for item in json_list(listed)]
    assert str(MANUAL_ID) in ids

    updated = admin_client.put(
        f"/api/requests/manual/{MANUAL_ID}",
        json={"title": "Updated", "author": "X"},
    )
    assert updated.status_code == 204

    fulfilled = admin_client.patch(f"/api/requests/manual/{MANUAL_ID}/fulfilled")
    assert fulfilled.status_code == 204

    deleted = admin_client.delete(f"/api/requests/manual/{MANUAL_ID}")
    assert deleted.status_code == 204
    assert admin_client.delete(f"/api/requests/manual/{MANUAL_ID}").status_code == 404


def test_manual_request_permissions(trusted_client: TestClient) -> None:
    response = trusted_client.put(
        f"/api/requests/manual/{MANUAL_ID}",
        json={"title": "Updated", "author": "X"},
    )
    assert response.status_code == 403


def test_refresh_and_sources(admin_client: TestClient, prowlarr: MockServer) -> None:
    assert prowlarr.base_url
    refreshed = admin_client.post(f"/api/requests/{ASIN}/refresh")
    assert refreshed.status_code == 202, refreshed.text

    sources = admin_client.get(f"/api/requests/{ASIN}/sources")
    assert sources.status_code == 200, sources.text
    body = json_object(sources)
    assert body["state"] == "ok"
    assert as_dict(as_list(body["sources"])[0])["guid"] == "mock-guid-1"


def test_sources_unconfigured(admin_client: TestClient) -> None:
    response = admin_client.get(f"/api/requests/{ASIN}/sources")
    assert response.status_code == 400


def test_sources_missing_book(admin_client: TestClient, prowlarr: MockServer) -> None:
    assert prowlarr.base_url
    response = admin_client.get("/api/requests/does-not-exist/sources")
    assert response.status_code == 404


def test_download(
    admin_client: TestClient,
    prowlarr: MockServer,
    mock_server: MockServer,
    db: Session,
) -> None:
    assert prowlarr.base_url
    response = admin_client.post(
        f"/api/requests/{ASIN}/download",
        json={"guid": "mock-guid-1", "indexer_id": 1},
    )
    assert response.status_code == 204, response.text
    grabs = mock_server.requests_to("/prowlarr/api/v1/search")
    assert any(request["method"] == "POST" for request in grabs)
    db.expire_all()
    book = db.get(Audiobook, ASIN)
    assert book is not None
    # A successful grab fulfils the request even if Prowlarr's download fails.
    assert book.fulfilled is True


def test_auto_download(
    admin_client: TestClient, prowlarr: MockServer, mock_server: MockServer
) -> None:
    assert prowlarr.base_url
    response = admin_client.post(f"/api/requests/{ASIN}/auto-download")
    assert response.status_code == 204, response.text
    assert any(
        request["method"] == "POST"
        for request in mock_server.requests_to("/prowlarr/api/v1/search")
    )


def test_auto_download_reports_a_running_search(
    admin_client: TestClient, prowlarr: MockServer, mock_server: MockServer
) -> None:
    assert prowlarr.base_url
    querying.add(ASIN)
    try:
        response = admin_client.post(f"/api/requests/{ASIN}/auto-download")
        page = admin_client.post(
            f"/wishlist/hx-auto-download/{ASIN}", headers={"HX-Request": "true"}
        )
    finally:
        querying.discard(ASIN)
    assert response.status_code == 409, response.text
    assert "toast(" in page.text and "still running" in page.text  # the admin is told
    assert not mock_server.requests_to("/prowlarr/api/v1/search")


def test_request_starts_download_when_auto_download_is_on(
    trusted_client: TestClient,
    prowlarr: MockServer,
    mock_server: MockServer,
    db: Session,
) -> None:
    assert prowlarr.base_url
    quality_config.set_auto_download(db, True)
    assert trusted_client.delete(f"/api/requests/{ASIN}").status_code == 204

    assert trusted_client.post(f"/api/requests/{ASIN}").status_code == 200
    assert any(
        request["method"] == "POST"
        for request in mock_server.requests_to("/prowlarr/api/v1/search")
    )
    db.expire_all()
    book = db.get(Audiobook, ASIN)
    assert book is not None and book.fulfilled is True


def test_manual_request_keeps_its_date_when_edited(
    admin_client: TestClient, db: Session
) -> None:
    before = db.get(ManualBookRequest, MANUAL_ID)
    assert before is not None
    requested = before.updated_at
    assert (
        admin_client.put(
            f"/api/requests/manual/{MANUAL_ID}/note", json={"note": "later"}
        ).status_code
        < 300
    )
    db.expire_all()
    after = db.get(ManualBookRequest, MANUAL_ID)
    assert after is not None and after.admin_note == "later"
    assert after.updated_at == requested


def test_manual_triggers_by_role(
    admin_client: TestClient, trusted_client: TestClient, prowlarr: MockServer
) -> None:
    assert prowlarr.base_url
    assert trusted_client.post(f"/api/requests/{ASIN}/refresh").status_code == 403
    assert admin_client.post(f"/api/requests/{ASIN}/refresh").status_code == 202
    assert trusted_client.post(f"/api/requests/{ASIN}/auto-download").status_code == 204
    assert admin_client.post(f"/api/requests/{ASIN}/auto-download").status_code == 204


def test_auto_download_needs_own_request(
    trusted_client: TestClient,
    prowlarr: MockServer,
    mock_server: MockServer,
    db: Session,
) -> None:
    assert prowlarr.base_url
    own = db.get(AudiobookRequest, (ASIN, "trusted"))
    assert own is not None
    db.delete(own)
    db.add(AudiobookRequest(asin=ASIN, user_username="root"))
    db.commit()
    assert trusted_client.post(f"/api/requests/{ASIN}/auto-download").status_code == 404
    assert (
        trusted_client.post(f"/api/requests/{MANUAL_ID}/auto-download").status_code
        == 404
    )
    assert not mock_server.requests_to("/prowlarr/api/v1/search")


def test_auto_download_refuses_untrusted(prowlarr: MockServer) -> None:
    assert prowlarr.base_url
    auth = base64.b64encode(b"untrusted:untrustedpass").decode()
    with TestClient(
        app.main.app,
        headers={"Authorization": f"Basic {auth}"},
        raise_server_exceptions=False,
    ) as untrusted_client:
        response = untrusted_client.post(f"/api/requests/{ASIN}/auto-download")
    assert response.status_code == 403


def test_auto_download_reports_no_sources(
    admin_client: TestClient, prowlarr: MockServer
) -> None:
    prowlarr.state["search_results"] = []
    response = admin_client.post(f"/api/requests/{ASIN}/auto-download")
    assert response.status_code == 404, response.text
    assert response.json()["detail"] == "No sources found"


def test_auto_download_of_fulfilled_book_is_admin_only(
    admin_client: TestClient,
    trusted_client: TestClient,
    prowlarr: MockServer,
    mock_server: MockServer,
) -> None:
    assert prowlarr.base_url
    refused = trusted_client.post(f"/api/requests/{FULFILLED_ASIN}/auto-download")
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"] == "This request is already fulfilled"
    assert not mock_server.requests_to("/prowlarr/api/v1/search")
    again = admin_client.post(f"/api/requests/{FULFILLED_ASIN}/auto-download")
    assert again.status_code == 204, again.text


def test_sources_response_hides_the_downloaded_flag(
    admin_client: TestClient, prowlarr: MockServer
) -> None:
    assert prowlarr.base_url
    response = admin_client.get(f"/api/requests/{ASIN}/sources")
    assert response.status_code == 200, response.text
    assert "downloaded" not in response.json()


def test_mark_fulfilled(admin_client: TestClient, trusted_client: TestClient) -> None:
    response = admin_client.patch(f"/api/requests/{ASIN}/fulfilled")
    assert response.status_code == 204
    assert admin_client.patch("/api/requests/missing/fulfilled").status_code == 404
    assert (
        trusted_client.patch(f"/api/requests/{FULFILLED_ASIN}/fulfilled").status_code
        == 403
    )

    # Deprecated alias.
    legacy = admin_client.patch(f"/api/requests/{FULFILLED_ASIN}/downloaded")
    assert legacy.status_code == 204
    assert legacy.headers["deprecation"] == "true"


def test_mark_pending(
    admin_client: TestClient, trusted_client: TestClient, db: Session
) -> None:
    assert (
        trusted_client.delete(f"/api/requests/{FULFILLED_ASIN}/fulfilled").status_code
        == 403
    )
    assert (
        admin_client.delete(f"/api/requests/{FULFILLED_ASIN}/fulfilled").status_code
        == 204
    )
    book = db.get(Audiobook, FULFILLED_ASIN)
    assert book is not None and book.fulfilled is False
    assert admin_client.delete("/api/requests/B00MISSING/fulfilled").status_code == 404

    assert (
        admin_client.patch(f"/api/requests/manual/{MANUAL_ID}/fulfilled").status_code
        == 204
    )
    assert (
        admin_client.delete(f"/api/requests/manual/{MANUAL_ID}/fulfilled").status_code
        == 204
    )
    db.expire_all()
    manual = db.get(ManualBookRequest, MANUAL_ID)
    assert manual is not None and manual.fulfilled is False


def test_owner_can_delete_own_manual_request(trusted_client: TestClient) -> None:
    # MANUAL_ID belongs to root
    assert trusted_client.delete(f"/api/requests/manual/{MANUAL_ID}").status_code == 403
    created = trusted_client.post(
        "/api/requests/manual", json={"title": "Mine", "author": "A"}
    )
    assert created.status_code == 201
    mine = [
        as_dict(r)["id"]
        for r in json_list(trusted_client.get("/api/requests/manual"))
        if as_dict(r)["title"] == "Mine"
    ]
    assert trusted_client.delete(f"/api/requests/manual/{mine[0]}").status_code == 204


def test_admin_can_download_a_fulfilled_request(
    admin_client: TestClient, prowlarr: MockServer, mock_server: MockServer
) -> None:
    assert prowlarr.base_url
    response = admin_client.post(f"/api/requests/{FULFILLED_ASIN}/auto-download")
    assert response.status_code == 204, response.text
    assert any(
        request["method"] == "POST"
        for request in mock_server.requests_to("/prowlarr/api/v1/search")
    )


def test_delete_request(admin_client: TestClient, trusted_client: TestClient) -> None:
    assert trusted_client.delete(f"/api/requests/{ASIN}").status_code == 204
    assert admin_client.delete(f"/api/requests/{FULFILLED_ASIN}").status_code == 204


# -- search ----------------------------------------------------------------
def test_search(admin_client: TestClient) -> None:
    assert json_list(admin_client.get("/api/search")) == []
    assert admin_client.get("/api/search?q=doesnotexist&region=zz").status_code == 422

    results = admin_client.get("/api/search?q=harry+potter&num_results=1")
    assert results.status_code == 200, results.text
    assert json_list(results)


def test_search_suggestions(admin_client: TestClient) -> None:
    suggestions = admin_client.get("/api/search/suggestions?q=harry")
    assert suggestions.status_code == 200, suggestions.text
    assert json_list(suggestions)


def test_search_abs_marking(admin_client: TestClient, abs_service: MockServer) -> None:
    results = admin_client.get("/api/search?q=harry+potter&num_results=1")
    assert results.status_code == 200
    assert abs_service.requests_to("/abs/api/libraries/lib-1/search")


# -- openapi ---------------------------------------------------------------
def _get(value: object, *keys: str) -> object:
    for key in keys:
        value = as_dict(value)[key]
    return value


def test_openapi_spec(admin_client: TestClient) -> None:
    spec = json_object(admin_client.get("/openapi.json"))
    paths = as_dict(spec["paths"])

    # Manually parsed bodies are still documented.
    indexer = as_dict(_get(paths, "/api/indexers/{indexer}", "patch"))
    assert "requestBody" in indexer
    assert "204" in as_dict(indexer["responses"])

    for endpoint in (
        "base-url",
        "api-token",
        "library",
        "check-downloaded",
    ):
        body = as_dict(
            _get(
                paths,
                f"/api/settings/audiobookshelf/{endpoint}",
                "put",
                "requestBody",
            )
        )
        content = as_dict(body["content"])
        assert set(content) == {
            "application/json",
            "application/x-www-form-urlencoded",
        }
        for media in content.values():
            assert as_dict(as_dict(media)["schema"])["properties"]

    event_type = as_dict(
        _get(
            spec,
            "components",
            "schemas",
            "NotificationRequest",
            "properties",
            "event_type",
        )
    )
    assert event_type["enum"] == [
        "onNewRequest",
        "onFulfilled",
        "onFailedFulfillment",
    ]

    # Response codes match what the handlers return.
    assert "204" in as_dict(
        _get(paths, "/api/requests/{asin_or_uuid}", "delete", "responses")
    )
    assert "202" in as_dict(
        _get(paths, "/api/requests/{asin_or_uuid}/refresh", "post", "responses")
    )

    # Comma-separated seed ASINs are documented.
    params = as_list(_get(paths, "/api/recommendations/user", "get", "parameters"))
    seed = next(p for p in params if as_dict(p)["name"] == "seed_asins")
    assert "comma-separated" in str(as_dict(seed)["description"])

    # Legacy state names remain, marked deprecated alongside the new ones.
    assert as_dict(_get(paths, "/api/requests/{asin_or_uuid}/downloaded", "patch"))[
        "deprecated"
    ]
    assert "deprecated" not in as_dict(
        _get(paths, "/api/requests/{asin_or_uuid}/fulfilled", "patch")
    )
    assert "deprecated" not in as_dict(
        _get(paths, "/api/settings/audiobookshelf/check-downloaded", "put")
    )
    filter_param = next(
        p
        for p in as_list(_get(paths, "/api/requests", "get", "parameters"))
        if as_dict(p)["name"] == "filter"
    )
    assert "deprecated" in str(as_dict(filter_param)["description"]).lower()
    recommendation_params = as_list(
        _get(paths, "/api/recommendations/popular", "get", "parameters")
    )
    legacy = next(
        p for p in recommendation_params if as_dict(p)["name"] == "exclude_downloaded"
    )
    assert as_dict(legacy)["deprecated"]


# -- recommendations -------------------------------------------------------
def test_recommendations_local(admin_client: TestClient) -> None:
    assert admin_client.get("/api/recommendations/popular").status_code == 200
    assert admin_client.get("/api/recommendations/recent").status_code == 200


def test_recommendations_user(admin_client: TestClient) -> None:
    response = admin_client.get("/api/recommendations/user")
    assert response.status_code == 200, response.text
    assert "recommendations" in json_object(response)


def test_recommendations_user_seed_asins(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[list[str] | None] = []

    async def fake(
        *, seed_asins: list[str] | None = None, **_: object
    ) -> UserSimsRecommendation:
        captured.append(seed_asins)
        return UserSimsRecommendation(recommendations=[], total=0)

    monkeypatch.setattr(
        "app.routers.api.recommendations.get_user_sims_recommendations", fake
    )

    comma = admin_client.get("/api/recommendations/user?seed_asins=A,B")
    assert comma.status_code == 200, comma.text
    repeated = admin_client.get("/api/recommendations/user?seed_asins=A&seed_asins=B")
    assert repeated.status_code == 200, repeated.text
    assert captured == [["A", "B"], ["A", "B"]]


def test_recommendations_fallback(admin_client: TestClient) -> None:
    response = admin_client.get("/api/recommendations/fallback?limit=1")
    assert response.status_code == 200, response.text


def test_recommendations_categories(admin_client: TestClient) -> None:
    response = admin_client.get("/api/recommendations/categories")
    assert response.status_code == 200, response.text
