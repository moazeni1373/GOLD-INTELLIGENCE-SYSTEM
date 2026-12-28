# AlgoSpecial Historical Data Quality Report

- Status: **PASS**
- Symbol: XAUUSD
- Timeframe: M1
- Files read: 632
- Records seen: 717330
- Valid records: 717330
- Invalid records: 0
- Unreadable files: 0
- First timestamp (raw): 2024-10-21T00:00:00
- Last timestamp (raw): 2026-10-30T20:57:00

## Issue counts
- FLAT_CANDLE: 8
- TIME_GAP: 438

## Distributions
### candle_range
- count: 717330
- min: 0.0
- max: 131.67
- mean: 1.867354
- median: 1.362
- p95: 4.87
- p99: 9.337
### candle_body
- count: 717330
- min: 0.0
- max: 121.449
- mean: 0.951789
- median: 0.559
- p95: 3.062
- p99: 6.152
### tick_volume
- count: 717330
- min: 1.0
- max: 8286.0
- mean: 229.915584
- median: 161.0
- p95: 616.0
- p99: 1217.0
### spread_raw_broker_points
- count: 717330
- min: 64.0
- max: 4000.0
- mean: 199.045398
- median: 160.0
- p95: 280.0
- p99: 360.0

## Limitations
- No timezone conversion was performed.
- Price basis remains unknown; OHLC values are not classified as BID, ASK or MID.
- Spread is retained in raw broker points; no price-unit conversion was performed.
- TickVolume is treated as tick count, not traded volume.
- Gap counts are measured within individual files; no market-session calendar is applied.
