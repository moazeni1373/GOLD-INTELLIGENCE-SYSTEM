from datetime import datetime, timezone

from gis.agents.contracts import (
    AgentAnalysisOutput,
    AgentMessage,
    MessageType,
    OutputStatus,
)
from gis.agents.runtime import AgentRuntime


class FakeDataAccessService:
    def __init__(self):
        self.calls = []

    def get_price_observations(self, **kwargs):
        self.calls.append(("prices", kwargs))
        return ()

    def get_candles(self, **kwargs):
        self.calls.append(("candles", kwargs))
        return ()

    def get_evidence(self, **kwargs):
        self.calls.append(("evidence", kwargs))
        return ()


def make_message(agent_id):
    return AgentMessage(
        message_id="scoped-message",
        conversation_id="scoped-conversation",
        sender_id="user",
        recipient_id=agent_id,
        message_type=MessageType.USER_REQUEST,
        content="Read available market data.",
        created_at=datetime.now(timezone.utc),
    )


def make_output(context):
    return AgentAnalysisOutput(
        run_id=context.run_id,
        agent_id=context.identity.agent_id,
        status=OutputStatus.COMPLETED,
        summary="Completed.",
        findings=(),
        evidence=(),
        limitations=(),
        confidence=0.5,
        created_at=datetime.now(timezone.utc),
    )


def test_runtime_injects_agent_scoped_data_access():
    service = FakeDataAccessService()
    runtime = AgentRuntime(data_access_service=service)
    captured = {}

    def handler(context):
        captured["agent_id"] = context.identity.agent_id
        captured["prices"] = context.data_access.get_price_observations(
            instrument_symbol="XAUUSD"
        )
        return make_output(context)

    runtime.register_handler("candle_analyst", handler)
    result = runtime.execute(
        "candle_analyst",
        make_message("candle_analyst"),
    )

    assert result.status == OutputStatus.COMPLETED
    assert captured["agent_id"] == "candle_analyst"
    assert captured["prices"] == ()
    assert len(service.calls) == 1
    assert service.calls[0][1]["agent_id"] == "candle_analyst"


def test_scoped_data_access_cannot_choose_another_agent():
    service = FakeDataAccessService()
    runtime = AgentRuntime(data_access_service=service)
    captured = {}

    def handler(context):
        captured["data_access"] = context.data_access
        return make_output(context)

    runtime.register_handler("market_psychology", handler)
    result = runtime.execute(
        "market_psychology",
        make_message("market_psychology"),
    )

    assert result.status == OutputStatus.COMPLETED

    # The public facade exposes no agent_id parameter.
    import inspect

    signature = inspect.signature(
        captured["data_access"].get_candles
    )
    assert "agent_id" not in signature.parameters


def test_scoped_data_access_preserves_service_permission_checks():
    class DenyingService:
        def get_candles(self, **kwargs):
            raise PermissionError("Access denied.")

    runtime = AgentRuntime(data_access_service=DenyingService())
    captured = {}

    def handler(context):
        try:
            context.data_access.get_candles(
                instrument_symbol="XAUUSD",
                timeframe="1h",
            )
        except PermissionError as exc:
            captured["error"] = str(exc)

        return make_output(context)

    runtime.register_handler("market_psychology", handler)
    result = runtime.execute(
        "market_psychology",
        make_message("market_psychology"),
    )

    assert result.status == OutputStatus.COMPLETED
    assert captured["error"] == "Access denied."


def test_scoped_data_access_supports_evidence():
    service = FakeDataAccessService()
    runtime = AgentRuntime(data_access_service=service)
    captured = {}

    def handler(context):
        captured["evidence"] = context.data_access.get_evidence()
        return make_output(context)

    runtime.register_handler("ebi_shahin", handler)
    result = runtime.execute(
        "ebi_shahin",
        make_message("ebi_shahin"),
    )

    assert result.status == OutputStatus.COMPLETED
    assert captured["evidence"] == ()
    assert service.calls[0][1]["agent_id"] == "ebi_shahin"
