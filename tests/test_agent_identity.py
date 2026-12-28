from datetime import datetime, timezone

import pytest

from gis.agents.registry import (
    AGENT_REGISTRY,
    get_agent,
    get_reporting_agents,
    list_agents,
)
from gis.agents.contracts import (
    AgentMessage,
    AgentAnalysisOutput,
    EvidenceReference,
    MessageType,
    OutputStatus,
)


def test_exactly_eight_agents_registered():
    assert len(list_agents()) == 8


def test_agent_ids_are_unique():
    ids = [agent.agent_id for agent in list_agents()]
    assert len(ids) == len(set(ids))


def test_cio_identity():
    cio = get_agent("ebi_shahin")
    assert cio.display_name == "Ebi Shahin"
    assert cio.title == "Chief Intelligence Officer"
    assert cio.reports_to == ""


def test_seven_reporting_agents():
    assert len(get_reporting_agents()) == 7


def test_unknown_agent_rejected():
    with pytest.raises(KeyError):
        get_agent("unknown_agent")


def test_all_agents_have_required_identity():
    for agent in list_agents():
        assert agent.display_name
        assert agent.title
        assert agent.mission
        assert agent.specialties
        assert agent.responsibilities
        assert agent.personality
        assert agent.avatar_path


def test_agent_message_requires_timezone():
    with pytest.raises(ValueError):
        AgentMessage(
            message_id="m1",
            conversation_id="c1",
            sender_id="ebi_shahin",
            recipient_id="candle_analyst",
            message_type=MessageType.AGENT_REQUEST,
            content="Analyze gold.",
            created_at=datetime(2026, 12, 25),
        )


def test_agent_message_accepts_aware_timestamp():
    message = AgentMessage(
        message_id="m1",
        conversation_id="c1",
        sender_id="ebi_shahin",
        recipient_id="candle_analyst",
        message_type=MessageType.AGENT_REQUEST,
        content="Analyze gold.",
        created_at=datetime.now(timezone.utc),
    )
    assert message.sender_id == "ebi_shahin"


def test_confidence_must_be_between_zero_and_one():
    with pytest.raises(ValueError):
        AgentAnalysisOutput(
            run_id="r1",
            agent_id="candle_analyst",
            status=OutputStatus.COMPLETED,
            summary="Test",
            findings=(),
            evidence=(),
            limitations=(),
            confidence=1.5,
            created_at=datetime.now(timezone.utc),
        )


def test_evidence_timestamp_requires_timezone():
    with pytest.raises(ValueError):
        EvidenceReference(
            evidence_id="e1",
            source_id="s1",
            observed_at=datetime(2026, 12, 25),
            description="Test evidence",
        )


def test_registry_is_read_only():
    with pytest.raises(TypeError):
        AGENT_REGISTRY["new_agent"] = get_agent("ebi_shahin")
