from datetime import datetime, timezone

import pytest

from gis.agents.contracts import AgentAnalysisOutput, OutputStatus
from gis.agents.dispatcher import AgentDispatcher
from gis.agents.runtime import AgentRuntime


def make_output(context):
    return AgentAnalysisOutput(
        run_id=context.run_id,
        agent_id=context.identity.agent_id,
        status=OutputStatus.COMPLETED,
        summary="Independent analysis completed.",
        findings=("Finding",),
        evidence=(),
        limitations=(),
        confidence=0.75,
        created_at=datetime.now(timezone.utc),
    )


def build_dispatcher(agent_ids):
    runtime = AgentRuntime()
    for agent_id in agent_ids:
        runtime.register_handler(agent_id, make_output)
    return AgentDispatcher(runtime)


def test_user_can_send_direct_message():
    dispatcher = build_dispatcher(["candle_analyst"])

    result = dispatcher.dispatch_direct(
        sender_id="user",
        recipient_id="candle_analyst",
        content="Analyze the latest candles.",
    )

    assert result.status == OutputStatus.COMPLETED
    assert result.output.agent_id == "candle_analyst"


def test_agent_can_send_direct_message():
    dispatcher = build_dispatcher(
        ["candle_analyst", "market_structure"]
    )

    result = dispatcher.dispatch_direct(
        sender_id="candle_analyst",
        recipient_id="market_structure",
        content="Please review the market structure.",
    )

    assert result.status == OutputStatus.COMPLETED


def test_direct_message_rejects_unknown_sender():
    dispatcher = build_dispatcher(["candle_analyst"])

    with pytest.raises(KeyError):
        dispatcher.dispatch_direct(
            sender_id="unknown_agent",
            recipient_id="candle_analyst",
            content="Test",
        )


def test_direct_message_rejects_unknown_recipient():
    dispatcher = build_dispatcher(["candle_analyst"])

    with pytest.raises(KeyError):
        dispatcher.dispatch_direct(
            sender_id="user",
            recipient_id="unknown_agent",
            content="Test",
        )


def test_direct_message_rejects_empty_content():
    dispatcher = build_dispatcher(["candle_analyst"])

    with pytest.raises(ValueError):
        dispatcher.dispatch_direct(
            sender_id="user",
            recipient_id="candle_analyst",
            content="   ",
        )


def test_team_broadcast_reaches_all_recipients():
    agent_ids = (
        "candle_analyst",
        "market_structure",
        "liquidity_order_flow",
    )
    dispatcher = build_dispatcher(agent_ids)

    result = dispatcher.broadcast(
        sender_id="user",
        recipient_ids=agent_ids,
        content="Assess the current gold market.",
    )

    assert len(result.deliveries) == 3
    assert result.successful_count == 3
    assert result.failed_count == 0


def test_team_broadcast_preserves_shared_conversation():
    agent_ids = ("candle_analyst", "market_structure")
    dispatcher = build_dispatcher(agent_ids)

    result = dispatcher.broadcast(
        sender_id="user",
        recipient_ids=agent_ids,
        content="Discuss the current market structure.",
    )

    assert all(
        delivery.agent_id in agent_ids
        for delivery in result.deliveries
    )
    assert result.conversation_id


def test_team_broadcast_continues_after_agent_failure():
    runtime = AgentRuntime()
    runtime.register_handler("candle_analyst", make_output)

    def failing_handler(context):
        raise RuntimeError("Agent unavailable.")

    runtime.register_handler("market_structure", failing_handler)
    dispatcher = AgentDispatcher(runtime)

    result = dispatcher.broadcast(
        sender_id="user",
        recipient_ids=("candle_analyst", "market_structure"),
        content="Analyze the market.",
    )

    assert len(result.deliveries) == 2
    assert result.successful_count == 1
    assert result.failed_count == 1


def test_team_broadcast_rejects_duplicate_recipients():
    dispatcher = build_dispatcher(["candle_analyst"])

    with pytest.raises(ValueError):
        dispatcher.broadcast(
            sender_id="user",
            recipient_ids=("candle_analyst", "candle_analyst"),
            content="Test",
        )


def test_team_broadcast_rejects_sender_as_recipient():
    dispatcher = build_dispatcher(["candle_analyst"])

    with pytest.raises(ValueError):
        dispatcher.broadcast(
            sender_id="candle_analyst",
            recipient_ids=("candle_analyst",),
            content="Test",
        )


def test_team_broadcast_rejects_empty_recipient_list():
    dispatcher = build_dispatcher(["candle_analyst"])

    with pytest.raises(ValueError):
        dispatcher.broadcast(
            sender_id="user",
            recipient_ids=(),
            content="Test",
        )


def test_invalid_recipient_prevents_partial_broadcast():
    dispatcher = build_dispatcher(["candle_analyst"])

    with pytest.raises(KeyError):
        dispatcher.broadcast(
            sender_id="user",
            recipient_ids=("candle_analyst", "unknown_agent"),
            content="Test",
        )


def test_team_broadcast_counts_failed_output_status():
    runtime = AgentRuntime()

    def failed_output(context):
        return AgentAnalysisOutput(
            run_id=context.run_id,
            agent_id=context.identity.agent_id,
            status=OutputStatus.FAILED,
            summary="Analysis failed.",
            findings=(),
            evidence=(),
            limitations=("Execution failed",),
            confidence=None,
            created_at=datetime.now(timezone.utc),
        )

    runtime.register_handler("candle_analyst", failed_output)
    dispatcher = AgentDispatcher(runtime)

    result = dispatcher.broadcast(
        sender_id="user",
        recipient_ids=("candle_analyst",),
        content="Analyze the market.",
    )

    assert result.successful_count == 0
    assert result.failed_count == 1


def test_team_broadcast_counts_failed_output_status():
    runtime = AgentRuntime()

    def failed_output(context):
        return AgentAnalysisOutput(
            run_id=context.run_id,
            agent_id=context.identity.agent_id,
            status=OutputStatus.FAILED,
            summary="Analysis failed.",
            findings=(),
            evidence=(),
            limitations=("Execution failed",),
            confidence=None,
            created_at=datetime.now(timezone.utc),
        )

    runtime.register_handler("candle_analyst", failed_output)
    dispatcher = AgentDispatcher(runtime)

    result = dispatcher.broadcast(
        sender_id="user",
        recipient_ids=("candle_analyst",),
        content="Analyze the market.",
    )

    assert result.successful_count == 0
    assert result.failed_count == 1
