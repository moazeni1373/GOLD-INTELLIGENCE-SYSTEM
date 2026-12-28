import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "src"))

from sqlalchemy import text
from gis.db import engine

query = text("""
SELECT
    p.observation_id,
    i.symbol AS instrument_symbol,
    i.name AS instrument_name,
    p.observed_price,
    p.currency_code,
    p.price_basis,
    p.provider_updated_at,
    p.received_at,
    p.quality_status,
    s.source_id,
    s.provider_name,
    s.dataset_name
FROM market.price_observations AS p
JOIN market.instruments AS i
  ON i.instrument_id = p.instrument_id
JOIN evidence.sources AS s
  ON s.source_id = p.source_id
WHERE (
    CAST(:instrument_symbol AS varchar(50)) IS NULL
    OR i.symbol = CAST(:instrument_symbol AS varchar(50))
)
AND (
    CAST(:start_time AS timestamptz) IS NULL
    OR p.provider_updated_at >= CAST(:start_time AS timestamptz)
)
AND (
    CAST(:end_time AS timestamptz) IS NULL
    OR p.provider_updated_at < CAST(:end_time AS timestamptz)
)
ORDER BY p.provider_updated_at DESC, p.received_at DESC
LIMIT :limit OFFSET :offset
""")

try:
    with engine.connect() as connection:
        rows = connection.execute(query, {
            "instrument_symbol": "XAUUSD",
            "start_time": None,
            "end_time": None,
            "limit": 100,
            "offset": 0
        }).mappings().all()

    print("FINAL_QUERY_TEST_SUCCESS")
    print("Rows:", len(rows))
    for row in rows:
        print(dict(row))

except Exception:
    print("FINAL_QUERY_TEST_FAILED")
    traceback.print_exc()
