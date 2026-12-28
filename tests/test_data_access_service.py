from datetime import datetime, timezone
from uuid import uuid4

import pytest

from gis.services.data_access.contracts import (
    CandleData,
    PriceObservationData,
)
from gis.services.data_access.service import DataAccessService


def test_service_can_be_created_without_database_connection():
    service = DataAccessService(db_engine=object())

    assert service is not None


def test_candle_contract_rejects_naive_timestamp():
    now = datetime.now(timezone.utc)

    with pytest.raises(ValueError):
        CandleData(
            candle_id=uuid4(),
            instrument_symbol="XAUUSD",
            timeframe="1h",
            open_time=datetime(2026, 1, 1),
            close_time=now,
            open_price=100,
            high_price=101,
            low_price=99,
            close_price=100,
            volume=None,
            price_type="LAST",
            volume_type="UNKNOWN",
            data_origin="PROVIDER",
            source_timeframe=None,
            quality_status="VALID",
            revision_number=1,
            created_at=now,
            source_id=uuid4(),
            provider_name="Test",
            dataset_name="Test",
        )


def test_price_contract_rejects_naive_received_at():
    now = datetime.now(timezone.utc)

    with pytest.raises(ValueError):
        PriceObservationData(
            observation_id=uuid4(),
            instrument_symbol="XAUUSD",
            instrument_name="Gold",
            observed_price=2000,
            currency_code="USD",
            price_basis="SPOT",
            provider_updated_at=now,
            received_at=datetime(2026, 1, 1),
            quality_status="VALID",
            source_id=uuid4(),
            provider_name="Test",
            dataset_name="Test",
        )


def test_candle_access_is_checked_before_database_use():
    service = DataAccessService(db_engine=object())

    with pytest.raises(PermissionError):
        service.get_candles(
            "market_psychology",
            "XAUUSD",
            "1h",
        )


def test_evidence_access_is_checked_before_database_use():
    service = DataAccessService(db_engine=object())

    with pytest.raises(PermissionError):
        service.get_evidence("candle_analyst")
