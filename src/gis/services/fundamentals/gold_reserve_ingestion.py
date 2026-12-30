from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

from sqlalchemy import text
from sqlalchemy.engine import Engine

from gis.db import engine as default_engine
from gis.services.evidence.gold_intelligence_ingestion import (
    GoldDataSource,
    GoldIntelligenceIngestionService,
)


@dataclass(frozen=True, slots=True)
class GoldReserveObservation:
    country_iso3: str
    country_name: str
    metric_code: str
    reported_value: Decimal
    reported_unit: str
    reference_date: date
    reporting_entity: str | None = None
    reserve_share_pct: Decimal | None = None
    valuation_value: Decimal | None = None
    valuation_currency: str | None = None
    published_at: datetime | None = None
    source_release: str = ""
    source_row_key: str | None = None
    raw_payload: Mapping[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class GoldReserveIngestionResult:
    observation_id: uuid.UUID
    evidence_id: uuid.UUID
    content_hash: str
    inserted: bool


class GoldReserveIngestionService:
    """Stores immutable country-level gold reserve observations linked to Evidence."""

    _UNIT_TO_TONNES = {
        "TONNE": Decimal("1"), "TONNES": Decimal("1"), "T": Decimal("1"),
        "KG": Decimal("0.001"), "KILOGRAM": Decimal("0.001"), "KILOGRAMS": Decimal("0.001"),
        "TROY_OUNCE": Decimal("0.0000311034768"),
        "TROY_OUNCES": Decimal("0.0000311034768"), "OZ_T": Decimal("0.0000311034768"),
    }

    def __init__(self, db_engine: Engine | None = None,
                 evidence_service: GoldIntelligenceIngestionService | None = None) -> None:
        self.engine = db_engine or default_engine
        self.evidence = evidence_service or GoldIntelligenceIngestionService(self.engine)

    @staticmethod
    def _decimal(value: Any, field: str) -> Decimal | None:
        if value is None:
            return None
        try:
            result = Decimal(str(value))
        except (InvalidOperation, ValueError):
            raise ValueError(f"{field} must be a valid decimal.") from None
        if not result.is_finite():
            raise ValueError(f"{field} must be finite.")
        return result

    @classmethod
    def normalize_amount_to_tonnes(cls, value: Any, unit: str) -> Decimal:
        amount = cls._decimal(value, "reported_value")
        assert amount is not None
        if amount < 0:
            raise ValueError("reported_value must not be negative.")
        factor = cls._UNIT_TO_TONNES.get(unit.strip().upper())
        if factor is None:
            raise ValueError(f"Unsupported gold reserve unit: {unit}")
        return amount * factor

    @classmethod
    def validate_observation(cls, item: GoldReserveObservation) -> dict[str, Any]:
        iso3 = item.country_iso3.strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", iso3):
            raise ValueError("country_iso3 must be a three-letter ISO code.")
        if not item.country_name.strip():
            raise ValueError("country_name is required.")
        metric = item.metric_code.strip().upper()
        if not re.fullmatch(r"[A-Z0-9_]{2,50}", metric):
            raise ValueError("metric_code must contain 2-50 uppercase letters, digits or underscores.")
        reported = cls._decimal(item.reported_value, "reported_value")
        assert reported is not None
        if reported < 0:
            raise ValueError("reported_value must not be negative.")
        tonnes = cls.normalize_amount_to_tonnes(reported, item.reported_unit)

        share = cls._decimal(item.reserve_share_pct, "reserve_share_pct")
        if share is not None and not Decimal("0") <= share <= Decimal("100"):
            raise ValueError("reserve_share_pct must be between 0 and 100.")
        valuation = cls._decimal(item.valuation_value, "valuation_value")
        if valuation is not None and valuation < 0:
            raise ValueError("valuation_value must not be negative.")
        currency = item.valuation_currency.strip().upper() if item.valuation_currency else None
        if (valuation is None) != (currency is None):
            raise ValueError("valuation_value and valuation_currency must be provided together.")
        if currency is not None and not re.fullmatch(r"[A-Z]{3}", currency):
            raise ValueError("valuation_currency must be a three-letter currency code.")
        if item.published_at is not None and (
            item.published_at.tzinfo is None or item.published_at.utcoffset() is None
        ):
            raise ValueError("published_at must be timezone-aware.")
        if not isinstance(item.reference_date, date) or isinstance(item.reference_date, datetime):
            raise ValueError("reference_date must be a date.")
        release = item.source_release.strip()
        if len(release) > 120:
            raise ValueError("source_release must not exceed 120 characters.")

        return {
            "country_iso3": iso3, "country_name": item.country_name.strip(),
            "reporting_entity": item.reporting_entity.strip() if item.reporting_entity else None,
            "metric_code": metric, "reported_value": reported,
            "reported_unit": item.reported_unit.strip().upper(), "value_tonnes": tonnes,
            "reserve_share_pct": share, "valuation_value": valuation,
            "valuation_currency": currency, "reference_date": item.reference_date,
            "published_at": item.published_at, "source_release": release,
            "source_row_key": item.source_row_key,
        }

    @staticmethod
    def _json_default(value: Any) -> str:
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if isinstance(value, Decimal):
            return str(value)
        if isinstance(value, uuid.UUID):
            return str(value)
        return str(value)

    @classmethod
    def _canonical_json(cls, payload: Mapping[str, Any]) -> str:
        return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, default=cls._json_default)

    def register_source(self, source: GoldDataSource) -> uuid.UUID:
        return self.evidence.register_source(source)

    def ingest_observation(self, *, source_id: uuid.UUID,
                           observation: GoldReserveObservation,
                           original_uri: str | None = None) -> GoldReserveIngestionResult:
        values = self.validate_observation(observation)
        raw_payload = dict(observation.raw_payload or {})
        payload = {**values, "raw_payload": raw_payload}
        evidence_json = self._canonical_json(payload)
        evidence_hash = hashlib.sha256(evidence_json.encode("utf-8")).hexdigest()

        evidence_result = self.evidence.ingest_observation(
            source_id=source_id,
            title=f"Gold reserves: {values['country_name']} {values['metric_code']} {values['reference_date']}",
            description="Structured gold-reserve observation with source vintage.",
            payload=payload, original_uri=original_uri,
            published_at=values["published_at"], observed_at=datetime.now().astimezone(),
            language_code="en", evidence_type="API_DATA",
        )
        if evidence_result.evidence_id is None:
            raise RuntimeError("Evidence ingestion returned no evidence_id.")

        observation_id = uuid.uuid4()
        params = {
            "observation_id": observation_id, "source_id": source_id,
            "evidence_id": evidence_result.evidence_id, **values,
            "content_hash": evidence_hash,
            "raw_payload": self._canonical_json(raw_payload),
        }
        with self.engine.begin() as connection:
            inserted_id = connection.execute(text("""
                INSERT INTO fundamentals.gold_reserve_observations (
                    observation_id, source_id, evidence_id, country_iso3, country_name,
                    reporting_entity, metric_code, reported_value, reported_unit, value_tonnes,
                    reserve_share_pct, valuation_value, valuation_currency, reference_date,
                    published_at, source_release, source_row_key, content_hash, raw_payload
                ) VALUES (
                    :observation_id, :source_id, :evidence_id, :country_iso3, :country_name,
                    :reporting_entity, :metric_code, :reported_value, :reported_unit, :value_tonnes,
                    :reserve_share_pct, :valuation_value, :valuation_currency, :reference_date,
                    :published_at, :source_release, :source_row_key, :content_hash,
                    CAST(:raw_payload AS jsonb)
                )
                ON CONFLICT ON CONSTRAINT uq_gold_reserve_observation_vintage_hash
                DO NOTHING
                RETURNING observation_id
            """), params).scalar_one_or_none()
            if inserted_id is None:
                inserted_id = connection.execute(text("""
                    SELECT observation_id FROM fundamentals.gold_reserve_observations
                    WHERE source_id = :source_id AND country_iso3 = :country_iso3
                      AND metric_code = :metric_code AND reference_date = :reference_date
                      AND source_release = :source_release AND content_hash = :content_hash
                    LIMIT 1
                """), params).scalar_one()

        return GoldReserveIngestionResult(
            observation_id=inserted_id, evidence_id=evidence_result.evidence_id,
            content_hash=evidence_hash, inserted=(inserted_id == observation_id),
        )
