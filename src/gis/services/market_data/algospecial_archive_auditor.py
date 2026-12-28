from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ArchiveIssue:
    code: str
    message: str
    file_path: str


@dataclass
class ArchiveFileResult:
    manifest_path: str
    raw_path: str | None = None
    quality_path: str | None = None
    status: str = "INVALID"
    record_count: int = 0
    issues: list[ArchiveIssue] = field(default_factory=list)


@dataclass
class ArchiveAuditReport:
    archive_root: str
    scanned_manifests: int
    valid_archives: int
    invalid_archives: int
    orphan_raw_files: int
    results: list[ArchiveFileResult]
    issues: list[ArchiveIssue]

    @property
    def is_valid(self) -> bool:
        return self.invalid_archives == 0 and self.orphan_raw_files == 0


class AlgoSpecialArchiveAuditor:
    """Read-only integrity auditor for AlgoSpecial daily archives."""

    def __init__(
        self,
        archive_root: str | Path,
        project_root: str | Path | None = None,
    ) -> None:
        self.archive_root = Path(archive_root).resolve()
        self.project_root = (
            Path(project_root).resolve()
            if project_root is not None
            else Path.cwd().resolve()
        )

    @staticmethod
    def _read_json(path: Path) -> Any:
        with path.open("r", encoding="utf-8-sig") as file:
            return json.load(file)

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _inside(path: Path, parent: Path) -> bool:
        try:
            path.resolve().relative_to(parent.resolve())
            return True
        except ValueError:
            return False

    def _resolve_declared_raw_path(self, value: str) -> Path:
        normalized = value.replace("\\", os.sep).replace("/", os.sep)
        candidate = Path(normalized)

        if not candidate.is_absolute():
            candidate = self.project_root / candidate

        return candidate.resolve()

    @staticmethod
    def _add_issue(
        result: ArchiveFileResult,
        code: str,
        message: str,
        path: Path | str,
    ) -> None:
        result.issues.append(
            ArchiveIssue(code, message, str(path))
        )

    def _audit_manifest(
        self,
        manifest_path: Path,
    ) -> ArchiveFileResult:

        result = ArchiveFileResult(
            manifest_path=str(manifest_path)
        )

        raw_stem = manifest_path.name.removesuffix(
            ".manifest.json"
        )
        raw_path = manifest_path.with_name(raw_stem + ".json")
        quality_path = manifest_path.with_name(
            raw_stem + ".quality.json"
        )

        result.raw_path = str(raw_path)
        result.quality_path = str(quality_path)

        try:
            manifest = self._read_json(manifest_path)
        except Exception as exc:
            self._add_issue(
                result,
                "MANIFEST_READ_ERROR",
                f"Cannot read manifest JSON: {exc}",
                manifest_path,
            )
            return result

        if not isinstance(manifest, dict):
            self._add_issue(
                result,
                "MANIFEST_INVALID",
                "Manifest root must be a JSON object.",
                manifest_path,
            )
            return result

        if manifest.get("provider") != "AlgoSpecial":
            self._add_issue(
                result,
                "PROVIDER_MISMATCH",
                "Manifest provider is not AlgoSpecial.",
                manifest_path,
            )

        for key, code in (
            ("symbol", "SYMBOL_MISSING"),
            ("timeframe", "TIMEFRAME_MISSING"),
            ("requested_date", "REQUESTED_DATE_MISSING"),
        ):
            if not manifest.get(key):
                self._add_issue(
                    result,
                    code,
                    f"Manifest {key} is missing.",
                    manifest_path,
                )

        declared_hash = manifest.get("sha256")

        if (
            not isinstance(declared_hash, str)
            or len(declared_hash) != 64
        ):
            self._add_issue(
                result,
                "SHA256_INVALID",
                "Manifest SHA-256 is missing or malformed.",
                manifest_path,
            )

        declared_raw = manifest.get("raw_file")

        if not isinstance(declared_raw, str) or not declared_raw.strip():
            self._add_issue(
                result,
                "RAW_PATH_MISSING",
                "Manifest raw_file is missing.",
                manifest_path,
            )
        else:
            try:
                declared_path = self._resolve_declared_raw_path(
                    declared_raw
                )

                if not self._inside(
                    declared_path,
                    self.archive_root,
                ):
                    self._add_issue(
                        result,
                        "RAW_PATH_OUTSIDE_ARCHIVE",
                        "Declared raw_file resolves outside archive root.",
                        declared_path,
                    )
                elif declared_path != raw_path.resolve():
                    self._add_issue(
                        result,
                        "RAW_PATH_MISMATCH",
                        "Declared raw_file does not match expected raw file.",
                        declared_path,
                    )
            except Exception as exc:
                self._add_issue(
                    result,
                    "RAW_PATH_INVALID",
                    f"Cannot resolve declared raw_file: {exc}",
                    manifest_path,
                )

        if not raw_path.is_file():
            self._add_issue(
                result,
                "RAW_FILE_MISSING",
                "Raw JSON file is missing.",
                raw_path,
            )
        else:
            try:
                actual_hash = self._sha256(raw_path)

                if (
                    isinstance(declared_hash, str)
                    and actual_hash.lower() != declared_hash.lower()
                ):
                    self._add_issue(
                        result,
                        "SHA256_MISMATCH",
                        "Raw file SHA-256 does not match manifest.",
                        raw_path,
                    )

                if raw_stem.lower() != actual_hash.lower():
                    self._add_issue(
                        result,
                        "FILENAME_HASH_MISMATCH",
                        "Raw filename does not match calculated SHA-256.",
                        raw_path,
                    )

                payload = self._read_json(raw_path)

                if not isinstance(payload, dict):
                    self._add_issue(
                        result,
                        "RAW_PAYLOAD_INVALID",
                        "Raw JSON root must be an object.",
                        raw_path,
                    )
                else:
                    records = payload.get("data")

                    if not isinstance(records, list):
                        self._add_issue(
                            result,
                            "RAW_DATA_INVALID",
                            "Raw JSON must contain a data array.",
                            raw_path,
                        )
                    else:
                        result.record_count = len(records)

                        received_rows = manifest.get("received_rows")

                        if (
                            not isinstance(received_rows, int)
                            or isinstance(received_rows, bool)
                            or received_rows != len(records)
                        ):
                            self._add_issue(
                                result,
                                "RECORD_COUNT_MISMATCH",
                                "Manifest received_rows does not match raw data count.",
                                raw_path,
                            )

                        declared_rows = manifest.get(
                            "provider_declared_rows"
                        )

                        if (
                            isinstance(declared_rows, int)
                            and not isinstance(declared_rows, bool)
                            and declared_rows != len(records)
                        ):
                            self._add_issue(
                                result,
                                "PROVIDER_ROW_COUNT_MISMATCH",
                                "Provider row count does not match raw data count.",
                                raw_path,
                            )

            except Exception as exc:
                self._add_issue(
                    result,
                    "RAW_READ_ERROR",
                    f"Cannot validate raw JSON: {exc}",
                    raw_path,
                )

        if not quality_path.is_file():
            self._add_issue(
                result,
                "QUALITY_FILE_MISSING",
                "Quality report is missing.",
                quality_path,
            )
        else:
            try:
                quality = self._read_json(quality_path)

                if not isinstance(quality, dict):
                    self._add_issue(
                        result,
                        "QUALITY_INVALID",
                        "Quality report root must be an object.",
                        quality_path,
                    )
                else:
                    quality_count = quality.get("record_count")

                    if (
                        not isinstance(quality_count, int)
                        or isinstance(quality_count, bool)
                        or quality_count != result.record_count
                    ):
                        self._add_issue(
                            result,
                            "QUALITY_COUNT_MISMATCH",
                            "Quality record_count does not match raw data count.",
                            quality_path,
                        )

                    if quality.get("timeframe") != manifest.get(
                        "timeframe"
                    ):
                        self._add_issue(
                            result,
                            "QUALITY_TIMEFRAME_MISMATCH",
                            "Quality timeframe does not match manifest.",
                            quality_path,
                        )

            except Exception as exc:
                self._add_issue(
                    result,
                    "QUALITY_READ_ERROR",
                    f"Cannot read quality report: {exc}",
                    quality_path,
                )

        result.status = "VALID" if not result.issues else "INVALID"
        return result

    def audit(self) -> ArchiveAuditReport:
        if not self.archive_root.exists():
            raise FileNotFoundError(
                f"Archive root does not exist: {self.archive_root}"
            )

        if not self.archive_root.is_dir():
            raise NotADirectoryError(str(self.archive_root))

        manifests = sorted(
            self.archive_root.rglob("*.manifest.json"),
            key=lambda path: str(path).lower(),
        )

        results = [
            self._audit_manifest(path)
            for path in manifests
        ]

        raw_files = {
            path.resolve()
            for path in self.archive_root.rglob("*.json")
            if "_batch_runs" not in path.relative_to(
                self.archive_root
            ).parts
            and not path.name.endswith(".manifest.json")
            and not path.name.endswith(".quality.json")
        }

        referenced_raw = {
            Path(result.raw_path).resolve()
            for result in results
            if result.raw_path is not None
        }

        orphan_paths = sorted(
            raw_files - referenced_raw,
            key=lambda path: str(path).lower(),
        )

        global_issues = [
            ArchiveIssue(
                "ORPHAN_RAW_FILE",
                "Raw JSON file has no matching manifest.",
                str(path),
            )
            for path in orphan_paths
        ]

        all_issues = [
            issue
            for result in results
            for issue in result.issues
        ] + global_issues

        valid_count = sum(
            result.status == "VALID"
            for result in results
        )

        return ArchiveAuditReport(
            archive_root=str(self.archive_root),
            scanned_manifests=len(manifests),
            valid_archives=valid_count,
            invalid_archives=len(results) - valid_count,
            orphan_raw_files=len(orphan_paths),
            results=results,
            issues=all_issues,
        )


def format_audit_report(report: ArchiveAuditReport) -> str:
    lines = [
        "ALGOSPECIAL ARCHIVE INTEGRITY REPORT",
        "=" * 40,
        f"Archive root      : {report.archive_root}",
        f"Manifests scanned : {report.scanned_manifests}",
        f"Valid archives    : {report.valid_archives}",
        f"Invalid archives  : {report.invalid_archives}",
        f"Orphan raw files  : {report.orphan_raw_files}",
        f"Overall status    : {'VALID' if report.is_valid else 'ISSUES FOUND'}",
        "",
    ]

    for result in report.results:
        lines.append(
            f"[{result.status}] "
            f"{Path(result.manifest_path).name} "
            f"(records={result.record_count})"
        )

        for issue in result.issues:
            lines.append(
                f"  - {issue.code}: {issue.message}"
            )

    if report.issues:
        lines.extend(["", "ALL ISSUES"])

        for issue in report.issues:
            lines.append(
                f"- {issue.code}: {issue.message} [{issue.file_path}]"
            )

    return "\n".join(lines)
