from datetime import date, datetime, timezone
from decimal import Decimal
import pytest

from gis.services.fundamentals.gold_reserve_ingestion import (
    GoldReserveIngestionService, GoldReserveObservation,
)


def valid_observation(**overrides):
    values = dict(
        country_iso3="DEU", country_name="Germany", metric_code="GOLD_HOLDINGS",
        reported_value=Decimal("3352.0"), reported_unit="TONNES",
        reference_date=date(2026, 11, 30),
        published_at=datetime(2026, 12, 15, tzinfo=timezone.utc),
        source_release="2026-12", raw_payload={"reported_by": "test"},
    )
    values.update(overrides)
    return GoldReserveObservation(**values)


@pytest.mark.parametrize(("amount", "unit", "expected"), [
    ("1", "TONNES", Decimal("1")),
    ("1000", "KG", Decimal("1.000")),
    ("1000000", "TROY_OUNCE", Decimal("31.1034768000000")),
])
def test_unit_normalization(amount, unit, expected):
    assert GoldReserveIngestionService.normalize_amount_to_tonnes(amount, unit) == expected


def test_rejects_unknown_unit():
    with pytest.raises(ValueError, match="Unsupported"):
        GoldReserveIngestionService.normalize_amount_to_tonnes(10, "OUNCE")


def test_rejects_negative_holdings():
    with pytest.raises(ValueError, match="negative"):
        GoldReserveIngestionService.validate_observation(valid_observation(reported_value=Decimal("-1")))


def test_rejects_invalid_iso3():
    with pytest.raises(ValueError, match="ISO"):
        GoldReserveIngestionService.validate_observation(valid_observation(country_iso3="DE"))


def test_rejects_share_outside_range():
    with pytest.raises(ValueError, match="between 0 and 100"):
        GoldReserveIngestionService.validate_observation(valid_observation(reserve_share_pct=Decimal("101")))


def test_rejects_naive_publication_timestamp():
    with pytest.raises(ValueError, match="timezone-aware"):
        GoldReserveIngestionService.validate_observation(valid_observation(published_at=datetime(2026, 12, 15)))


def test_rejects_incomplete_valuation_pair():
    with pytest.raises(ValueError, match="provided together"):
        GoldReserveIngestionService.validate_observation(valid_observation(valuation_value=Decimal("1000")))


def test_validates_and_normalizes_observation():
    result = GoldReserveIngestionService.validate_observation(valid_observation())
    assert result["country_iso3"] == "DEU"
    assert result["metric_code"] == "GOLD_HOLDINGS"
    assert result["value_tonnes"] == Decimal("3352.0")
