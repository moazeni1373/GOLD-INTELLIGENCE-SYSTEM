from datetime import datetime, timezone
from statistics import median

from gis.agents.contracts import AgentAnalysisOutput, OutputStatus


AGENT_ID = "liquidity_order_flow"


def _number(candle, field):
    value = getattr(candle, field, None)
    if value is None:
        value = getattr(candle, f"{field}_price")
    return float(value)


def analyze_liquidity(candles, lookback=20):
    highs = [_number(c, "high") for c in candles]
    lows = [_number(c, "low") for c in candles]
    closes = [_number(c, "close") for c in candles]
    volumes = [float(c.tick_volume or 0) for c in candles]
    spreads = [
        float(c.spread_raw) if c.spread_raw is not None else None
        for c in candles
    ]

    sweeps = []
    volume_ratios = []
    spread_ratios = []

    for i in range(lookback, len(candles)):
        previous_high = max(highs[i-lookback:i])
        previous_low = min(lows[i-lookback:i])

        # Buy-side liquidity sweep: breach above prior high, close back below.
        if highs[i] > previous_high and closes[i] < previous_high:
            sweeps.append({
                "type": "BUY_SIDE_SWEEP",
                "index": i,
                "level": previous_high,
                "wick": highs[i] - previous_high,
            })

        # Sell-side liquidity sweep: breach below prior low, close back above.
        if lows[i] < previous_low and closes[i] > previous_low:
            sweeps.append({
                "type": "SELL_SIDE_SWEEP",
                "index": i,
                "level": previous_low,
                "wick": previous_low - lows[i],
            })

        baseline_volume = median(volumes[i-lookback:i])
        if baseline_volume > 0:
            volume_ratios.append(volumes[i] / baseline_volume)

        current_spread = spreads[i]
        previous_spreads = [
            x for x in spreads[i-lookback:i] if x is not None and x > 0
        ]
        if current_spread is not None and previous_spreads:
            baseline_spread = median(previous_spreads)
            if baseline_spread > 0:
                spread_ratios.append(current_spread / baseline_spread)

    return {
        "sweeps": sweeps,
        "volume_ratios": volume_ratios,
        "spread_ratios": spread_ratios,
        "latest_volume_ratio": volume_ratios[-1] if volume_ratios else None,
        "latest_spread_ratio": spread_ratios[-1] if spread_ratios else None,
    }


def elena_voss_handler(context):
    now = datetime.now(timezone.utc)
    limitations = [
        "Research-only AlgoSpecial historical data.",
        "TickVolume represents tick counts, not traded volume.",
        "Spread unit and price basis are unverified; spread is relative only.",
        "OHLC-based sweeps are heuristic and cannot confirm actual order flow.",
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

        if not candles or len(candles) < 25:
            return AgentAnalysisOutput(
                run_id=context.run_id,
                agent_id=AGENT_ID,
                status=OutputStatus.INSUFFICIENT_DATA,
                summary="Elena Voss: insufficient research candles.",
                findings=(),
                evidence=(),
                limitations=tuple(limitations),
                confidence=None,
                created_at=now,
            )

        result = analyze_liquidity(candles)
        sweeps = result["sweeps"]

        buy_sweeps = sum(
            1 for s in sweeps if s["type"] == "BUY_SIDE_SWEEP"
        )
        sell_sweeps = sum(
            1 for s in sweeps if s["type"] == "SELL_SIDE_SWEEP"
        )

        findings = [
            f"Research candles analyzed: {len(candles)}",
            f"Buy-side liquidity sweep candidates: {buy_sweeps}",
            f"Sell-side liquidity sweep candidates: {sell_sweeps}",
        ]

        for sweep in sweeps[-8:]:
            findings.append(
                f"{sweep['type']} near {sweep['level']:.3f}"
            )

        if result["latest_volume_ratio"] is not None:
            findings.append(
                "Latest tick-volume ratio vs prior baseline: "
                f"{result['latest_volume_ratio']:.2f}x"
            )

        if result["latest_spread_ratio"] is not None:
            findings.append(
                "Latest raw-spread ratio vs prior baseline: "
                f"{result['latest_spread_ratio']:.2f}x"
            )

        summary = (
            f"Elena analyzed {len(candles)} research candles and detected "
            f"{len(sweeps)} liquidity sweep candidates "
            f"({buy_sweeps} buy-side, {sell_sweeps} sell-side)."
        )

        return AgentAnalysisOutput(
            run_id=context.run_id,
            agent_id=AGENT_ID,
            status=OutputStatus.PARTIAL,
            summary=summary,
            findings=tuple(findings),
            evidence=(),
            limitations=tuple(limitations),
            confidence=None,
            created_at=now,
        )

    except Exception as exc:
        return AgentAnalysisOutput(
            run_id=context.run_id,
            agent_id=AGENT_ID,
            status=OutputStatus.FAILED,
            summary=f"Elena analysis failed: {exc}",
            findings=(),
            evidence=(),
            limitations=tuple(limitations),
            confidence=None,
            created_at=now,
        )


def register_liquidity_order_flow(runtime):
    runtime.register_handler(AGENT_ID, elena_voss_handler)
