GIS Gold-API ingestion (first controlled ingestion)

Copy scripts/ingest_gold_api_price.py into the project's scripts folder.
Run from the project root with the project's .venv active:

    python .\scripts\ingest_gold_api_price.py

The script fetches XAU from Gold-API, validates symbol/currency/price/timestamp,
resolves the existing active XAUUSD SPOT instrument and Gold-API source by
database metadata, then inserts a REFERENCE price observation with the raw
provider payload. Duplicate provider timestamps are skipped.

New observations start with quality_status=PENDING. The script does not
represent the indicative provider price as a trade, bid/ask quote, or candle.
