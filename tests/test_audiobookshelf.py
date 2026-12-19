from fastapi.testclient import TestClient

from app.internal.audiobookshelf.client import author_matches, normalize


def test_audiobookshelf_unconfigured(admin_client: TestClient) -> None:
    assert admin_client.get("/api/settings/audiobookshelf").status_code == 200
    tested = admin_client.get("/api/settings/audiobookshelf/test-connection")
    assert tested.status_code == 400, tested.text


def test_normalize_strips_edition_markers() -> None:
    # Library imports (e.g. via Libation) commonly carry "(Unabridged)" suffixes;
    # catalog requests do not, so the normalized title must not treat the
    # marker as part of the title.
    assert normalize("We Are Legion (We Are Bob) (Unabridged)") == normalize(
        "We Are Legion (We Are Bob)"
    )
    assert normalize("Man's Search for Meaning (Unabridged)") == normalize(
        "Man's Search for Meaning"
    )


def test_author_matches_tolerates_typos() -> None:
    # The title must already match exactly, so a near-identical author is the same book.
    assert author_matches("Andy Clarke", {normalize("Andy Clark")})
    assert author_matches("J.R.R. Tolkien", {normalize("J. R. R. Tolkien")})
    assert not author_matches("Guy Haley", {normalize("Andy Clark")})
    assert not author_matches("Li Wu", {normalize("Li Xu")})
