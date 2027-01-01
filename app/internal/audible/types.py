from abc import ABCMeta, abstractmethod
from datetime import UTC, datetime
from typing import Literal, override

from pydantic import BaseModel

from app.internal.env_settings import Settings
from app.internal.models import Audiobook

REFETCH_TTL = 60 * 60 * 24 * 7  # 1 week

audible_region_type = Literal[
    "us",
    "ca",
    "uk",
    "au",
    "fr",
    "de",
    "jp",
    "it",
    "in",
    "es",
    "br",
]
audible_regions: dict[audible_region_type, str] = {
    "us": ".com",
    "ca": ".ca",
    "uk": ".co.uk",
    "au": ".com.au",
    "fr": ".fr",
    "de": ".de",
    "jp": ".co.jp",
    "it": ".it",
    "in": ".in",
    "es": ".es",
    "br": ".com.br",
}


def get_region_from_settings() -> audible_region_type:
    region = Settings().app.default_region
    if region not in audible_regions:
        return "us"
    return region


class AudibleProduct(BaseModel):
    class _Author(BaseModel):
        name: str

    asin: str
    authors: list[_Author] = []
    narrators: list[_Author] = []
    product_images: dict[str, str] = {}
    runtime_length_min: int = 0
    release_date: str
    title: str
    subtitle: str | None = None
    language: str | None = None

    def to_audiobook(self) -> Audiobook:
        cover_image = self.product_images.get("500")
        if not cover_image:
            covers = list(self.product_images.values())
            if covers:  # default to first cover other than the one keyed by "500"
                cover_image = covers[0]

        release_date = datetime.fromisoformat(self.release_date)
        if release_date.tzinfo is None:
            release_date = release_date.replace(tzinfo=UTC)

        return Audiobook(
            asin=self.asin,
            title=self.title,
            subtitle=self.subtitle,
            authors=[author.name for author in self.authors],
            narrators=[narrator.name for narrator in self.narrators],
            cover_image=cover_image,
            release_date=release_date,
            runtime_length_min=self.runtime_length_min,
        )


def _matches_language(product: AudibleProduct, language: str | None) -> bool:
    if language is None:
        return True
    return (product.language or "").lower() == language


class _Response(BaseModel, metaclass=ABCMeta):
    @abstractmethod
    def audiobooks(self, language: str | None = None) -> list[Audiobook]:
        pass


class AudibleSearchResponse(_Response):
    products: list[AudibleProduct]

    @override
    def audiobooks(self, language: str | None = None) -> list[Audiobook]:
        return [
            product.to_audiobook()
            for product in self.products
            if _matches_language(product, language)
        ]


class AudibleSimilarResponse(_Response):
    similar_products: list[AudibleProduct]

    @override
    def audiobooks(self, language: str | None = None) -> list[Audiobook]:
        return [
            sim.to_audiobook()
            for sim in self.similar_products
            if _matches_language(sim, language)
        ]


class AudibleSingleResponse(_Response):
    product: AudibleProduct

    @override
    def audiobooks(self, language: str | None = None) -> list[Audiobook]:
        return [self.product.to_audiobook()]
