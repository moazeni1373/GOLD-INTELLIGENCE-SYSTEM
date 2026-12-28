import argparse
import json
import logging
import sys
from pathlib import Path
from datetime import timezone

from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"

sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from gis.db import engine
from run_gold_pipeline import run_pipeline
from monitor_gold_api_source import run_monitor


SOURCE_ID = "34620ceb-a534-4724-93c8-4a720c00c013"
ADVISORY_LOCK_KEY = 73120261225

SCHEDULE_INTERVAL_MINUTES = 5

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("gis.scheduler")


def execute_scheduled_pipeline() -> dict:
    lock_connection = engine.connect()
    lock_acquired = False
    ingestion_run_id = None

    try:
        lock_acquired = bool(
            lock_connection.execute(
                text("SELECT pg_try_advisory_lock(:lock_key)"),
                {"lock_key": ADVISORY_LOCK_KEY},
            ).scalar_one()
        )

        if not lock_acquired:
            logger.warning("Another GIS pipeline process holds the database lock.")
            return {"status": "skipped", "reason": "PIPELINE_LOCKED"}

        with engine.begin() as connection:
            ingestion_run_id = connection.execute(
                text("""
                    INSERT INTO system.ingestion_runs (
                        source_id,
                        operation_type,
                        run_status,
                        started_at,
                        execution_metadata
                    )
                    VALUES (
                        :source_id,
                        'INCREMENTAL',
                        'RUNNING',
                        NOW(),
                        CAST(:metadata AS jsonb)
                    )
                    RETURNING ingestion_run_id
                """),
                {
                    "source_id": SOURCE_ID,
                    "metadata": json.dumps({
                        "execution_type": "APScheduler",
                        "scheduler_interval_seconds":
                            SCHEDULE_INTERVAL_MINUTES * 60,
                    }),
                },
            ).scalar_one()

        run_id = str(ingestion_run_id)
        logger.info("Started ingestion run %s", run_id)

        try:
            result = run_pipeline(ingestion_run_id=run_id)
            ingestion = result.get("ingestion") or {}
            validation = result.get("validation") or {}

            pipeline_status = result.get("pipeline_status")
            run_status = (
                "FAILED" if pipeline_status == "failed"
                else "COMPLETED"
            )

            records_received = (
                1 if ingestion.get("status") in {
                    "inserted", "duplicate_skipped"
                } else 0
            )
            records_inserted = (
                1 if ingestion.get("status") == "inserted" else 0
            )
            records_rejected = (
                1 if validation.get("quality_status") == "REJECTED" else 0
            )
            error_count = 1 if run_status == "FAILED" else 0

            metadata = {
                "execution_type": "APScheduler",
                "pipeline_result": result,
            }

            with engine.begin() as connection:
                connection.execute(
                    text("""
                        UPDATE system.ingestion_runs
                        SET
                            run_status = :run_status,
                            completed_at = NOW(),
                            records_received = :records_received,
                            records_inserted = :records_inserted,
                            records_rejected = :records_rejected,
                            error_count = :error_count,
                            error_summary = :error_summary,
                            execution_metadata = CAST(:metadata AS jsonb)
                        WHERE ingestion_run_id = :run_id
                    """),
                    {
                        "run_id": ingestion_run_id,
                        "run_status": run_status,
                        "records_received": records_received,
                        "records_inserted": records_inserted,
                        "records_rejected": records_rejected,
                        "error_count": error_count,
                        "error_summary": (
                            result.get("error")
                            if run_status == "FAILED" else None
                        ),
                        "metadata": json.dumps(metadata, default=str),
                    },
                )

            logger.info(
                "Ingestion run %s finished with status %s",
                run_id,
                run_status,
            )
            return {
                "status": run_status,
                "ingestion_run_id": run_id,
                "pipeline": result,
            }

        except Exception as exc:
            with engine.begin() as connection:
                connection.execute(
                    text("""
                        UPDATE system.ingestion_runs
                        SET
                            run_status = 'FAILED',
                            completed_at = NOW(),
                            error_count = 1,
                            error_summary = :error,
                            execution_metadata = CAST(:metadata AS jsonb)
                        WHERE ingestion_run_id = :run_id
                    """),
                    {
                        "run_id": ingestion_run_id,
                        "error": f"{type(exc).__name__}: {exc}",
                        "metadata": json.dumps({
                            "execution_type": "APScheduler",
                            "exception_type": type(exc).__name__,
                        }),
                    },
                )

            logger.exception("Pipeline execution failed")
            return {
                "status": "FAILED",
                "ingestion_run_id": run_id,
                "error": str(exc),
            }

    finally:
        if lock_acquired:
            try:
                lock_connection.execute(
                    text("SELECT pg_advisory_unlock(:lock_key)"),
                    {"lock_key": ADVISORY_LOCK_KEY},
                )
                lock_connection.commit()
            except Exception:
                logger.exception("Could not release PostgreSQL advisory lock")

        lock_connection.close()


def execute_source_health_monitor() -> dict:
    try:
        result = run_monitor()
        logger.info(
            "Source health check finished: %s (%s ms)",
            result["health_status"],
            result["response_time_ms"],
        )
        return {
            "status": "COMPLETED",
            **result,
        }

    except Exception as exc:
        logger.exception("Source health monitor execution failed")
        return {
            "status": "FAILED",
            "error_type": type(exc).__name__,
            "error": str(exc),
        }


def main():
    parser = argparse.ArgumentParser(description="GIS Pipeline Scheduler")
    parser.add_argument(
        "--run-once",
        action="store_true",
        help="Execute pipeline and source health monitor once.",
    )
    args = parser.parse_args()

    if args.run_once:
        pipeline_result = execute_scheduled_pipeline()
        monitor_result = execute_source_health_monitor()

        result = {
            "pipeline": pipeline_result,
            "source_health_monitor": monitor_result,
        }

        print(
            json.dumps(
                result,
                indent=2,
                ensure_ascii=False,
                default=str,
            )
        )

        if (
            pipeline_result.get("status") == "FAILED"
            or monitor_result.get("status") == "FAILED"
        ):
            sys.exit(1)
        return

    scheduler = BlockingScheduler(timezone=timezone.utc)

    scheduler.add_job(
        execute_scheduled_pipeline,
        trigger="interval",
        minutes=SCHEDULE_INTERVAL_MINUTES,
        id="gold_api_pipeline",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=60,
        replace_existing=True,
    )

    scheduler.add_job(
        execute_source_health_monitor,
        trigger="interval",
        minutes=SCHEDULE_INTERVAL_MINUTES,
        id="gold_api_source_health_monitor",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=60,
        replace_existing=True,
    )

    logger.info(
        "GIS Scheduler started. Pipeline and Source Health Monitor interval: %s minutes.",
        SCHEDULE_INTERVAL_MINUTES,
    )
    logger.info("First scheduled executions will occur after 5 minutes.")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("GIS Scheduler stopped.")


if __name__ == "__main__":
    main()
