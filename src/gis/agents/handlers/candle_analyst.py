"""Operational candle analysis handler for Amelia Carter."""

from decimal import Decimal
from types import SimpleNamespace
from datetime import datetime

from gis.agents.contracts import (
    AgentAnalysisOutput,
    EvidenceReference,
    OutputStatus,
)
from gis.services.market_data.trend_momentum import analyze_trend_momentum
from gis.services.market_data.candle_patterns import detect_candle_patterns
from gis.services.market_data.candle_features import (
    calculate_atr,
    extract_candle_features,
)


AGENT_ID = "candle_analyst"
INSTRUMENT_SYMBOL = "XAUUSD"
TIMEFRAME = "1h"
ATR_PERIOD = 14


def _display(value):
    if hasattr(value, "value"):
        return str(value.value)
    return str(value)


def _number(value: Decimal | None, digits: int = 4) -> str:
    if value is None:
        return "N/A"

    return f"{value:.{digits}f}"


def candle_analyst_handler(context) -> AgentAnalysisOutput:
    """Assess candle geometry and volatility without inventing signals."""

    as_of = context.requested_at

    candles = context.data_access.get_candles(
        instrument_symbol=INSTRUMENT_SYMBOL,
        timeframe=TIMEFRAME,
        as_of=as_of,
        limit=500,
    )

    prices = context.data_access.get_price_observations(
        instrument_symbol=INSTRUMENT_SYMBOL,
        as_of=as_of,
        limit=10,
    )

    # Research Mode: isolated analysis of unverified AlgoSpecial archive.
    research_items = context.data_access.get_algospecial_staging_candles(
        instrument_symbol="XAUUSD",
        timeframe="M1",
        start_time=datetime(2026, 10, 22),
        end_time=datetime(2026, 10, 31),
        limit=10000,
    )

    research_candles = tuple(
        SimpleNamespace(
            open_time=item.timestamp_naive,
            open_price=item.open_price,
            high_price=item.high_price,
            low_price=item.low_price,
            close_price=item.close_price,
        )
        for item in research_items
    )

    findings = [
        f"Instrument requested: {INSTRUMENT_SYMBOL}.",
        f"Closed {TIMEFRAME} candles available: {len(candles)}.",
        f"Price observations available: {len(prices)}.",
    ]

    if research_candles:
        research_patterns = detect_candle_patterns(research_candles)
        research_trend = analyze_trend_momentum(research_candles)
        research_atr = calculate_atr(research_candles, period=ATR_PERIOD)

        findings.extend([
            "RESEARCH MODE - ALGOSPECIAL HISTORICAL ARCHIVE:",
            f"Research M1 candles analyzed: {len(research_candles)}.",
            f"RESEARCH trend: {research_trend.trend}.",
            f"RESEARCH momentum: {research_trend.momentum}.",
            f"RESEARCH EMA(9): {_number(research_trend.ema_fast)}.",
            f"RESEARCH EMA(21): {_number(research_trend.ema_slow)}.",
            f"RESEARCH RSI(14): {_number(research_trend.rsi, 2)}.",
            f"RESEARCH ROC(10): {_number(research_trend.roc, 2)}%.",
            f"RESEARCH ATR(14): {_number(research_atr)}.",
            (
                "RESEARCH detected patterns: "
                + (
                    ", ".join(
                        f"{p.name} ({p.direction})"
                        for p in research_patterns[-20:]
                    )
                    if research_patterns else "none"
                )
                + "."
            ),
        ])
    else:
        findings.append(
            "RESEARCH MODE: no AlgoSpecial staging candles available."
        )

    limitations = []
    evidence = []

    quality_counts = {}

    for item in prices:
        quality = _display(item.quality_status)
        quality_counts[quality] = quality_counts.get(quality, 0) + 1

        evidence.append(
            EvidenceReference(
                evidence_id=str(item.observation_id),
                source_id=str(item.source_id),
                observed_at=item.provider_updated_at,
                description=(
                    f"{item.provider_name} price observation: "
                    f"{item.observed_price} {item.currency_code}; "
                    f"quality={quality}; "
                    f"basis={item.price_basis}."
                ),
            )
        )

    if quality_counts:
        quality_summary = ", ".join(
            f"{quality}: {count}"
            for quality, count in sorted(quality_counts.items())
        )
        findings.append(
            f"Price observation quality distribution: {quality_summary}."
        )

    if prices:
        latest = prices[0]
        findings.append(
            "Latest available price observation: "
            f"{latest.observed_price} {latest.currency_code}; "
            f"provider={latest.provider_name}; "
            f"provider_time={latest.provider_updated_at.isoformat()}; "
            f"quality={_display(latest.quality_status)}."
        )
    else:
        limitations.append(
            "No price observations were available for XAUUSD "
            "at the requested point in time."
        )

    if not candles and research_candles:
        limitations.extend([
            "Operational 1h candles are unavailable.",
            "Research results use AlgoSpecial M1 archive only.",
            "AlgoSpecial timezone and price basis are unverified.",
            "Research results are not operational trading signals.",
        ])
        summary = (
            f"Operational candles unavailable. Research Mode analyzed "
            f"{len(research_candles)} AlgoSpecial M1 candles. "
            "Historical findings are provided for research only."
        )
        status = OutputStatus.PARTIAL
        confidence = None

    elif not candles:
        limitations.extend([
            f"No completed {TIMEFRAME} candles were available "
            "at the requested point in time.",
            "Candlestick patterns, price action, momentum, "
            "market structure and directional forecasts cannot "
            "be assessed without sufficient OHLCV history.",
        ])

        summary = (
            "Insufficient historical candle data for technical analysis. "
            "Available price observations were inspected as contextual "
            "market data only. No directional conclusion is issued."
        )

        status = OutputStatus.INSUFFICIENT_DATA
        confidence = None

    else:
        latest_candle = max(
            candles,
            key=lambda item: item.open_time,
        )

        features = extract_candle_features(latest_candle)

        findings.extend([
            f"Latest candle direction: {features.direction}.",
            f"Latest candle body size: {_number(features.body_size)}.",
            f"Latest candle total range: {_number(features.total_range)}.",
            f"Latest candle upper shadow: {_number(features.upper_shadow)}.",
            f"Latest candle lower shadow: {_number(features.lower_shadow)}.",
            (
                "Latest candle body/range ratio: "
                f"{_number(features.body_to_range_ratio * Decimal('100') if features.body_to_range_ratio is not None else None)}%."
            ),
            (
                "Latest candle close position: "
                f"{_number(features.close_position * Decimal('100') if features.close_position is not None else None)}%."
            ),
        ])

        patterns = detect_candle_patterns(candles)

        if patterns:
            findings.append(
                "Detected candlestick patterns: "
                + "; ".join(
                    f"{pattern.name} ({pattern.direction}, "
                    f"{pattern.strength})"
                    for pattern in patterns
                )
                + "."
            )
        else:
            findings.append(
                "No configured candlestick patterns detected "
                "in the available candle history."
            )

        trend_analysis = analyze_trend_momentum(candles)

        findings.append(
            f"Trend assessment: {trend_analysis.trend}."
        )
        findings.append(
            f"Momentum assessment: {trend_analysis.momentum}."
        )

        if trend_analysis.ema_fast is not None:
            findings.append(
                f"EMA(9): {_number(trend_analysis.ema_fast)}."
            )

        if trend_analysis.ema_slow is not None:
            findings.append(
                f"EMA(21): {_number(trend_analysis.ema_slow)}."
            )

        if trend_analysis.rsi is not None:
            findings.append(
                f"RSI(14): {_number(trend_analysis.rsi, 2)}."
            )
        else:
            limitations.append(
                "Insufficient history for RSI(14)."
            )

        if trend_analysis.roc is not None:
            findings.append(
                f"ROC(10): {_number(trend_analysis.roc, 2)}%."
            )
        else:
            limitations.append(
                "Insufficient history for ROC(10)."
            )

        if trend_analysis.trend == "INSUFFICIENT_DATA":
            limitations.append(
                "Insufficient history for EMA trend classification."
            )

        atr = calculate_atr(candles, period=ATR_PERIOD)

        if atr is None:
            findings.append(
                f"ATR({ATR_PERIOD}): unavailable; "
                f"at least {ATR_PERIOD} candles are required."
            )
            limitations.append(
                f"Insufficient candle history for ATR({ATR_PERIOD})."
            )
        else:
            findings.append(
                f"ATR({ATR_PERIOD}): {_number(atr)}."
            )

        limitations.extend([
            "Extracted candle features are descriptive measurements, "
            "not standalone trading signals.",
            "Candlestick pattern recognition and technical signal "
            "interpretation have not yet been implemented.",
            "Market structure, momentum and directional forecasting "
            "remain outside the current implementation.",
        ])

        summary = (
            f"Retrieved {len(candles)} completed {TIMEFRAME} candles "
            "for XAUUSD. Candle geometry was extracted successfully. "
            "Directional interpretation is not yet implemented."
        )

        status = OutputStatus.PARTIAL
        confidence = None

    return AgentAnalysisOutput(
        run_id=context.run_id,
        agent_id=AGENT_ID,
        status=status,
        summary=summary,
        findings=tuple(findings),
        evidence=tuple(evidence),
        limitations=tuple(limitations),
        confidence=confidence,
        created_at=as_of,
    )


def register_candle_analyst(runtime):
    """Register Amelia Carter's operational handler."""

    runtime.register_handler(
        AGENT_ID,
        candle_analyst_handler,
    )