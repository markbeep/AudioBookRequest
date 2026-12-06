from fastapi.testclient import TestClient

from app.internal.audiobookshelf.client import _normalize


def test_audiobookshelf_unconfigured(admin_client: TestClient) -> None:
    assert admin_client.get("/api/settings/audiobookshelf").status_code == 200
    tested = admin_client.get("/api/settings/audiobookshelf/test-connection")
    assert tested.status_code == 400, tested.text


def test_normalize_strips_edition_markers() -> None:
    # Library imports (e.g. via Libation) commonly carry "(Unabridged)" suffixes;
    # catalog requests do not, so the normalized title must not treat the
    # marker as part of the title.
    assert _normalize("We Are Legion (We Are Bob) (Unabridged)") == _normalize(
        "We Are Legion (We Are Bob)"
    )
    assert _normalize("Man's Search for Meaning (Unabridged)") == _normalize(
        "Man's Search for Meaning"
    )
