import base64
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Self, cast, override
from urllib.parse import parse_qs, urlsplit

import aiohttp
import jwt
import pytest
import requests
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner
from sqlalchemy import make_url
from sqlmodel import Session, delete, select
from structlog.testing import capture_logs

import app.main
from app.internal.auth import authentication, session_middleware
from app.internal.auth.authentication import create_api_key, create_user, ph
from app.internal.auth.config import auth_config
from app.internal.auth.login_types import LoginTypeEnum
from app.internal.auth.oidc_config import oidc_config
from app.internal.env_settings import DBSettings
from app.internal.models import (
    APIKey,
    Audiobook,
    AudiobookRequest,
    Config,
    EventEnum,
    GroupEnum,
    ManualBookRequest,
    Notification,
    NotificationBodyTypeEnum,
    User,
)
from app.internal.prowlarr.util import prowlarr_config
from app.internal.ranking.quality import quality_config
from app.internal.recommendations import user_recommendations
from app.util import db as db_module
from app.util import fetch_js
from app.util.cache import SimpleCache
from app.util.db import engine
from app.util.log import snapshot_logs
from tests.conftest import _basic  # pyright: ignore[reportPrivateUsage]
from tests.constants import ASIN, MANUAL_ID
from tests.http import as_dict, json_list, json_object
from tests.mock_services import MockRequest, MockServer


def test_multipart_charset_does_not_block(anon_client: TestClient) -> None:
    username = "9" * 100_000
    body = (
        f'--X\r\nContent-Disposition: form-data; name="username"\r\n\r\n{username}\r\n'
        + '--X\r\nContent-Disposition: form-data; name="password"\r\n\r\nx\r\n--X--\r\n'
    ).encode()
    start = time.perf_counter()
    anon_client.post(
        "/auth/login/hx-login",
        content=body,
        headers={"Content-Type": "multipart/form-data; boundary=X; charset=punycode"},
    )
    assert time.perf_counter() - start < 1


class _TamperedResponse:
    ok: bool = True
    status_code: int = 200
    content: bytes = b"alert('tampered')"


def test_fetch_scripts_rejects_tampered_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_get(_url: str, timeout: int) -> _TamperedResponse:
        assert timeout == 30
        return _TamperedResponse()

    (tmp_path / "static").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(requests, "get", fake_get)
    with pytest.raises(RuntimeError):
        fetch_js.fetch_scripts(True)
    assert list((tmp_path / "static").iterdir()) == []


_UNSAFE_REDIRECTS = [
    "javascript:alert(1)",
    "https://evil.example",
    "//evil.example",
    "/\\evil.example",
    "/\t/evil.example",
]


def _forms_login(client: TestClient, redirect_uri: str = "/"):
    return client.post(
        "/auth/login/hx-login",
        data={"username": "root", "password": "rootpass", "redirect_uri": redirect_uri},
    )


@pytest.mark.parametrize("target", _UNSAFE_REDIRECTS)
def test_login_rejects_unsafe_redirect(
    anon_client: TestClient, db: Session, target: str
) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.forms)
    response = anon_client.get("/auth/login", params={"redirect_uri": target})
    assert 'name="redirect_uri" value="/"' in response.text

    response = _forms_login(anon_client, target)
    assert response.headers["HX-Redirect"] == "/"

    response = anon_client.get(
        "/auth/login", params={"redirect_uri": target}, follow_redirects=False
    )
    assert response.headers["location"] == "/"


def test_login_keeps_local_redirect(anon_client: TestClient, db: Session) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.forms)
    response = anon_client.get("/auth/login", params={"redirect_uri": "/wishlist"})
    assert 'name="redirect_uri" value="/wishlist"' in response.text

    response = _forms_login(anon_client, "/wishlist")
    assert response.headers["HX-Redirect"] == "/wishlist"

    response = anon_client.get(
        "/auth/login", params={"redirect_uri": "/wishlist"}, follow_redirects=False
    )
    assert response.headers["location"] == "/wishlist"


def test_oidc_callback_rejects_unsafe_redirect(
    anon_client: TestClient, db: Session, oidc_service: MockServer
) -> None:
    _ = oidc_service
    auth_config.set_login_type(db, LoginTypeEnum.oidc)
    state = _oidc_state(db, redirect_uri="javascript:alert(1)")
    anon_client.cookies.set("oidc_state", "n")
    response = anon_client.get("/auth/oidc", params={"code": "abc", "state": state})
    assert response.status_code == 200, response.text
    assert "javascript:" not in response.text
    assert 'window.location.href = "/";' in response.text


def _cookie_client(cookie: str) -> TestClient:
    client = TestClient(app.main.app, raise_server_exceptions=False)
    client.cookies.set("session", cookie)
    return client


def _login_cookie(db: Session) -> tuple[str, str]:
    client = TestClient(app.main.app, raise_server_exceptions=False)
    auth_config.set_login_type(db, LoginTypeEnum.forms)
    response = _forms_login(client)
    assert response.status_code == 200, response.text
    return client.cookies["session"], response.headers["set-cookie"]


def _is_logged_in(cookie: str) -> bool:
    return _cookie_client(cookie).get("/api/users/me").status_code == 200


_SECURITY_FORM = {"login_type": "forms", "min_password_length": "1"}


def test_reset_secret_survives_settings_save(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(session_middleware, "REFRESH_SECONDS", 0)
    cookie_a, _ = _login_cookie(db)
    assert _is_logged_in(cookie_a)

    response = _cookie_client(cookie_a).post("/settings/security/hx-reset-auth")
    assert response.status_code == 204
    assert not _is_logged_in(cookie_a)

    cookie_b, _ = _login_cookie(db)
    response = _cookie_client(cookie_b).post(
        "/settings/security/hx-update",
        data=_SECURITY_FORM | {"access_token_expiry": "10080"},
    )
    assert response.status_code == 200, response.text
    assert not _is_logged_in(cookie_a)
    assert _is_logged_in(cookie_b)


def test_session_cookie_uses_configured_expiry(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(session_middleware, "REFRESH_SECONDS", 0)
    cookie, _ = _login_cookie(db)
    response = _cookie_client(cookie).post(
        "/settings/security/hx-update",
        data=_SECURITY_FORM | {"access_token_expiry": "5"},
    )
    assert response.status_code == 200, response.text

    cookie, set_cookie = _login_cookie(db)
    assert "Max-Age=300;" in set_cookie

    response = _cookie_client(cookie).post("/settings/security/hx-reset-auth")
    assert response.status_code == 204
    _, set_cookie = _login_cookie(db)
    assert "Max-Age=300;" in set_cookie


def test_session_options_are_not_read_on_every_request(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(session_middleware, "REFRESH_SECONDS", 0)
    cookie, _ = _login_cookie(db)
    monkeypatch.setattr(session_middleware, "REFRESH_SECONDS", 3600)
    assert _is_logged_in(cookie)

    auth_config.set(db, "auth_secret", "changed")
    assert _is_logged_in(cookie)
    monkeypatch.setattr(session_middleware, "REFRESH_SECONDS", 0)
    assert not _is_logged_in(cookie)


def _create_api_key(client: TestClient, name: str = "key") -> str:
    response = client.post("/api/settings/account/api-keys", json={"name": name})
    assert response.status_code == 200, response.text
    return str(json_object(response)["key"])


def _bearer_status(client: TestClient, key: str) -> int:
    return client.get(
        "/api/users/me", headers={"Authorization": f"Bearer {key}"}
    ).status_code


def test_disabled_api_key_is_rejected(
    trusted_client: TestClient, anon_client: TestClient
) -> None:
    key = _create_api_key(trusted_client)
    kid = as_dict(json_list(trusted_client.get("/api/settings/account/api-keys"))[0])[
        "id"
    ]
    toggle = f"/api/settings/account/api-keys/{kid}/toggle"
    assert _bearer_status(anon_client, key) == 200

    assert trusted_client.patch(toggle).status_code == 204
    assert _bearer_status(anon_client, key) == 401

    assert trusted_client.patch(toggle).status_code == 204
    assert _bearer_status(anon_client, key) == 200


def test_new_api_key_is_stored_as_digest(
    trusted_client: TestClient, anon_client: TestClient, db: Session
) -> None:
    key = _create_api_key(trusted_client)
    stored = db.exec(select(APIKey)).one()
    assert stored.key_hash == "sha256:" + hashlib.sha256(key.encode()).hexdigest()
    assert _bearer_status(anon_client, key) == 200


def test_legacy_api_key_is_upgraded(anon_client: TestClient, db: Session) -> None:
    key = "legacy-key"
    db.add(APIKey(user_username="trusted", name="old", key_hash=ph.hash(key)))
    db.commit()
    assert _bearer_status(anon_client, key) == 200
    db.expire_all()
    stored = db.exec(select(APIKey)).one()
    assert stored.key_hash == "sha256:" + hashlib.sha256(key.encode()).hexdigest()
    assert _bearer_status(anon_client, key) == 200


def test_invalid_bearer_cost_is_constant(anon_client: TestClient, db: Session) -> None:
    root = db.get(User, "root")
    assert root
    for i in range(30):
        db.add(create_api_key(root, f"k{i}")[0])
    db.commit()
    _ = _bearer_status(anon_client, "nope")
    start = time.perf_counter()
    assert _bearer_status(anon_client, "nope") == 401
    assert time.perf_counter() - start < 0.1


def test_api_keys_are_capped(trusted_client: TestClient) -> None:
    for i in range(25):
        _ = _create_api_key(trusted_client, f"k{i}")
    response = trusted_client.post(
        "/api/settings/account/api-keys", json={"name": "k25"}
    )
    assert response.status_code == 400
    response = trusted_client.post("/settings/account/hx-api-key", data={"name": "k26"})
    assert "k26" not in response.text
    assert len(json_list(trusted_client.get("/api/settings/account/api-keys"))) == 25


def test_api_key_name_is_capped(trusted_client: TestClient) -> None:
    response = trusted_client.post(
        "/api/settings/account/api-keys", json={"name": "x" * 101}
    )
    assert response.status_code == 422
    response = trusted_client.post(
        "/settings/account/hx-api-key", data={"name": "x" * 101}
    )
    assert response.status_code == 200
    assert json_list(trusted_client.get("/api/settings/account/api-keys")) == []


def test_oidc_callback_disabled_unless_oidc_login(
    anon_client: TestClient, db: Session, oidc_service: MockServer
) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.forms)
    response = anon_client.get("/auth/oidc", params={"code": "abc"})
    assert response.status_code == 404
    assert not oidc_service.requests_to("/oidc/token")
    assert "session" not in anon_client.cookies
    assert db.get(User, "oidc-user") is None


def _oidc_state(
    db: Session, nonce: str = "n", exp_in: int = 600, redirect_uri: str = "/"
) -> str:
    return jwt.encode(
        {"redirect_uri": redirect_uri, "nonce": nonce, "exp": time.time() + exp_in},
        auth_config.get_auth_secret(db),
        algorithm="HS256",
    )


def _start_oidc_login(client: TestClient) -> str:
    response = client.get("/auth/login", follow_redirects=False)
    assert response.status_code == 302, response.text
    return parse_qs(urlsplit(response.headers["location"]).query)["state"][0]


def _oidc_callback(client: TestClient, state: str | None):
    params = {"code": "abc"} | ({"state": state} if state else {})
    return client.get("/auth/oidc", params=params, follow_redirects=False)


def _oidc_login(client: TestClient):
    return _oidc_callback(client, _start_oidc_login(client))


def _oidc_sub(db: Session, username: str) -> str | None:
    db.expire_all()
    user = db.get(User, username)
    assert user
    return user.oidc_sub


def test_oidc_login_binds_subject(
    anon_client: TestClient, db: Session, oidc_service: MockServer
) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.oidc)
    oidc_service.state["oidc_userinfo"] = {"sub": "sub-1", "preferred_username": "root"}
    assert _oidc_login(anon_client).status_code == 200
    assert _oidc_sub(db, "root") == "sub-1"

    oidc_service.state["oidc_userinfo"] = {"sub": "sub-2", "preferred_username": "root"}
    other = TestClient(app.main.app, raise_server_exceptions=False)
    response = _oidc_login(other)
    assert response.status_code == 302
    assert response.headers["location"].startswith("/auth/oidc/invalid")
    assert "session" not in other.cookies
    assert _oidc_sub(db, "root") == "sub-1"

    oidc_service.state["oidc_userinfo"] = {"preferred_username": "root"}
    response = _oidc_login(other)
    assert response.headers["location"].startswith("/auth/oidc/invalid")
    assert "session" not in other.cookies


def test_oidc_new_user_gets_subject_and_endpoint_change_clears_it(
    admin_client: TestClient, db: Session, oidc_service: MockServer
) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.oidc)
    assert _oidc_login(TestClient(app.main.app)).status_code == 200
    assert _oidc_sub(db, "oidc-user") == "oidc-user"

    auth_config.set_login_type(db, LoginTypeEnum.basic)
    response = admin_client.get("/api/users/oidc-user")
    assert response.status_code == 200
    assert "oidc_sub" not in response.text
    body = {
        "login_type": "oidc",
        "oidc_endpoint": f"{oidc_service.base_url}/oidc/config",
        "oidc_client_id": "mock-client",
        "oidc_client_secret": "mock-secret",
        "oidc_scope": "openid profile",
        "oidc_username_claim": "preferred_username",
    }
    response = admin_client.patch("/api/settings/security", json=body)
    assert response.status_code == 204, response.text
    assert _oidc_sub(db, "oidc-user") == "oidc-user"

    auth_config.set_login_type(db, LoginTypeEnum.basic)
    body["oidc_endpoint"] += "?other"
    response = admin_client.patch("/api/settings/security", json=body)
    assert response.status_code == 204, response.text
    assert _oidc_sub(db, "oidc-user") is None


def test_oidc_state_is_bound_to_browser(
    anon_client: TestClient, db: Session, oidc_service: MockServer
) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.oidc)
    response = anon_client.get("/auth/login", follow_redirects=False)
    cookie = response.headers["set-cookie"].lower()
    assert "oidc_state=" in cookie and "httponly" in cookie
    assert "samesite=lax" in cookie and "max-age=600" in cookie

    def refused(client: TestClient, state: str | None) -> None:
        response = _oidc_callback(client, state)
        assert response.status_code == 302
        assert response.headers["location"].startswith("/auth/oidc/invalid")
        assert "session" not in client.cookies

    victim = TestClient(app.main.app, raise_server_exceptions=False)
    _ = _start_oidc_login(victim)
    refused(victim, None)
    refused(victim, _start_oidc_login(anon_client))
    refused(TestClient(app.main.app), _start_oidc_login(anon_client))
    expired = TestClient(app.main.app)
    expired.cookies.set("oidc_state", "n")
    refused(expired, _oidc_state(db, exp_in=-60))
    assert not oidc_service.requests_to("/oidc/token")
    assert db.get(User, "oidc-user") is None

    response = _oidc_callback(anon_client, _start_oidc_login(anon_client))
    assert response.status_code == 200, response.text
    assert "session" in anon_client.cookies
    assert "oidc_state" not in anon_client.cookies
    assert db.get(User, "oidc-user") is not None


def _oidc_group(db: Session, oidc_service: MockServer, user: str, groups: object):
    oidc_service.state["oidc_userinfo"] = {
        "sub": user,
        "preferred_username": user,
        "groups": groups,
    }
    assert _oidc_login(TestClient(app.main.app)).status_code == 200
    db.expire_all()
    found = db.get(User, user)
    assert found
    return found.group


def test_oidc_group_sync(db: Session, oidc_service: MockServer) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.oidc)
    assert _oidc_group(db, oidc_service, "u", ["untrusted", "Admin"]) == "admin"
    assert _oidc_group(db, oidc_service, "u", []) == "untrusted"
    assert _oidc_group(db, oidc_service, "u", ["trusted", "other"]) == "trusted"
    assert _oidc_group(db, oidc_service, "root", []) == "admin"
    assert _oidc_group(db, oidc_service, "u", ["admin"]) == "admin"

    oidc_config.set(db, "oidc_group_claim", "")
    assert _oidc_group(db, oidc_service, "u", []) == "admin"


def test_oidc_provider_error_shows_invalid_page(
    anon_client: TestClient, db: Session, oidc_service: MockServer
) -> None:
    _ = oidc_service
    auth_config.set_login_type(db, LoginTypeEnum.oidc)
    response = anon_client.get(
        "/auth/oidc", params={"error": "access_denied"}, follow_redirects=False
    )
    assert response.status_code == 302
    assert response.headers["location"] == "/auth/oidc/invalid?error=access_denied"


def test_logout_rejects_non_http_logout_url(
    anon_client: TestClient, db: Session, oidc_service: MockServer
) -> None:
    _ = oidc_service
    auth_config.set_login_type(db, LoginTypeEnum.oidc)
    assert _oidc_login(anon_client).status_code == 200
    oidc_config.set(db, "oidc_logout_url", "javascript:alert(1)")
    response = anon_client.post("/auth/logout")
    assert response.status_code == 204
    assert response.headers["HX-Redirect"] == "/login"


def _add_user(client: TestClient, name: str, headers: dict[str, str]):
    return client.post(
        "/settings/users/hx-add",
        data={"username": name, "password": "pw", "group": "admin"},
        headers=headers,
    )


def test_cross_site_requests_are_blocked(
    admin_client: TestClient, anon_client: TestClient, db: Session
) -> None:
    response = _add_user(admin_client, "evil1", {"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403
    assert response.json()["detail"] == (
        "Cross-site request blocked. Behind a reverse proxy, forward the original Host header."
    )
    response = _add_user(admin_client, "evil2", {"Origin": "https://evil.example"})
    assert response.status_code == 403
    response = _add_user(admin_client, "evil3", {"Origin": "null"})
    assert response.status_code == 403
    assert db.get(User, "evil1") is None and db.get(User, "evil2") is None

    response = _add_user(admin_client, "ok1", {"Sec-Fetch-Site": "same-origin"})
    assert response.status_code == 200
    response = _add_user(admin_client, "ok2", {"Origin": "https://testserver"})
    assert response.status_code == 200
    assert db.get(User, "ok1") and db.get(User, "ok2")

    key = _create_api_key(admin_client)
    response = anon_client.post(
        "/api/settings/account/api-keys",
        json={"name": "k2"},
        headers={"Authorization": f"Bearer {key}", "Origin": "https://evil.example"},
    )
    assert response.status_code == 200, response.text
    response = admin_client.get(
        "/api/users/me", headers={"Origin": "https://evil.example"}
    )
    assert response.status_code == 200

    # plain HTTP behind a Host-rewriting proxy: no Sec-Fetch-Site, Origin differs from Host
    proxied = {"Origin": "http://abr.lan", "Host": "abr:8000"}
    response = _add_user(admin_client, "ok3", {**proxied, "HX-Request": "true"})
    assert response.status_code == 200
    response = _add_user(admin_client, "evil4", proxied)
    assert response.status_code == 403
    # htmx turns the 403 into an error toast
    response = _add_user(
        admin_client, "evil5", {"Sec-Fetch-Site": "cross-site", "HX-Request": "true"}
    )
    assert "Cross-site request blocked" in response.text
    assert db.get(User, "ok3")
    assert db.get(User, "evil4") is None and db.get(User, "evil5") is None


def _chunked(body: bytes, size: int = 64 * 1024) -> Iterator[bytes]:
    for i in range(0, len(body), size):
        yield body[i : i + size]


def test_request_body_is_capped(
    anon_client: TestClient, admin_client: TestClient, db: Session
) -> None:
    big = b"[" + b"[]," * 700_000 + b"[]]"
    response = anon_client.post(
        "/api/requests/manual",
        content=big,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413

    manual = b'{"title": "Small", "author": "A"}'
    response = admin_client.post(
        "/api/requests/manual",
        content=_chunked(manual),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 201, response.text

    title = b"x" * 2_000_000
    response = admin_client.post(
        "/api/requests/manual",
        content=_chunked(b'{"title": "' + title + b'", "author": "A"}'),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    titles = [r.title for r in db.exec(select(ManualBookRequest)).all()]
    assert sorted(titles) == ["Manual Book", "Small"]


_CSP = "form-action 'self'; base-uri 'self'; object-src 'none'"


def test_security_headers(admin_client: TestClient) -> None:
    for path in ("/", "/api/users/me"):
        response = admin_client.get(path)
        assert response.status_code == 200
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert "X-Frame-Options" not in response.headers
        assert response.headers["Referrer-Policy"] == "same-origin"
        assert response.headers["Cache-Control"] == "private"
        assert response.headers["Content-Security-Policy"] == _CSP

    response = admin_client.get("/static/globals.css")
    assert response.headers["Cache-Control"] == f"public, max-age={60 * 60 * 24 * 365}"
    assert "Content-Security-Policy" not in response.headers
    assert response.headers["X-Content-Type-Options"] == "nosniff"

    response = admin_client.get("/docs")
    assert response.headers["Content-Security-Policy"] == _CSP


def test_session_cookie_secure_over_https(db: Session) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.forms)
    for base_url, secure in (
        ("https://testserver", True),
        ("http://testserver", False),
    ):
        client = TestClient(app.main.app, base_url=base_url)
        response = _forms_login(client)
        assert response.status_code == 200, response.text
        cookie = response.headers["set-cookie"].lower()
        assert cookie.startswith("session=")
        assert ("; secure" in cookie) == secure


def test_large_htmx_error_becomes_toast(admin_client: TestClient) -> None:
    response = admin_client.post(
        "/api/requests/manual",
        json={"title": ["x" * 1000]},
        headers={"HX-Request": "true", "Accept-Encoding": "gzip"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["HX-Retarget"] == "#toast-block"


def test_logs_strip_control_characters(anon_client: TestClient) -> None:
    response = anon_client.get("/%1b[2J", headers={"HX-Request": "true"})
    assert response.status_code == 200
    entries = [e for e in snapshot_logs() if "[2J" in e["message"]]
    assert entries
    assert all("/?[2J" in e["message"] and e["level"] != "error" for e in entries)
    assert not any("\x1b" in e["message"] for e in entries)


def _init_post(client: TestClient, username: str, login_type: str = "basic"):
    return client.post(
        "/init/hx-init",
        data={
            "login_type": login_type,
            "username": username,
            "password": "InitPass123!",
            "confirm_password": "InitPass123!",
        },
        follow_redirects=False,
    )


def _empty_users(db: Session) -> None:
    db.exec(delete(ManualBookRequest))
    db.exec(delete(AudiobookRequest))
    db.exec(delete(User))
    db.commit()
    app.main.user_exists = False


def test_init_is_atomic(db: Session) -> None:
    _empty_users(db)
    barrier = threading.Barrier(8)

    def post(i: int) -> int:
        client = TestClient(app.main.app, raise_server_exceptions=False)
        barrier.wait()
        return _init_post(client, f"root{i}").status_code

    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(post, range(8)))
    assert codes.count(201) == 1, codes
    db.expire_all()
    assert len(db.exec(select(User)).all()) == 1


def test_init_enforces_login_type(
    anon_client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _empty_users(db)
    response = _init_post(anon_client, "keyroot", "api_key")
    assert "HX-Redirect" not in response.headers
    assert db.exec(select(User)).first() is None

    monkeypatch.setenv("ABR_APP__FORCE_LOGIN_TYPE", "forms")
    response = _init_post(anon_client, " newroot ", "none")
    assert response.status_code == 201, response.text
    db.expire_all()
    assert db.get(User, "newroot") is not None
    assert auth_config.get_login_type(db) == LoginTypeEnum.forms


def test_security_settings_reject_api_key_login(
    admin_client: TestClient, db: Session
) -> None:
    response = admin_client.patch(
        "/api/settings/security", json={"login_type": "api_key"}
    )
    assert response.status_code == 400
    assert auth_config.get_login_type(db) == LoginTypeEnum.basic


def _admin2(db: Session, root: bool = False) -> TestClient:
    db.add(create_user("admin2", "admin2pass", GroupEnum.admin, root=root))
    db.commit()
    return TestClient(
        app.main.app,
        headers=_basic("admin2", "admin2pass"),
        raise_server_exceptions=False,
    )


def test_only_root_manages_root_users(admin_client: TestClient, db: Session) -> None:
    admin2 = _admin2(db)
    response = admin2.post(
        "/api/users/", json={"username": "sneaky", "password": "pw", "root": True}
    )
    assert response.status_code == 201, response.text
    assert json_object(response)["root"] is False
    response = admin2.put("/api/users/root", json={"password": "hijacked"})
    assert response.status_code == 403
    response = admin2.put("/api/users/root", json={"extra_data": "x"})
    assert response.status_code == 403
    assert admin2.delete("/api/users/root").status_code == 400
    response = admin_client.put("/api/users/root", json={"extra_data": "x"})
    assert response.status_code == 200, response.text


def test_root_can_delete_other_root(admin_client: TestClient, db: Session) -> None:
    _ = _admin2(db, root=True)
    assert admin_client.delete("/api/users/root").status_code == 400
    assert admin_client.delete("/api/users/admin2").status_code == 204
    db.expire_all()
    assert db.get(User, "admin2") is None
    assert db.get(User, "root") is not None


def test_security_settings_are_read_from_database(db: Session) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.none)
    with Session(engine) as other:
        row = other.exec(select(Config).where(Config.key == "login_type")).one()
        row.value = LoginTypeEnum.forms.value
        other.add(row)
        other.commit()
    assert auth_config.get_login_type(db) == LoginTypeEnum.forms


def test_none_login_uses_current_admin(db: Session) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.none)
    db.add(create_user("zadmin", "zadminpass", GroupEnum.admin))
    db.commit()
    client = TestClient(app.main.app, raise_server_exceptions=False)
    first = json_object(client.get("/api/users/me"))["username"]
    user = db.get(User, first)
    assert user
    db.delete(user)
    db.commit()
    second = json_object(client.get("/api/users/me"))["username"]
    assert second != first
    assert second in ("root", "zadmin")


def _user_login(username: str, password: str) -> TestClient:
    client = TestClient(app.main.app, raise_server_exceptions=False)
    response = client.post(
        "/auth/login/hx-login", data={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    assert "HX-Redirect" in response.headers
    return client


def test_password_change_invalidates_other_sessions(db: Session) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.forms)
    current = _user_login("trusted", "trustedpass")
    copied = current.cookies["session"]
    assert _is_logged_in(copied)
    response = current.put(
        "/api/settings/account/password",
        json={
            "old_password": "trustedpass",
            "new_password": "trustedpass2",
            "confirm_password": "trustedpass2",
        },
    )
    assert response.status_code == 204, response.text
    assert not _is_logged_in(copied)
    assert current.get("/api/users/me").status_code == 200


def test_admin_reset_and_recreate_invalidate_sessions(db: Session) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.forms)
    admin = _user_login("root", "rootpass")
    copied = _user_login("trusted", "trustedpass").cookies["session"]
    response = admin.put("/api/users/trusted", json={"password": "resetpass"})
    assert response.status_code == 200, response.text
    assert not _is_logged_in(copied)

    copied = _user_login("trusted", "resetpass").cookies["session"]
    assert _is_logged_in(copied)
    assert admin.delete("/api/users/trusted").status_code == 204
    response = admin.post(
        "/api/users/", json={"username": "trusted", "password": "resetpass"}
    )
    assert response.status_code == 201, response.text
    assert not _is_logged_in(copied)


def test_backup_login_replaces_stale_oidc_session(db: Session) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.oidc)
    stale = {"sub": "root", "exp": int(time.time()) - 10, "pwd": "x"}
    data = base64.b64encode(json.dumps(stale).encode())
    secret = auth_config.get_auth_secret(db)
    client = _cookie_client(TimestampSigner(secret).sign(data).decode())
    response = client.post(
        "/auth/login/hx-login", data={"username": "root", "password": "rootpass"}
    )
    assert "HX-Redirect" in response.headers, response.text
    assert client.get("/api/users/me").status_code == 200


def test_logout_clears_session(db: Session) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.forms)
    client = _user_login("trusted", "trustedpass")
    response = client.post("/auth/logout")
    assert response.status_code == 204
    assert "session=null" in response.headers["set-cookie"]


class _SpyHasher(PasswordHasher):
    def __init__(self) -> None:
        super().__init__()
        self.hashes: list[str] = []

    @override
    def verify(self, hash: str | bytes, password: str | bytes) -> Literal[True]:
        self.hashes.append(str(hash))
        return super().verify(hash, password)


def test_unknown_user_login_verifies_a_hash(
    anon_client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.forms)
    spy = _SpyHasher()
    monkeypatch.setattr(authentication, "ph", spy)
    response = anon_client.post(
        "/auth/login/hx-login", data={"username": "nobody", "password": "guess"}
    )
    assert "Invalid login" in response.text
    assert len(spy.hashes) == 1


def _failed_login(ip: str, username: str = "root"):
    client = TestClient(app.main.app, client=(ip, 1234), raise_server_exceptions=False)
    return client.post(
        "/auth/login/hx-login", data={"username": username, "password": "wrong"}
    )


def test_failed_logins_are_throttled(db: Session) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.forms)
    for _ in range(10):
        assert "Invalid login" in _failed_login("10.0.0.1").text
    assert "Too many failed logins" in _failed_login("10.0.0.1").text
    assert "Too many failed logins" in _failed_login("10.0.0.1", "ROOT").text
    assert "Invalid login" in _failed_login("10.0.0.1", "trusted").text
    assert "Invalid login" in _failed_login("10.0.0.2").text

    client = TestClient(
        app.main.app, client=("10.0.0.1", 1), raise_server_exceptions=False
    )
    response = client.post(
        "/auth/login/hx-login", data={"username": "root", "password": "rootpass"}
    )
    assert "Too many failed logins" in response.text
    assert "session" not in client.cookies


def test_successful_login_clears_throttle(db: Session) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.forms)
    for _ in range(9):
        _ = _failed_login("10.0.0.3")
    client = TestClient(
        app.main.app, client=("10.0.0.3", 1), raise_server_exceptions=False
    )
    response = client.post(
        "/auth/login/hx-login", data={"username": "root", "password": "rootpass"}
    )
    assert "HX-Redirect" in response.headers
    for _ in range(10):
        assert "Invalid login" in _failed_login("10.0.0.3").text


def test_oidc_backup_login_hides_non_root(anon_client: TestClient, db: Session) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.oidc)
    response = anon_client.post(
        "/auth/login/hx-login",
        data={"username": "trusted", "password": "trustedpass"},
    )
    assert "Invalid login" in response.text
    assert "HX-Redirect" not in response.headers


def test_concurrent_failed_logins_are_throttled(db: Session) -> None:
    auth_config.set_login_type(db, LoginTypeEnum.forms)

    def attempt(_: int) -> str:
        return _failed_login("10.0.0.4").text

    with ThreadPoolExecutor(40) as pool:
        texts = list(pool.map(attempt, range(60)))
    assert sum("Invalid login" in t for t in texts) <= 10
    assert sum("Too many failed logins" in t for t in texts) >= 50


def test_default_min_password_length(admin_client: TestClient, db: Session) -> None:
    auth_config.delete(db, "min_password_length")
    response = admin_client.post(
        "/api/users/", json={"username": "shortpw", "password": "1234567"}
    )
    assert response.status_code == 400
    response = admin_client.post(
        "/api/users/", json={"username": "longpw", "password": "12345678"}
    )
    assert response.status_code == 201


def test_usernames_are_restricted(
    admin_client: TestClient, db: Session, oidc_service: MockServer
) -> None:
    for name in [
        "a/b",
        " lead",
        "trail ",
        "a\\b",
        "a#b",
        "a?b",
        "a%b",
        "a\nb",
        "",
        ".",
        "..",
    ]:
        response = admin_client.post(
            "/api/users/", json={"username": name, "password": "password"}
        )
        assert response.status_code in (400, 422), (name, response.text)
    for name in ["john smith", "user@example.com"]:
        response = admin_client.post(
            "/api/users/", json={"username": name, "password": "password"}
        )
        assert response.status_code == 201, response.text

    response = _add_user(admin_client, "a/b", {})
    assert "toast(" in response.text and '"error"' in response.text
    assert _add_user(admin_client, "jane doe", {}).status_code == 200
    db.expire_all()
    assert db.get(User, "jane doe") is not None

    auth_config.set_login_type(db, LoginTypeEnum.oidc)
    oidc_service.state["oidc_userinfo"] = {"sub": "s", "preferred_username": "a/b"}
    response = _oidc_login(TestClient(app.main.app))
    assert response.status_code == 302
    assert response.headers["location"].startswith("/auth/oidc/invalid")

    _empty_users(db)
    response = _init_post(TestClient(app.main.app), "a/b")
    assert '"error"' in response.text
    db.expire_all()
    assert db.exec(select(User)).first() is None


def test_usernames_are_urlencoded_in_user_list(
    admin_client: TestClient, db: Session
) -> None:
    db.add(create_user("a#b", "password"))
    db.commit()
    response = admin_client.get("/settings/users")
    assert response.status_code == 200
    assert "/settings/users/hx-delete/a%23b" in response.text
    assert "/settings/users/hx-update/a%23b" in response.text
    assert "hx-update/a#b" not in response.text


def test_init_env_username_is_validated(
    anon_client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _empty_users(db)
    monkeypatch.setenv("ABR_APP__INIT_ROOT_USERNAME", "a/b")
    monkeypatch.setenv("ABR_APP__INIT_ROOT_PASSWORD", "InitPass123!")
    response = anon_client.get("/init", follow_redirects=False)
    assert response.status_code == 200
    db.expire_all()
    assert db.exec(select(User)).first() is None


def test_usernames_with_slash_are_encoded_in_user_list(
    admin_client: TestClient, db: Session
) -> None:
    db.add(create_user("a/b", "password"))
    db.commit()
    response = admin_client.get("/settings/users")
    assert response.status_code == 200
    assert "/settings/users/hx-delete/a%2Fb" in response.text
    assert "/settings/users/hx-update/a%2Fb" in response.text
    assert "hx-update/a/b" not in response.text


def _untrusted_client() -> TestClient:
    return TestClient(
        app.main.app,
        headers=_basic("untrusted", "untrustedpass"),
        raise_server_exceptions=False,
    )


def test_seed_asins_are_capped(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    lookups: list[str] = []

    async def fake_sims(_session: Session, _client: object, asin: str) -> list[object]:
        lookups.append(asin)
        return []

    monkeypatch.setattr(user_recommendations, "list_similar_audible_books", fake_sims)
    seeds = ",".join(f"B{i:09d}" for i in range(50))
    response = admin_client.get(
        "/api/recommendations/user", params={"seed_asins": seeds}
    )
    assert response.status_code == 200, response.text
    assert 0 < len(lookups) <= 20


def test_untrusted_cannot_refresh_sources(prowlarr: MockServer) -> None:
    response = _untrusted_client().post(f"/api/requests/{ASIN}/refresh")
    assert response.status_code in (401, 403)
    assert prowlarr.requests_to("/prowlarr/api/v1/search") == []


def test_manual_request_fields_are_capped(trusted_client: TestClient) -> None:
    response = trusted_client.post(
        "/api/requests/manual", json={"title": "x" * 501, "author": "a"}
    )
    assert response.status_code == 422
    response = trusted_client.post(
        "/search/manual/hx-add", data={"title": "x" * 501, "author": "a"}
    )
    assert response.status_code == 422


def test_numeric_query_parameters_are_bounded(admin_client: TestClient) -> None:
    for path in ("/api/recommendations/recent", "/hx-recent"):
        response = admin_client.get(path, params={"days_back": 999999999999})
        assert response.status_code == 422, path
    assert admin_client.get("/api/search", params={"num_results": 0}).status_code == 422
    assert admin_client.get("/api/search", params={"page": -1}).status_code == 422
    response = admin_client.get("/api/recommendations/popular", params={"limit": 101})
    assert response.status_code == 422
    for path in ("/api/recommendations/popular", "/hx-popular"):
        response = admin_client.get(path, params={"min_requests": 99999999999999999999})
        assert response.status_code == 422, path
    response = admin_client.get("/api/recommendations/user", params={"offset": -1})
    assert response.status_code == 422


def test_simple_cache_is_bounded() -> None:
    cache = SimpleCache[int, int]()
    for i in range(1001):
        cache.set(i, i)
    assert len(cache.get_all(60)) == 1000
    assert cache.get(60, 0) is None
    assert cache.get(60, 1000) == 1000


def _add_notification(db: Session, mock: MockServer, name: str, body: str) -> None:
    db.add(
        Notification(
            name=name,
            url=f"{mock.base_url}/notify/{name}",
            event=EventEnum.on_new_request,
            body_type=NotificationBodyTypeEnum.json,
            body=body,
            enabled=True,
        )
    )
    db.commit()


def _webhook_json(mock: MockServer, name: str) -> dict[str, object]:
    payloads = [
        p for p in mock.state["notification_payloads"] if p["path"] == f"/notify/{name}"
    ]
    assert len(payloads) == 1
    return as_dict(cast(object, json.loads(payloads[0]["body"])))


_MESSAGE_TEMPLATE = '{"message": "{eventUser} requested {bookTitle}"}'


@pytest.mark.parametrize("title", ['x", "priority": 10, "y": "', "{eventType}"])
def test_notification_placeholders_are_not_injectable(
    trusted_client: TestClient, db: Session, mock_server: MockServer, title: str
) -> None:
    _add_notification(db, mock_server, "hook", _MESSAGE_TEMPLATE)
    response = trusted_client.post(
        "/api/requests/manual", json={"title": title, "author": "a"}
    )
    assert response.status_code == 201, response.text
    assert _webhook_json(mock_server, "hook") == {
        "message": f"trusted requested {title}"
    }


def test_failing_notification_does_not_stop_the_rest(
    db: Session, mock_server: MockServer
) -> None:
    _add_notification(db, mock_server, "broken", "not json")
    _add_notification(db, mock_server, "hook", _MESSAGE_TEMPLATE)
    response = _untrusted_client().post(f"/api/requests/{ASIN}")
    assert response.status_code == 200, response.text
    assert (
        _webhook_json(mock_server, "hook")["message"] == "trusted requested Test Book"
    )


def test_api_hides_other_users_requests(
    admin_client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    db.add(create_user("alice", "alicepass", GroupEnum.trusted))
    db.add(create_user("mallory", "mallorypass", GroupEnum.untrusted))
    db.commit()
    db.add(AudiobookRequest(asin=ASIN, user_username="alice"))
    db.commit()

    async def fake_search(**_: object) -> list[Audiobook]:
        with Session(engine) as other:
            book = other.get(Audiobook, ASIN)
            assert book
            return [Audiobook.model_validate(book)]

    monkeypatch.setattr("app.routers.api.search.search_audible_books", fake_search)
    mallory = TestClient(
        app.main.app,
        headers=_basic("mallory", "mallorypass"),
        raise_server_exceptions=False,
    )
    recent = mallory.get("/api/recommendations/recent")
    search = mallory.get("/api/search", params={"q": "Test"})
    for response in (recent, search):
        assert response.status_code == 200, response.text
        assert ASIN in response.text
        assert "alice" not in response.text

    created = mallory.post(f"/api/requests/{ASIN}")
    assert created.status_code == 200, created.text
    assert "alice" not in created.text
    assert "mallory" in created.text
    listed = mallory.get("/api/requests")
    assert "alice" not in listed.text
    assert "mallory" in listed.text

    for path in ("/api/requests", "/api/recommendations/recent"):
        response = admin_client.get(path)
        assert "alice" in response.text
        assert "mallory" in response.text


def _prowlarr_searches(mock: MockServer) -> list[MockRequest]:
    return list(mock.requests_to("/prowlarr/api/v1/search"))


def test_auto_download_needs_setting_and_request(
    admin_client: TestClient,
    trusted_client: TestClient,
    db: Session,
    prowlarr: MockServer,
) -> None:
    unrequested = Audiobook(
        asin="B00NOREQ",
        title="Unrequested Book",
        subtitle=None,
        cover_image=None,
        authors=["Mock Author"],
        narrators=[],
        release_date=datetime(2020, 1, 1, tzinfo=UTC),
        runtime_length_min=60,
    )
    db.add(unrequested)
    db.commit()

    for path in (
        f"/api/requests/{ASIN}/auto-download",
        f"/wishlist/hx-auto-download/{ASIN}",
    ):
        assert trusted_client.post(path).status_code == 403, path
    assert _prowlarr_searches(prowlarr) == []

    quality_config.set_auto_download(db, True)
    response = trusted_client.post("/api/requests/B00NOREQ/auto-download")
    assert response.status_code == 404
    assert _prowlarr_searches(prowlarr) == []
    response = trusted_client.post(f"/api/requests/{ASIN}/auto-download")
    assert response.status_code == 204, response.text
    assert _prowlarr_searches(prowlarr)

    prowlarr.reset()
    quality_config.set_auto_download(db, False)
    response = admin_client.post("/api/requests/B00NOREQ/auto-download")
    assert response.status_code == 204, response.text
    assert _prowlarr_searches(prowlarr)


def test_manual_request_page_checks_owner(
    admin_client: TestClient, trusted_client: TestClient, db: Session
) -> None:
    request = ManualBookRequest(
        user_username="trusted", title="Secret Manual Title", authors=["a"]
    )
    db.add(request)
    db.commit()
    path = f"/search/manual?id={request.id}"
    response = _untrusted_client().get(path)
    assert response.status_code == 200
    assert "Secret Manual Title" not in response.text
    assert "Secret Manual Title" in trusted_client.get(path).text
    assert "Secret Manual Title" in admin_client.get(path).text


class _FakeAudibleResponse:
    def __init__(self, payload: object) -> None:
        self.payload: object = payload

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    def raise_for_status(self) -> None:
        return None

    async def json(self) -> object:
        return self.payload


def _audible_product(asin: str, title: str) -> dict[str, object]:
    return {"asin": asin, "title": title, "release_date": "2020-01-01"}


def _fake_audible(
    monkeypatch: pytest.MonkeyPatch, payload: object | None = None
) -> list[str]:
    urls: list[str] = []

    def fake_get(_self: aiohttp.ClientSession, url: str, **_: object):
        urls.append(url)
        if payload is None:
            raise aiohttp.ClientError("offline")
        return _FakeAudibleResponse(payload)

    monkeypatch.setattr(aiohttp.ClientSession, "get", fake_get)
    return urls


def test_invalid_seed_asins_are_dropped(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    urls = _fake_audible(monkeypatch)
    response = admin_client.get(
        "/api/recommendations/user",
        params={"seed_asins": "../../../1.0/customer/information?x="},
    )
    assert response.status_code == 200, response.text
    assert not [url for url in urls if "customer" in url]


def test_asin_route_parameters_are_validated(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    urls = _fake_audible(monkeypatch)
    for path in (
        "/api/requests/B0%2F..%2Fx",
        "/api/requests/B0..x",
        "/request/hx-add/B0..x",
    ):
        assert admin_client.post(path).status_code in (404, 422), path
    assert admin_client.get("/wishlist/sources/B0..x").status_code in (404, 422)
    assert urls == []
    assert admin_client.delete(f"/api/requests/{MANUAL_ID}").status_code == 204


def test_upstream_products_with_invalid_asin_are_skipped(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    products = [
        _audible_product("=1,alert(1),x", "Evil Book"),
        _audible_product("B0VALID001", "Good Book"),
    ]
    _ = _fake_audible(monkeypatch, {"products": products})
    response = admin_client.get("/search", params={"q": "anything"})
    assert response.status_code == 200, response.text
    assert "Good Book" in response.text
    assert "Evil Book" not in response.text
    assert "alert(1)" not in response.text


@pytest.mark.parametrize(
    ("info_url", "linked"),
    [("javascript:alert(1)", False), ("https://indexer.example/t/1", True)],
)
def test_indexer_info_url_must_be_http(
    admin_client: TestClient, prowlarr: MockServer, info_url: str, linked: bool
) -> None:
    prowlarr.state["search_results"][0]["infoUrl"] = info_url
    response = admin_client.get(f"/wishlist/sources/{ASIN}", params={"only_body": True})
    assert response.status_code == 200, response.text
    assert "Test Book m4b" in response.text
    assert "javascript:" not in response.text
    link = f'<a href="{info_url}"'
    assert (link in response.text) is linked
    if linked:
        assert 'rel="noopener noreferrer"' in response.text
        assert 'target="_blank"' in response.text


def test_log_level_is_honoured() -> None:
    code = (
        "from app.util.log import logger, snapshot_logs\n"
        "logger.debug('DEBUG-LINE'); logger.error('ERROR-LINE')\n"
        "messages = ' '.join(e['message'] for e in snapshot_logs())\n"
        "assert 'DEBUG-LINE' not in messages and 'ERROR-LINE' in messages\n"
    )
    env = os.environ | {"ABR_APP__LOG_LEVEL": "ERROR"}
    result = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def _buffered_logs() -> str:
    return "\n".join(e["message"] for e in snapshot_logs())


def test_notification_secrets_are_not_logged(
    admin_client: TestClient, mock_server: MockServer
) -> None:
    response = admin_client.post(
        "/api/settings/notifications/test",
        json={
            "name": "n",
            "url": f"{mock_server.base_url}/notify/TOKEN",
            "event_type": "onNewRequest",
            "body": "{}",
            "body_type": "json",
            "headers": json.dumps({"Authorization": "Bearer SECRET"}),
        },
    )
    assert response.status_code == 200, response.text
    assert mock_server.state["notification_payloads"]
    logs = _buffered_logs()
    assert "Sending notification" in logs
    assert "TOKEN" not in logs and "SECRET" not in logs


def test_prowlarr_parse_failure_does_not_log_api_key(
    admin_client: TestClient, prowlarr: MockServer
) -> None:
    result = prowlarr.state["search_results"][0]
    result["downloadUrl"] = f"{result['downloadUrl']}?apikey=SECRET3"
    result["size"] = "not a number"
    _ = admin_client.post(f"/api/requests/{ASIN}/auto-download")
    logs = _buffered_logs()
    assert "Failed to query Prowlarr" in logs
    assert "SECRET3" not in logs


def test_download_url_secret_is_not_logged(
    admin_client: TestClient, prowlarr: MockServer
) -> None:
    result = prowlarr.state["search_results"][0]
    result["downloadUrl"] = f"{result['downloadUrl']}?apikey=SECRET2"
    response = admin_client.post(f"/api/requests/{ASIN}/auto-download")
    assert response.status_code == 204, response.text
    logs = _buffered_logs()
    assert "Fetching torrent info hash" in logs
    assert "SECRET2" not in logs


@pytest.mark.parametrize("url", ["http://x/#", "file:///etc/passwd", "http://x/?a=1"])
def test_upstream_base_url_is_validated(
    admin_client: TestClient, db: Session, url: str
) -> None:
    response = admin_client.put(
        "/api/settings/prowlarr/base-url", json={"base_url": url}
    )
    assert response.status_code == 400, response.text
    response = admin_client.put(
        "/settings/prowlarr/hx-base-url",
        data={"base_url": url},
        headers={"HX-Request": "true"},
    )
    assert "toast(" in response.text
    assert prowlarr_config.get_base_url(db) is None
    response = admin_client.put(
        "/api/settings/prowlarr/base-url", json={"base_url": "http://prowlarr:9696"}
    )
    assert response.status_code == 204
    assert prowlarr_config.get_base_url(db) == "http://prowlarr:9696"


def test_upstream_error_body_is_not_returned(
    trusted_client: TestClient, db: Session, prowlarr: MockServer
) -> None:
    quality_config.set_auto_download(db, True)
    prowlarr.state["grab_status"] = 500
    prowlarr.state["grab_body"] = {"message": "INTERNAL-ONLY"}
    response = trusted_client.post(f"/api/requests/{ASIN}/auto-download")
    assert response.status_code == 500
    assert "INTERNAL-ONLY" not in response.text
    assert "status 500" in response.text
    assert "INTERNAL-ONLY" in "\n".join(e["message"] for e in snapshot_logs())


def _read_indexer_file(client: TestClient, path: str) -> str:
    response = client.post("/settings/indexers/hx-read-file", data={"file_path": path})
    assert response.status_code == 200, response.text
    return response.text


def test_indexer_file_must_be_regular_and_small(
    admin_client: TestClient, db: Session, tmp_path: Path
) -> None:
    missing = _read_indexer_file(admin_client, str(tmp_path / "missing.json"))
    assert "Failed to read file: [Errno 2] No such file or directory" in missing
    directory = _read_indexer_file(admin_client, str(tmp_path))
    assert "Failed to read file: not a regular file" in directory
    big = tmp_path / "big.json"
    _ = big.write_text(" " * (1024 * 1024 + 1))
    assert "Failed to read file: larger than 1 MiB" in _read_indexer_file(
        admin_client, str(big)
    )

    # outside the config directory
    path = tmp_path / "indexers.json"
    _ = path.write_text(json.dumps({"MyAnonamouse": {"mam_session_id": "from-file"}}))
    assert "Configuration file updated" in _read_indexer_file(admin_client, str(path))
    assert db.exec(select(Config).where(Config.value == "from-file")).first()


def _import_db(config_dir: Path) -> None:
    env = os.environ | {
        "ABR_APP__CONFIG_DIR": str(config_dir),
        "ABR_DB__SQLITE_PATH": "db.sqlite",
    }
    result = subprocess.run(
        [sys.executable, "-c", "import app.util.db"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_sqlite_database_is_private(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    _import_db(config_dir)
    assert (config_dir / "db.sqlite").stat().st_mode & 0o777 == 0o600
    assert config_dir.stat().st_mode & 0o777 == 0o700

    existing = tmp_path / "existing"
    existing.mkdir()
    (existing / "db.sqlite").touch(mode=0o644)
    (existing / "db.sqlite").chmod(0o644)
    _import_db(existing)
    assert (existing / "db.sqlite").stat().st_mode & 0o777 == 0o644


def test_default_postgres_password_warns() -> None:
    def warnings_for(password: str) -> list[str]:
        with capture_logs() as logs:
            db_module.warn_default_postgres_password(
                DBSettings(use_postgres=True, postgres_password=password)
            )
        return [
            str(cast(object, e["event"])) for e in logs if e["log_level"] == "warning"
        ]

    assert warnings_for("password")
    assert not warnings_for("s3cret")


def test_postgres_url_keeps_password_intact() -> None:
    encoded = db_module.postgres_url(
        DBSettings(postgres_user="u%2Fx", postgres_password="p%40ss")
    )
    assert encoded.username == "u/x" and encoded.password == "p@ss"
    url = db_module.postgres_url(
        DBSettings(postgres_host="db.internal", postgres_password="p@evil.example:5432/x?")
    )
    assert url.host == "db.internal"
    assert url.port == 5432
    assert url.password == "p@evil.example:5432/x?"
    parsed = make_url(url.render_as_string(hide_password=False))
    assert parsed.host == "db.internal"
    assert parsed.password == "p@evil.example:5432/x?"
    assert parsed.query == {"sslmode": "prefer"}


def test_settings_pages_do_not_render_stored_secrets(
    admin_client: TestClient, db: Session, oidc_service: MockServer
) -> None:
    oidc_config.set(db, "oidc_client_secret", "STORED-OIDC-SECRET")
    page = admin_client.get("/settings/security")
    assert page.status_code == 200
    assert "STORED-OIDC-SECRET" not in page.text
    response = admin_client.post(
        "/settings/security/hx-update",
        data={
            "login_type": "oidc",
            "oidc_endpoint": f"{oidc_service.base_url}/oidc/config",
            "oidc_client_id": "mock-client",
            "oidc_client_secret": "",
            "oidc_scope": "openid profile",
            "oidc_username_claim": "preferred_username",
        },
    )
    assert response.status_code == 200, response.text
    assert "STORED-OIDC-SECRET" not in response.text
    assert oidc_config.get(db, "oidc_client_secret") == "STORED-OIDC-SECRET"

    auth_config.set_login_type(db, LoginTypeEnum.basic)
    response = admin_client.post(
        "/settings/indexers/hx-save",
        data={"indexer_select": "MyAnonamouse", "mam_session_id": "STORED-MAM-ID"},
    )
    assert response.status_code == 200, response.text
    assert "STORED-MAM-ID" not in admin_client.get("/settings/indexers").text
    response = admin_client.post(
        "/settings/indexers/hx-save",
        data={"indexer_select": "MyAnonamouse", "mam_session_id": ""},
    )
    assert response.status_code == 200, response.text
    assert db.exec(select(Config).where(Config.value == "STORED-MAM-ID")).first()


def test_prowlarr_categories_are_json(
    admin_client: TestClient, prowlarr: MockServer
) -> None:
    _ = prowlarr
    response = admin_client.get("/settings/prowlarr")
    assert response.status_code == 200, response.text
    match = re.search(r'x-data="\{ selected: [^"]*?categories: ([^"]*) \}"', response.text)
    assert match
    categories = as_dict(cast(object, json.loads(html.unescape(match.group(1)))))
    assert categories["3030"] == "Audio/Audiobook"
