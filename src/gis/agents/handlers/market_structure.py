from datetime import datetime, timezone
from dataclasses import dataclass
from typing import Any

from gis.agents.contracts import AgentAnalysisOutput, OutputStatus


@dataclass
class SwingPoint:
    index: int
    timestamp: Any
    price: float
    kind: str
    classification: str = ""


def _value(candle, name):
    value = getattr(candle, name, None)
    if value is None:
        value = getattr(candle, f"{name}_price")
    return float(value)


def analyze_market_structure(candles, pivot_window=3):
    if len(candles) < pivot_window * 2 + 5:
        return {
            "swings": [],
            "trend": "INSUFFICIENT_DATA",
            "bos": [],
            "choch": [],
        }

    highs = [_value(c, "high") for c in candles]
    lows = [_value(c, "low") for c in candles]
    closes = [_value(c, "close") for c in candles]

    swings = []

    for i in range(pivot_window, len(candles) - pivot_window):
        left = i - pivot_window
        right = i + pivot_window + 1

        if highs[i] == max(highs[left:right]) and highs[i] > max(
            highs[left:i] + highs[i + 1:right]
        ):
            swings.append(SwingPoint(
                i, getattr(candles[i], "timestamp_naive", None),
                highs[i], "HIGH"
            ))

        if lows[i] == min(lows[left:right]) and lows[i] < min(
            lows[left:i] + lows[i + 1:right]
        ):
            swings.append(SwingPoint(
                i, getattr(candles[i], "timestamp_naive", None),
                lows[i], "LOW"
            ))

    swings.sort(key=lambda x: x.index)

    previous_high = None
    previous_low = None

    for swing in swings:
        if swing.kind == "HIGH":
            swing.classification = (
                "HH" if previous_high is not None and swing.price > previous_high
                else "LH" if previous_high is not None
                else "INITIAL_HIGH"
            )
            previous_high = swing.price
        else:
            swing.classification = (
                "HL" if previous_low is not None and swing.price > previous_low
                else "LL" if previous_low is not None
                else "INITIAL_LOW"
            )
            previous_low = swing.price

    recent = swings[-8:]
    highs_recent = [s for s in recent if s.kind == "HIGH"]
    lows_recent = [s for s in recent if s.kind == "LOW"]

    trend = "RANGE"
    if len(highs_recent) >= 2 and len(lows_recent) >= 2:
        bullish = (
            highs_recent[-1].price > highs_recent[-2].price
            and lows_recent[-1].price > lows_recent[-2].price
        )
        bearish = (
            highs_recent[-1].price < highs_recent[-2].price
            and lows_recent[-1].price < lows_recent[-2].price
        )
        if bullish:
            trend = "BULLISH"
        elif bearish:
            trend = "BEARISH"

    bos = []
    choch = []

    if highs_recent and lows_recent:
        last_close = closes[-1]
        last_high = highs_recent[-1].price
        last_low = lows_recent[-1].price

        if last_close > last_high:
            bos.append({"direction": "BULLISH", "level": last_high})
            if trend == "BEARISH":
                choch.append({"direction": "BULLISH", "level": last_high})

        elif last_close < last_low:
            bos.append({"direction": "BEARISH", "level": last_low})
            if trend == "BULLISH":
                choch.append({"direction": "BEARISH", "level": last_low})

    return {
        "swings": swings,
        "trend": trend,
        "bos": bos,
        "choch": choch,
    }


def handle_market_structure(context):
    limitations = [
        "Research data only: AlgoSpecial timestamps and price basis are unverified.",
        "Swing and structure rules are deterministic MVP heuristics, not statistically validated.",
        "Results are not operational trading signals.",
    ]

    try:
        candles = context.data_access.get_algospecial_staging_candles(
            instrument_symbol="XAUUSD",
            timeframe="M1",
            start_time=datetime(2026, 10, 22),
            end_time=datetime(2026, 10, 31),
            limit=10000,
        )

        if hasattr(candles, "candles"):
            candles = candles.candles

        if not candles:
            return AgentAnalysisOutput(
                run_id=context.run_id,
                agent_id="market_structure",
                status=OutputStatus.INSUFFICIENT_DATA,
                summary="Lucas Moretti: insufficient historical candle data.",
                findings=[],
                evidence=[],
                limitations=limitations,
                confidence=None,
            created_at=datetime.now(timezone.utc),
            )

        result = analyze_market_structure(candles)
        swings = result["swings"]

        findings = [
            f"Research candles analyzed: {len(candles)}",
            f"Market structure trend: {result['trend']}",
            f"Swing points detected: {len(swings)}",
        ]

        if swings:
            findings.append(
                "Recent structure: " + ", ".join(
                    f"{s.kind} {s.classification} @ {s.price:.3f}"
                    for s in swings[-8:]
                )
            )

        for event in result["bos"]:
            findings.append(
                f"BOS {event['direction']} at {event['level']:.3f}"
            )

        for event in result["choch"]:
            findings.append(
                f"CHOCH {event['direction']} at {event['level']:.3f}"
            )

        return AgentAnalysisOutput(
            run_id=context.run_id,
            agent_id="market_structure",
            status=OutputStatus.PARTIAL,
            summary=(
                f"Lucas Moretti analyzed {len(candles)} research candles. "
                f"Detected market structure: {result['trend']}."
            ),
            findings=findings,
            evidence=[],
            limitations=limitations,
            confidence=None,
            created_at=datetime.now(timezone.utc),
        )

    except Exception as exc:
        return AgentAnalysisOutput(
            run_id=context.run_id,
            agent_id="market_structure",
            status=OutputStatus.FAILED,
            summary=f"Market structure analysis failed: {exc}",
            findings=[],
            evidence=[],
            limitations=limitations,
            confidence=None,
            created_at=datetime.now(timezone.utc),
        )


def register_market_structure(runtime):
    runtime.register_handler("market_structure", handle_market_structure)





