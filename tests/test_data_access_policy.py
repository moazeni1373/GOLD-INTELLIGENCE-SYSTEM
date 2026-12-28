import pytest

from gis.services.data_access.policies import (
    EVIDENCE_REGISTRY,
    MARKET_CANDLES,
    PRICE_OBSERVATIONS,
    get_data_policy,
    require_access,
)


def test_all_eight_agents_have_a_policy():
    from gis.agents.registry import list_agents

    assert len(list_agents()) == 8

    for agent in list_agents():
        assert get_data_policy(agent.agent_id).agent_id == agent.agent_id


def test_candle_analyst_can_access_candles():
    require_access("candle_analyst", MARKET_CANDLES)


def test_market_structure_can_access_candles():
    require_access("market_structure", MARKET_CANDLES)


def test_specialist_cannot_access_evidence_registry():
    with pytest.raises(PermissionError):
        require_access("candle_analyst", EVIDENCE_REGISTRY)


def test_only_cio_can_access_evidence_registry():
    require_access("ebi_shahin", EVIDENCE_REGISTRY)


def test_unknown_agent_is_rejected():
    with pytest.raises(KeyError):
        require_access("unknown_agent", PRICE_OBSERVATIONS)


def test_unsupported_capability_is_rejected():
    with pytest.raises(PermissionError):
        require_access("ebi_shahin", "market.options")


def test_registry_is_immutable():
    from gis.services.data_access.policies import AGENT_DATA_POLICIES

    with pytest.raises(TypeError):
        AGENT_DATA_POLICIES["new_agent"] = None


def test_order_flow_is_not_granted_without_implementation():
    with pytest.raises(PermissionError):
        require_access("liquidity_order_flow", "market.order_flow")


def test_cio_has_market_and_evidence_access():
    policy = get_data_policy("ebi_shahin")

    assert policy.allows(MARKET_CANDLES)
    assert policy.allows(PRICE_OBSERVATIONS)
    assert policy.allows(EVIDENCE_REGISTRY)
