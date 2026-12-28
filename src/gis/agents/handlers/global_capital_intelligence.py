from datetime import datetime, timezone

from gis.agents.contracts import AgentAnalysisOutput, OutputStatus


AGENT_ID = "global_capital_intelligence"

MONITORING_DOMAINS = (
    "CENTRAL_BANK_RESERVES",
    "GOVERNMENT_GOLD_TRANSACTIONS",
    "GOLD_ETF_FLOWS_AND_HOLDINGS",
    "GOLD_FUTURES_AND_OPTIONS",
    "COMMERCIAL_BANKS_AND_BULLION_INSTITUTIONS",
    "PRIVATE_AND_INSTITUTIONAL_INVESTORS",
    "GOLD_MINING_AND_SUPPLY",
)


def global_capital_intelligence_handler(context):
    """Sophia Laurent: global gold holdings and capital-flow intelligence."""

    now = datetime.now(timezone.utc)

    findings = [
        "Agent initialized: Sophia Laurent — Global Gold Holdings & Capital Flows.",
        "Monitoring scope includes central banks, governments, gold ETFs, futures, financial institutions, investors and gold producers.",
        "No verified global gold holdings or transaction feed is currently connected.",
        "No unsupported estimates or unverified institutional transactions are reported as facts.",
        "Physical gold holdings, ETF investment flows and derivatives positions must be tracked as separate data categories.",
    ]

    limitations = [
        "Central-bank reserve history requires verified official or World Gold Council data.",
        "ETF holdings and flows require fund-level holdings and flow sources.",
        "Futures and options positioning requires exchange and regulatory datasets.",
        "Private transactions and undisclosed institutional holdings cannot be fully observed.",
        "All observations must retain source, event date, publication date, unit and verification status.",
    ]

    return AgentAnalysisOutput(
        run_id=context.run_id,
        agent_id=AGENT_ID,
        status=OutputStatus.PARTIAL,
        summary=(
            "Sophia Laurent is operational. Global gold monitoring domains "
            "are defined; verified holdings and transaction data sources "
            "are not yet connected."
        ),
        findings=tuple(findings),
        evidence=(),
        limitations=tuple(limitations),
        confidence=None,
        created_at=now,
    )


def register_global_capital_intelligence(runtime):
    """Register Sophia Laurent in AgentRuntime."""
    runtime.register_handler(
        AGENT_ID,
        global_capital_intelligence_handler,
    )
