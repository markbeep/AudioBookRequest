import time

from fastapi.testclient import TestClient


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
