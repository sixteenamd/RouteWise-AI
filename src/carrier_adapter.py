"""Provider-neutral boundary for domestic parcel quotes."""

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from src.carrier_quotes import Quote


@dataclass(frozen=True)
class QuoteRequest:
    origin_zip: str
    destination_zip: str
    weight_lb: float
    dimensions_in: tuple[float, float, float]
    shipping_date: date
    shipping_mode: str
    tender: str
    destination_type: str
    pricing_tier: str
    standard_parcel: bool = False


@dataclass(frozen=True)
class QuoteResponse:
    offers: tuple[Quote, ...] = ()
    unavailable_reason: str | None = None
    warnings: tuple[str, ...] = ()
    reference_notes: tuple[str, ...] = ()


class CarrierAdapter(Protocol):
    def quotes(self, request: QuoteRequest) -> QuoteResponse:
        """Return normalized offers and a sanitized reason when coverage is partial."""


@dataclass(frozen=True)
class CarrierConfig:
    """Owner controls for simulations. Separate from production connection settings."""

    usps: bool = False
    ups: bool = False
    fedex: bool = False
