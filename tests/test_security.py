import time
from pathlib import Path

import jwt
import pytest
import requests
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.internal.auth.config import auth_config
from app.internal.auth.login_types import LoginTypeEnum
from app.util import fetch_js
from tests.mock_services import MockServer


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
    state = jwt.encode(
        {"redirect_uri": "javascript:alert(1)"},
        auth_config.get_auth_secret(db),
        algorithm="HS256",
    )
    response = anon_client.get("/auth/oidc", params={"code": "abc", "state": state})
    assert response.status_code == 200, response.text
    assert "javascript:" not in response.text
    assert 'window.location.href = "/";' in response.text
