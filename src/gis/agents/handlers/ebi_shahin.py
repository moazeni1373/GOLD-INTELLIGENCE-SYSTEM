from datetime import datetime, timezone
from uuid import uuid4

from gis.agents.contracts import (
    AgentAnalysisOutput,
    AgentMessage,
    MessageType,
    OutputStatus,
)
from gis.agents.runtime import AgentRuntime


AGENT_ID = "ebi_shahin"

SPECIALISTS = (
    ("candle_analyst", "gis.agents.handlers.candle_analyst", "register_candle_analyst"),
    ("market_structure", "gis.agents.handlers.market_structure", "register_market_structure"),
    ("liquidity_order_flow", "gis.agents.handlers.liquidity_order_flow", "register_liquidity_order_flow"),
    ("institutional_positioning", "gis.agents.handlers.institutional_positioning", "register_institutional_positioning"),
    ("global_capital_intelligence", "gis.agents.handlers.global_capital_intelligence", "register_global_capital_intelligence"),
    ("macro_geopolitical", "gis.agents.handlers.macro_geopolitical", "register_macro_geopolitical"),
    ("market_psychology", "gis.agents.handlers.market_psychology", "register_market_psychology"),
)


def ebi_shahin_handler(context):
    """CIO orchestration: execute specialists and consolidate their outputs."""

    runtime = AgentRuntime()
    findings = [
        "Ebi Shahin CIO: specialist orchestration started.",
    ]
    limitations = []
    evidence = []
    completed = 0
    partial = 0
    failed = 0

    for agent_id, module_name, register_name in SPECIALISTS:
        try:
            module = __import__(module_name, fromlist=[register_name])
            register = getattr(module, register_name)
            register(runtime)

            now = datetime.now(timezone.utc)
            message = AgentMessage(
                message_id=str(uuid4()),
                conversation_id=context.message.conversation_id,
                sender_id=AGENT_ID,
                recipient_id=agent_id,
                message_type=MessageType.AGENT_REQUEST,
                content=(
                    f"Provide your latest evidence-based XAUUSD analysis. "
                    f"Clearly state unavailable data and uncertainty."
                ),
                created_at=now,
                correlation_id=context.run_id,
            )

            result = runtime.execute(agent_id, message)
            output = result.output

            if output is None:
                failed += 1
                findings.append(
                    f"[{agent_id}] Execution failed: {result.error or 'No output'}"
                )
                continue

            findings.append(
                f"[{agent_id}] Status: {output.status.value}. "
                f"Summary: {output.summary}"
            )

            for item in output.findings:
                findings.append(f"[{agent_id}] {item}")

            limitations.extend(
                f"[{agent_id}] {item}" for item in output.limitations
            )
            evidence.extend(output.evidence)

            if output.status == OutputStatus.COMPLETED:
                completed += 1
            elif output.status == OutputStatus.FAILED:
                failed += 1
            else:
                partial += 1

        except Exception as exc:
            failed += 1
            findings.append(f"[{agent_id}] Execution error: {exc}")

    findings.append(
        f"TEAM SUMMARY: {completed} completed, "
        f"{partial} partial, {failed} failed out of {len(SPECIALISTS)} specialists."
    )

    limitations.extend([
        "CIO conclusions are limited by the quality and coverage of specialist data.",
        "Research-only data must not be interpreted as verified live market data.",
        "No autonomous trading or order execution is authorized.",
        "Potential hidden actors or manipulation require independently verified evidence.",
    ])

    status = (
        OutputStatus.COMPLETED
        if completed == len(SPECIALISTS)
        else OutputStatus.PARTIAL
    )

    summary = (
        f"Ebi Shahin coordinated {len(SPECIALISTS)} specialist agents: "
        f"{completed} completed, {partial} partial, {failed} failed. "
        "The consolidated report contains their actual execution results."
    )

    return AgentAnalysisOutput(
        run_id=context.run_id,
        agent_id=AGENT_ID,
        status=status,
        summary=summary,
        findings=tuple(findings),
        evidence=tuple(evidence),
        limitations=tuple(dict.fromkeys(limitations)),
        confidence=None,
        created_at=datetime.now(timezone.utc),
    )


def register_ebi_shahin(runtime):
    runtime.register_handler(AGENT_ID, ebi_shahin_handler)
