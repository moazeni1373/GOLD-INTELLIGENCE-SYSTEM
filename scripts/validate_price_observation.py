import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIR))

from sqlalchemy import text
from gis.db import engine
from gis.services.validation.price_observation import (
    validate_price_observation,
)


def main():
    parser = argparse.ArgumentParser(
        description="Validate a GIS price observation."
    )
    parser.add_argument(
        "--observation-id",
        help="UUID of the observation to validate.",
    )
    args = parser.parse_args()

    observation_id = args.observation_id

    if not observation_id:
        with engine.connect() as connection:
            row = connection.execute(
                text("""
                    SELECT observation_id
                    FROM market.price_observations
                    WHERE quality_status = 'PENDING'
                    ORDER BY received_at DESC
                    LIMIT 1
                """)
            ).first()

        if row is None:
            raise SystemExit("No PENDING price observation found.")

        observation_id = str(row[0])

    result = validate_price_observation(observation_id)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
