from datetime import datetime, timezone

import pytest

from gis.agents.contracts import (
    AgentAnalysisOutput,
    AgentMessage,
    MessageType,
    OutputStatus,
)
from gis.agents.runtime import AgentRuntime


def make_message(recipient_id="candle_analyst"):
    return AgentMessage(
        message_id="message-001",
        conversation_id="conversation-001",
        sender_id="user",
        recipient_id=recipient_id,
        message_type=MessageType.USER_REQUEST,
        content="Analyze the available market data.",
        created_at=datetime.now(timezone.utc),
    )


def make_output(context):
    return AgentAnalysisOutput(
        run_id=context.run_id,
        agent_id=context.identity.agent_id,
        status=OutputStatus.COMPLETED,
        summary="Analysis completed.",
        findings=("Finding one",),
        evidence=(),
        limitations=(),
        confidence=0.8,
        created_at=datetime.now(timezone.utc),
    )


def test_register_handler_for_known_agent():
    runtime = AgentRuntime()
    runtime.register_handler("candle_analyst", make_output)
    assert "candle_analyst" in runtime._handlers


def test_unknown_agent_cannot_register_handler():
    runtime = AgentRuntime()
    with pytest.raises(KeyError):
        runtime.register_handler("unknown_agent", make_output)


def test_duplicate_handler_registration_is_rejected():
    runtime = AgentRuntime()
    runtime.register_handler("candle_analyst", make_output)

    with pytest.raises(ValueError):
        runtime.register_handler("candle_analyst", make_output)


def test_successful_agent_execution():
    runtime = AgentRuntime()
    runtime.register_handler("candle_analyst", make_output)

    result = runtime.execute("candle_analyst", make_message())

    assert result.status == OutputStatus.COMPLETED
    assert result.output is not None
    assert result.output.agent_id == "candle_analyst"
    assert result.output.run_id == result.run_id
    assert result.error is None
    assert result.completed_at >= result.started_at
    assert result.duration_ms >= 0


def test_wrong_message_recipient_is_rejected():
    runtime = AgentRuntime()
    runtime.register_handler("candle_analyst", make_output)

    with pytest.raises(ValueError):
        runtime.execute(
            "candle_analyst",
            make_message(recipient_id="market_structure"),
        )


def test_missing_handler_returns_failed_result():
    runtime = AgentRuntime()

    result = runtime.execute("candle_analyst", make_message())

    assert result.status == OutputStatus.FAILED
    assert result.output is None
    assert "No handler registered" in result.error


def test_handler_exception_returns_failed_result():
    runtime = AgentRuntime()

    def failing_handler(context):
        raise RuntimeError("Simulated agent failure.")

    runtime.register_handler("candle_analyst", failing_handler)
    result = runtime.execute("candle_analyst", make_message())

    assert result.status == OutputStatus.FAILED
    assert result.output is None
    assert "Simulated agent failure" in result.error


def test_mismatched_output_identity_returns_failed_result():
    runtime = AgentRuntime()

    def invalid_handler(context):
        output = make_output(context)
        return AgentAnalysisOutput(
            run_id=output.run_id,
            agent_id="market_structure",
            status=OutputStatus.COMPLETED,
            summary=output.summary,
            findings=output.findings,
            evidence=output.evidence,
            limitations=output.limitations,
            confidence=output.confidence,
            created_at=output.created_at,
        )

    runtime.register_handler("candle_analyst", invalid_handler)
    result = runtime.execute("candle_analyst", make_message())

    assert result.status == OutputStatus.FAILED
    assert result.output is None
    assert "must match" in result.error
