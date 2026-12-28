from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from gis.agents.contracts import (
    AgentAnalysisOutput,
    AgentMessage,
    MessageType,
    OutputStatus,
)
from gis.agents.runtime import AgentRuntime


def make_message():
    return AgentMessage(
        message_id="concurrent-message",
        conversation_id="concurrent-conversation",
        sender_id="user",
        recipient_id="candle_analyst",
        message_type=MessageType.USER_REQUEST,
        content="Run concurrent test.",
        created_at=datetime.now(timezone.utc),
    )


def make_output(context):
    return AgentAnalysisOutput(
        run_id=context.run_id,
        agent_id=context.identity.agent_id,
        status=OutputStatus.COMPLETED,
        summary="Completed.",
        findings=("Concurrent execution succeeded.",),
        evidence=(),
        limitations=(),
        confidence=0.9,
        created_at=datetime.now(timezone.utc),
    )


def test_runtime_supports_concurrent_executions():
    runtime = AgentRuntime()
    runtime.register_handler("candle_analyst", make_output)
    message = make_message()

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(
            executor.map(
                lambda _: runtime.execute("candle_analyst", message),
                range(20),
            )
        )

    assert len(results) == 20
    assert all(r.status == OutputStatus.COMPLETED for r in results)
    assert len({r.run_id for r in results}) == 20


def test_concurrent_duplicate_registration_is_rejected():
    runtime = AgentRuntime()

    def register():
        try:
            runtime.register_handler("candle_analyst", make_output)
            return "registered"
        except ValueError:
            return "duplicate"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: register(), range(2)))

    assert results.count("registered") == 1
    assert results.count("duplicate") == 1
