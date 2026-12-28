from datetime import datetime, timezone

from gis.agents.contracts import AgentAnalysisOutput, OutputStatus


AGENT_ID = "institutional_positioning"


def institutional_positioning_handler(context):
    """Daniel Brooks: institutional positioning intelligence."""

    now = datetime.now(timezone.utc)

    findings = [
        "Agent initialized: Daniel Brooks — Institutional Positioning.",
        "No verified COT or institutional positioning dataset is currently connected.",
        "Institutional long/short exposure cannot yet be quantified.",
        "Price and candle movements alone are not evidence of institutional positions.",
        "COT data integration is required for substantive positioning analysis.",
    ]

    limitations = [
        "No verified COT data provider is currently configured.",
        "No institutional long/short exposure or trader-category breakdown is available.",
        "No institutional positioning conclusions are generated from price-only proxies.",
    ]

    return AgentAnalysisOutput(
        run_id=context.run_id,
        agent_id=AGENT_ID,
        status=OutputStatus.PARTIAL,
        summary=(
            "Daniel Brooks is operational. Institutional positioning analysis "
            "is awaiting a verified COT or equivalent data source."
        ),
        findings=tuple(findings),
        evidence=(),
        limitations=tuple(limitations),
        confidence=None,
        created_at=now,
    )


def register_institutional_positioning(runtime):
    """Register Daniel Brooks in AgentRuntime."""
    runtime.register_handler(
        AGENT_ID,
        institutional_positioning_handler,
    )
