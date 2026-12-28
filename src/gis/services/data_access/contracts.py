"""Immutable data transfer contracts for Unified Data Access."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Mapping
from uuid import UUID


def require_aware(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware.")


@dataclass(frozen=True)
class CandleData:
    candle_id: UUID
    instrument_symbol: str
    timeframe: str
    open_time: datetime
    close_time: datetime
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    volume: Decimal | None
    price_type: str
    volume_type: str
    data_origin: str
    source_timeframe: str | None
    quality_status: str
    revision_number: int
    created_at: datetime
    source_id: UUID
    provider_name: str
    dataset_name: str

    def __post_init__(self) -> None:
        require_aware(self.open_time, "open_time")
        require_aware(self.close_time, "close_time")
        require_aware(self.created_at, "created_at")


@dataclass(frozen=True)
class PriceObservationData:
    observation_id: UUID
    instrument_symbol: str
    instrument_name: str
    observed_price: Decimal
    currency_code: str
    price_basis: str
    provider_updated_at: datetime
    received_at: datetime
    quality_status: str
    source_id: UUID
    provider_name: str
    dataset_name: str

    def __post_init__(self) -> None:
        require_aware(self.provider_updated_at, "provider_updated_at")
        require_aware(self.received_at, "received_at")


@dataclass(frozen=True)
class EvidenceData:
    evidence_id: UUID
    source_id: UUID
    evidence_type: str
    title: str
    description: str | None
    original_uri: str | None
    published_at: datetime | None
    observed_at: datetime | None
    ingested_at: datetime
    language_code: str | None
    metadata: Mapping[str, Any]

    def __post_init__(self) -> None:
        require_aware(self.ingested_at, "ingested_at")

        if self.published_at is not None:
            require_aware(self.published_at, "published_at")

        if self.observed_at is not None:
            require_aware(self.observed_at, "observed_at")
