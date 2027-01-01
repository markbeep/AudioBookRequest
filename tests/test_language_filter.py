from __future__ import annotations

from fastapi.testclient import TestClient

from app.internal.audible.types import AudibleSearchResponse, AudibleSimilarResponse
from tests.http import json_object


def _product_json(asin: str, language: str | None) -> dict[str, object]:
    product: dict[str, object] = {
        "asin": asin,
        "authors": [{"name": "Author"}],
        "narrators": [{"name": "Narrator"}],
        "product_images": {},
        "runtime_length_min": 60,
        "release_date": "2024-01-01T00:00:00Z",
        "title": f"Title {asin}",
    }
    if language is not None:
        product["language"] = language
    return product


def test_search_response_filters_by_language() -> None:
    response = AudibleSearchResponse.model_validate(
        {
            "products": [
                _product_json("GER", "german"),
                _product_json("ENG", "english"),
                _product_json("UNKNOWN", None),
            ]
        }
    )

    assert [book.asin for book in response.audiobooks()] == ["GER", "ENG", "UNKNOWN"]
    assert [book.asin for book in response.audiobooks("german")] == ["GER"]
    assert [book.asin for book in response.audiobooks("english")] == ["ENG"]
    assert response.audiobooks("french") == []


def test_similar_response_filters_by_language() -> None:
    response = AudibleSimilarResponse.model_validate(
        {
            "similar_products": [
                _product_json("GER", "german"),
                _product_json("ENG", "english"),
            ]
        }
    )

    assert [book.asin for book in response.audiobooks()] == ["GER", "ENG"]
    assert [book.asin for book in response.audiobooks("german")] == ["GER"]


def test_account_language_setting(admin_client: TestClient) -> None:
    assert admin_client.get("/api/users/me").status_code == 200
    assert json_object(admin_client.get("/api/users/me"))["language"] is None

    response = admin_client.put(
        "/api/settings/account/language", json={"language": "German"}
    )
    assert response.status_code == 204, response.text
    assert json_object(admin_client.get("/api/users/me"))["language"] == "german"

    invalid = admin_client.put(
        "/api/settings/account/language", json={"language": "klingon"}
    )
    assert invalid.status_code == 400
    assert json_object(admin_client.get("/api/users/me"))["language"] == "german"

    response = admin_client.put("/api/settings/account/language", json={"language": ""})
    assert response.status_code == 204
    assert json_object(admin_client.get("/api/users/me"))["language"] is None


def test_admin_updates_user_language(admin_client: TestClient) -> None:
    response = admin_client.put("/api/users/trusted", json={"language": "english"})
    assert response.status_code == 200, response.text
    assert json_object(response)["language"] == "english"

    user = json_object(admin_client.get("/api/users/trusted"))
    assert user["language"] == "english"

    # An empty value clears the filter again.
    response = admin_client.put("/api/users/trusted", json={"language": ""})
    assert response.status_code == 200
    assert json_object(response)["language"] is None


def test_account_page_shows_language_selector(admin_client: TestClient) -> None:
    page = admin_client.get("/settings/account")
    assert page.status_code == 200
    assert "language-form" in page.text
    assert "Any language" in page.text


def test_account_page_language_form(admin_client: TestClient) -> None:
    response = admin_client.post(
        "/settings/account/hx-language", data={"language": "german"}
    )
    assert response.status_code == 200, response.text
    assert json_object(admin_client.get("/api/users/me"))["language"] == "german"

    response = admin_client.post("/settings/account/hx-language", data={"language": ""})
    assert response.status_code == 200, response.text
    assert json_object(admin_client.get("/api/users/me"))["language"] is None
