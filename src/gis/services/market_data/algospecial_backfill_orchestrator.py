from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date, timedelta, datetime, timezone
from pathlib import Path

from gis.services.market_data.algospecial_archive_auditor import (
    AlgoSpecialArchiveAuditor,
)
from gis.services.market_data.algospecial_batch_downloader import (
    AlgoSpecialBatchDownloader,
)


@dataclass(frozen=True, slots=True)
class BackfillOrchestrationResult:
    start_date: str
    end_date: str
    total_batches: int
    completed_batches: int
    skipped_batches: int
    failed_batches: int
    downloaded_days: int
    skipped_days: int
    no_data_days: int
    failed_days: int
    state_file: str
    stopped_reason: str | None


class AlgoSpecialBackfillOrchestrator:
    def __init__(
        self,
        archive_root: str | Path = "data/raw/algospecial",
        project_root: str | Path | None = None,
        max_days_per_batch: int = 31,
        request_delay_seconds: float = 2.0,
        timeout: int = 60,
        retries: int = 2,
    ) -> None:
        if max_days_per_batch < 1:
            raise ValueError("max_days_per_batch must be at least 1")
        if request_delay_seconds < 0:
            raise ValueError("request_delay_seconds cannot be negative")

        self.archive_root = Path(archive_root)
        self.project_root = Path(project_root) if project_root else Path.cwd()
        self.max_days_per_batch = max_days_per_batch
        self.request_delay_seconds = request_delay_seconds
        self.timeout = timeout
        self.retries = retries

        self.state_file = (
            self.archive_root.parent
            / "reports"
            / "algospecial_backfill_orchestrator.json"
        )

    @staticmethod
    def build_windows(
        start_date: str,
        end_date: str,
        max_days: int = 31,
    ) -> list[tuple[str, str]]:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)

        if end < start:
            raise ValueError("end_date must be on or after start_date")
        if max_days < 1:
            raise ValueError("max_days must be at least 1")

        windows = []
        current = start

        while current <= end:
            window_end = min(
                current + timedelta(days=max_days - 1),
                end,
            )
            windows.append((current.isoformat(), window_end.isoformat()))
            current = window_end + timedelta(days=1)

        return windows

    def _save_state(self, state: dict) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        state["updated_at_utc"] = datetime.now(timezone.utc).isoformat()

        temporary = self.state_file.with_name(
            self.state_file.name + ".tmp"
        )
        temporary.write_text(
            json.dumps(state, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        temporary.replace(self.state_file)

    def run(
        self,
        start_date: str,
        end_date: str,
        timeframe: str = "M1",
        symbol: str = "XAUUSD",
    ) -> BackfillOrchestrationResult:
        windows = self.build_windows(
            start_date,
            end_date,
            self.max_days_per_batch,
        )

        if self.state_file.exists():
            try:
                state = json.loads(
                    self.state_file.read_text(encoding="utf-8")
                )
            except (OSError, ValueError):
                raise RuntimeError(
                    "Existing orchestrator state is unreadable; "
                    "preserve it and inspect before restarting."
                )

            if (
                state.get("start_date") != start_date
                or state.get("end_date") != end_date
                or state.get("timeframe") != timeframe
                or state.get("symbol") != symbol
                or state.get("max_days_per_batch") != self.max_days_per_batch
            ):
                raise ValueError(
                    "Existing state belongs to a different backfill plan. "
                    "Do not overwrite it."
                )
        else:
            state = {
                "provider": "AlgoSpecial",
                "symbol": symbol,
                "timeframe": timeframe,
                "start_date": start_date,
                "end_date": end_date,
                "max_days_per_batch": self.max_days_per_batch,
                "status": "RUNNING",
                "batches": {},
            }
            self._save_state(state)

        batch_downloader = AlgoSpecialBatchDownloader(
            archive_root=self.archive_root,
            timeout=self.timeout,
            retries=self.retries,
            request_delay_seconds=self.request_delay_seconds,
            max_days_per_run=self.max_days_per_batch,
        )

        downloaded_total = 0
        skipped_total = 0
        no_data_total = 0
        failed_days_total = 0
        completed_batches = 0
        skipped_batches = 0
        failed_batches = 0
        stopped_reason = None

        # Check existing archive integrity before continuing.
        audit = AlgoSpecialArchiveAuditor(
            archive_root=self.archive_root,
            project_root=self.project_root,
        ).audit()

        if audit.invalid_archives or audit.orphan_raw_files:
            raise RuntimeError(
                "Archive integrity check failed before backfill: "
                f"invalid={audit.invalid_archives}, "
                f"orphans={audit.orphan_raw_files}"
            )

        for index, (window_start, window_end) in enumerate(windows, start=1):
            key = f"{window_start}__{window_end}"
            previous = state["batches"].get(key, {})

            if previous.get("status") == "COMPLETED":
                skipped_batches += 1
                completed_batches += 1
                print(
                    f"[{index}/{len(windows)}] "
                    f"ALREADY COMPLETED: {window_start} -> {window_end}"
                )
                continue

            print(
                f"\n[{index}/{len(windows)}] "
                f"RUNNING: {window_start} -> {window_end}",
                flush=True,
            )

            state["status"] = "RUNNING"
            state["current_batch"] = key
            state["batches"][key] = {
                "status": "RUNNING",
                "start_date": window_start,
                "end_date": window_end,
            }
            self._save_state(state)

            try:
                result = batch_downloader.download_range(
                    start_date=window_start,
                    end_date=window_end,
                    timeframe=timeframe,
                    symbol=symbol,
                )

                batch_data = asdict(result)
                downloaded_total += result.downloaded_days
                skipped_total += result.skipped_days
                no_data_total += result.no_data_days
                failed_days_total += result.failed_days

                audit = AlgoSpecialArchiveAuditor(
                    archive_root=self.archive_root,
                    project_root=self.project_root,
                ).audit()

                if audit.invalid_archives or audit.orphan_raw_files:
                    raise RuntimeError(
                        "Archive integrity check failed after batch: "
                        f"invalid={audit.invalid_archives}, "
                        f"orphans={audit.orphan_raw_files}"
                    )

                if result.failed_days:
                    failed_batches += 1
                    state["batches"][key] = {
                        "status": "FAILED",
                        "result": batch_data,
                        "reason": "One or more days failed.",
                    }
                    stopped_reason = (
                        f"Batch {key} has {result.failed_days} failed days."
                    )
                    state["status"] = "PAUSED"
                    self._save_state(state)
                    print(stopped_reason)
                    break

                completed_batches += 1
                state["batches"][key] = {
                    "status": "COMPLETED",
                    "result": batch_data,
                    "archive_audit": {
                        "valid_archives": audit.valid_archives,
                        "invalid_archives": audit.invalid_archives,
                        "orphan_raw_files": audit.orphan_raw_files,
                    },
                }
                self._save_state(state)

                print(
                    f"COMPLETED | downloaded={result.downloaded_days} "
                    f"skipped={result.skipped_days} "
                    f"no_data={result.no_data_days} "
                    f"failed={result.failed_days}",
                    flush=True,
                )

            except Exception as exc:
                failed_batches += 1
                stopped_reason = f"{type(exc).__name__}: {exc}"
                state["batches"][key] = {
                    "status": "FAILED",
                    "error": stopped_reason,
                }
                state["status"] = "PAUSED"
                self._save_state(state)
                print(f"STOPPED: {stopped_reason}")
                break

        if stopped_reason is None:
            state["status"] = "COMPLETED"
            state.pop("current_batch", None)
            self._save_state(state)

        return BackfillOrchestrationResult(
            start_date=start_date,
            end_date=end_date,
            total_batches=len(windows),
            completed_batches=completed_batches,
            skipped_batches=skipped_batches,
            failed_batches=failed_batches,
            downloaded_days=downloaded_total,
            skipped_days=skipped_total,
            no_data_days=no_data_total,
            failed_days=failed_days_total,
            state_file=str(self.state_file),
            stopped_reason=stopped_reason,
        )
