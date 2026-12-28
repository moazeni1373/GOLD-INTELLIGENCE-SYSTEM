import json
import sys
from pathlib import Path
from uuid import UUID

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"

sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from ingest_gold_api_price import ingest_price
from gis.services.calendar.calendar_gate import check_ingestion_gate
from gis.services.validation.price_observation import (
    validate_price_observation,
)

PROVIDER_NAME = "Gold-API"
DATASET_NAME = "XAU Spot Price"
CALENDAR_CODE = "XAUUSD_SPOT"


def run_pipeline(ingestion_run_id: str | None = None) -> dict:
    if ingestion_run_id is not None:
        try:
            UUID(ingestion_run_id)
        except ValueError as exc:
            raise ValueError("Invalid ingestion_run_id UUID.") from exc

    gate = check_ingestion_gate(
        provider_name=PROVIDER_NAME,
        dataset_name=DATASET_NAME,
        calendar_code=CALENDAR_CODE,
    )

    if gate["decision"] != "ALLOW":
        return {
            "pipeline_status": "blocked",
            "ingestion_run_id": ingestion_run_id,
            "gate": gate,
            "ingestion": None,
            "validation": None,
        }

    ingestion = ingest_price(
        timeout_seconds=gate["request_timeout_seconds"],
        ingestion_run_id=ingestion_run_id,
    )

    observation_id = ingestion["observation_id"]
    validation = None

    if (
        ingestion["status"] == "inserted"
        or ingestion["quality_status"] == "PENDING"
    ):
        validation = validate_price_observation(
            observation_id,
            ingestion_run_id=ingestion_run_id,
        )

    return {
        "pipeline_status": "completed",
        "ingestion_run_id": ingestion_run_id,
        "gate": gate,
        "ingestion": ingestion,
        "validation": validation,
    }


if __name__ == "__main__":
    try:
        result = run_pipeline()
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except Exception as exc:
        print(
            json.dumps(
                {
                    "pipeline_status": "failed",
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        sys.exit(1)
