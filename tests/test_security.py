import time
from pathlib import Path

import pytest
import requests
from fastapi.testclient import TestClient

from app.util import fetch_js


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
