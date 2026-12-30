from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from gis.agents.contracts import (
    AgentMessage,
    MessageType,
    OutputStatus,
)
from gis.agents.runtime import AgentRuntime
from gis.agents.handlers.candle_analyst import (
    candle_analyst_handler,
    register_candle_analyst,
)




class FakeDataAccess:
    def __init__(self, candles=(), prices=()):
        self.candles = candles
        self.prices = prices
        self.calls = []

    def get_candles(self, **kwargs):
        self.calls.append(("candles", kwargs))
        return self.candles

    def get_price_observations(self, **kwargs):
        self.calls.append(("prices", kwargs))
        return self.prices

    def get_algospecial_staging_candles(self, **kwargs):
        self.calls.append(("research_candles", kwargs))
        return ()


def make_message():
    return AgentMessage(
        message_id="candle-test-message",
        conversation_id="candle-test-conversation",
        sender_id="user",
        recipient_id="candle_analyst",
        message_type=MessageType.USER_REQUEST,
        content="Assess XAUUSD market data.",
        created_at=datetime.now(timezone.utc),
    )


def make_price(
    observation_id="observation-001",
    quality_status="VALID",
    observed_price="3636.99",
):
    return SimpleNamespace(
        observation_id=observation_id,
        source_id="source-001",
        provider_updated_at=datetime.now(timezone.utc),
        observed_price=observed_price,
        currency_code="USD",
        provider_name="Gold-API",
        quality_status=quality_status,
        price_basis="INDICATIVE",
    )


def test_handler_reports_insufficient_data_without_candles():
    service = FakeDataAccess(
        candles=(),
        prices=(make_price(),),
    )
    runtime = AgentRuntime(data_access_service=service)
    register_candle_analyst(runtime)

    result = runtime.execute("candle_analyst", make_message())

    assert result.status == OutputStatus.INSUFFICIENT_DATA
    assert result.output is not None
    assert result.output.confidence is None
    assert len(result.output.evidence) == 1
    assert any(
        "No completed" in item
        for item in result.output.limitations
    )


def test_handler_reports_price_quality_distribution():
    service = FakeDataAccess(
        prices=(
            make_price("obs-1", "VALID"),
            make_price("obs-2", "WARNING"),
            make_price("obs-3", "VALID"),
        )
    )
    runtime = AgentRuntime(data_access_service=service)
    register_candle_analyst(runtime)

    result = runtime.execute("candle_analyst", make_message())

    assert result.status == OutputStatus.INSUFFICIENT_DATA
    assert len(result.output.evidence) == 3
    assert any(
        "VALID: 2" in finding and "WARNING: 1" in finding
        for finding in result.output.findings
    )


def test_handler_reports_no_price_observations():
    service = FakeDataAccess()
    runtime = AgentRuntime(data_access_service=service)
    register_candle_analyst(runtime)

    result = runtime.execute("candle_analyst", make_message())

    assert result.status == OutputStatus.INSUFFICIENT_DATA
    assert result.output.evidence == ()
    assert any(
        "No price observations" in item
        for item in result.output.limitations
    )


def test_handler_does_not_claim_technical_analysis_when_candles_exist():
    candle = SimpleNamespace(
        open_time=datetime.now(timezone.utc),
        close_time=datetime.now(timezone.utc),
        open_price=Decimal("3630"),
        high_price=Decimal("3640"),
        low_price=Decimal("3625"),
        close_price=Decimal("3636"),
    )
    service = FakeDataAccess(candles=(candle,))
    runtime = AgentRuntime(data_access_service=service)
    register_candle_analyst(runtime)

    result = runtime.execute("candle_analyst", make_message())

    assert result.status == OutputStatus.PARTIAL
    assert result.output.confidence is None
    assert any(
        "not yet been implemented" in item
        for item in result.output.limitations
    )


def test_handler_uses_point_in_time_execution_timestamp():
    service = FakeDataAccess()
    runtime = AgentRuntime(data_access_service=service)
    register_candle_analyst(runtime)

    result = runtime.execute("candle_analyst", make_message())

    assert result.status == OutputStatus.INSUFFICIENT_DATA

    calls = dict(service.calls)
    assert calls["candles"]["as_of"] == result.started_at
    assert calls["prices"]["as_of"] == result.started_at



