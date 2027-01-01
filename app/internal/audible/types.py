import re
from abc import ABCMeta, abstractmethod
from datetime import UTC, datetime
from typing import Annotated, ClassVar, Literal, cast, override

from pydantic import BaseModel, BeforeValidator, Field, ValidationError
from starlette.convertors import Convertor, register_url_convertor

from app.internal.env_settings import Settings
from app.internal.models import Audiobook

REFETCH_TTL = 60 * 60 * 24 * 7  # 1 week

# ASINs end up in Audible URL paths and in HTML, so only allow plain alphanumerics
_ASIN = "[A-Za-z0-9]{1,20}"
ASIN_PATTERN = f"^{_ASIN}$"
_UUID = "[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}"


def is_valid_asin(asin: str) -> bool:
    return re.fullmatch(_ASIN, asin) is not None


class _AsinConvertor(Convertor[str]):
    regex: ClassVar[str] = _ASIN

    @override
    def convert(self, value: str) -> str:
        return value

    @override
    def to_string(self, value: str) -> str:
        return value


class _AsinOrUuidConvertor(_AsinConvertor):
    regex: ClassVar[str] = f"(?:{_ASIN}|{_UUID})"


# route paths use `{asin:asin}` / `{asin_or_uuid:asin_or_uuid}`; anything else is a 404
register_url_convertor("asin", _AsinConvertor())
register_url_convertor("asin_or_uuid", _AsinOrUuidConvertor())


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

    asin: str = Field(pattern=ASIN_PATTERN)
    authors: list[_Author] = []
    narrators: list[_Author] = []
    product_images: dict[str, str] = {}
    runtime_length_min: int = 0
    release_date: str
    title: str
    subtitle: str | None = None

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


def _skip_invalid_products(products: object) -> object:
    """Drop products that fail validation instead of failing the whole response."""
    if not isinstance(products, list):
        return products
    valid: list[AudibleProduct] = []
    for product in cast(list[object], products):
        try:
            valid.append(AudibleProduct.model_validate(product))
        except ValidationError:
            continue
    return valid


_Products = Annotated[list[AudibleProduct], BeforeValidator(_skip_invalid_products)]


class _Response(BaseModel, metaclass=ABCMeta):
    @abstractmethod
    def audiobooks(self) -> list[Audiobook]:
        pass


class AudibleSearchResponse(_Response):
    products: _Products

    @override
    def audiobooks(self) -> list[Audiobook]:
        return [product.to_audiobook() for product in self.products]


class AudibleSimilarResponse(_Response):
    similar_products: _Products

    @override
    def audiobooks(self) -> list[Audiobook]:
        return [sim.to_audiobook() for sim in self.similar_products]


class AudibleSingleResponse(_Response):
    product: AudibleProduct

    @override
    def audiobooks(self) -> list[Audiobook]:
        return [self.product.to_audiobook()]
