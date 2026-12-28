"""Agent-specific permissions for the currently implemented data domains."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import FrozenSet

from gis.agents.registry import get_agent


MARKET_CANDLES = "market.candles"
ALGOSPECIAL_STAGING = "market.algospecial_staging"
PRICE_OBSERVATIONS = "market.price_observations"
EVIDENCE_REGISTRY = "evidence.registry"

SUPPORTED_CAPABILITIES = frozenset({
    MARKET_CANDLES,
    ALGOSPECIAL_STAGING,
    PRICE_OBSERVATIONS,
    EVIDENCE_REGISTRY,
})


@dataclass(frozen=True)
class AgentDataPolicy:
    agent_id: str
    capabilities: FrozenSet[str]

    def allows(self, capability: str) -> bool:
        return capability in self.capabilities


_COMMON_PRICE_ACCESS = frozenset({PRICE_OBSERVATIONS})

_POLICIES = {
    "candle_analyst": AgentDataPolicy(
        "candle_analyst",
        frozenset({MARKET_CANDLES, ALGOSPECIAL_STAGING, PRICE_OBSERVATIONS}),
    ),
    "market_structure": AgentDataPolicy(
        "market_structure",
        frozenset({MARKET_CANDLES, ALGOSPECIAL_STAGING, PRICE_OBSERVATIONS}),
    ),
    "liquidity_order_flow": AgentDataPolicy(
        "liquidity_order_flow",
        _COMMON_PRICE_ACCESS | frozenset({ALGOSPECIAL_STAGING}),
    ),
    "institutional_positioning": AgentDataPolicy(
        "institutional_positioning",
        _COMMON_PRICE_ACCESS,
    ),
    "ebi_shahin": AgentDataPolicy(
        "ebi_shahin",
        frozenset({
            MARKET_CANDLES,
            PRICE_OBSERVATIONS,
            EVIDENCE_REGISTRY,
        }),
    ),
    "global_capital_intelligence": AgentDataPolicy(
        "global_capital_intelligence",
        _COMMON_PRICE_ACCESS,
    ),
    "macro_geopolitical": AgentDataPolicy(
        "macro_geopolitical",
        _COMMON_PRICE_ACCESS,
    ),
    "market_psychology": AgentDataPolicy(
        "market_psychology",
        _COMMON_PRICE_ACCESS,
    ),
}

AGENT_DATA_POLICIES = MappingProxyType(_POLICIES)


def get_data_policy(agent_id: str) -> AgentDataPolicy:
    get_agent(agent_id)

    try:
        return AGENT_DATA_POLICIES[agent_id]
    except KeyError:
        raise KeyError(f"No data policy configured for agent: {agent_id}") from None


def require_access(agent_id: str, capability: str) -> None:
    policy = get_data_policy(agent_id)

    if capability not in SUPPORTED_CAPABILITIES:
        raise PermissionError(
            f"Unsupported data capability: {capability}"
        )

    if not policy.allows(capability):
        raise PermissionError(
            f"Agent '{agent_id}' is not allowed to access '{capability}'."
        )


