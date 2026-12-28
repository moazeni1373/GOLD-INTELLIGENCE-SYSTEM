$ErrorActionPreference = 'Stop'
Set-Location 'C:\Ebrahim-AI-Agent\GOLD-INTELLIGENCE-SYSTEM'
$env:PYTHONPATH = Join-Path (Get-Location).Path 'src'

$directory = 'src\gis\services\evidence'
New-Item -ItemType Directory -Force -Path $directory | Out-Null
$path = Join-Path $directory 'gold_intelligence_ingestion.py'

$content = @'
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping

from sqlalchemy import text
from sqlalchemy.engine import Engine

from gis.db import engine as default_engine


@dataclass(frozen=True, slots=True)
class GoldDataSource:
    provider_name: str
    dataset_name: str
    source_type: str
    access_method: str
    license_status: str
    website_url: str | None = None
    reliability_score: float | None = None


@dataclass(frozen=True, slots=True)
class EvidenceIngestionResult:
    source_id: uuid.UUID
    evidence_id: uuid.UUID | None
    content_hash: str
    inserted: bool


class GoldIntelligenceIngestionService:
    """Stores sourced gold-market observations in the shared evidence registry."""

    def __init__(self, db_engine: Engine | None = None) -> None:
        self.engine = db_engine or default_engine

    @staticmethod
    def _aware(value: datetime | None, field_name: str) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{field_name} must be timezone-aware.")
        return value

    @staticmethod
    def _json_default(value: Any) -> str:
        if isinstance(value, (datetime,)):
            return value.isoformat()
        if isinstance(value, uuid.UUID):
            return str(value)
        return str(value)

    @classmethod
    def _canonical_json(cls, value: Mapping[str, Any]) -> str:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            default=cls._json_default,
        )

    def register_source(self, source: GoldDataSource) -> uuid.UUID:
        allowed_source_types = {"OFFICIAL", "GOVERNMENT", "COMMERCIAL", "NEWS", "RESEARCH", "MANUAL", "OTHER"}
        allowed_access_methods = {"REST_API", "WEBSOCKET", "FILE", "WEB", "MANUAL", "OTHER"}
        allowed_licenses = {"FREE_PUBLIC", "FREE_API_KEY", "FREEMIUM", "PAID_LICENSE", "MANUAL_IMPORT", "UNVERIFIED"}

        if not source.provider_name.strip() or not source.dataset_name.strip():
            raise ValueError("provider_name and dataset_name are required.")
        if source.source_type not in allowed_source_types:
            raise ValueError(f"Unsupported source_type: {source.source_type}")
        if source.access_method not in allowed_access_methods:
            raise ValueError(f"Unsupported access_method: {source.access_method}")
        if source.license_status not in allowed_licenses:
            raise ValueError(f"Unsupported license_status: {source.license_status}")
        if source.reliability_score is not None and not 0 <= source.reliability_score <= 100:
            raise ValueError("reliability_score must be between 0 and 100.")

        source_id = uuid.uuid4()
        with self.engine.begin() as connection:
            row = connection.execute(
                text("""
                    INSERT INTO evidence.sources (
                        source_id, provider_name, dataset_name, source_type,
                        access_method, reliability_score, license_status,
                        website_url, is_active, created_at, updated_at
                    ) VALUES (
                        :source_id, :provider_name, :dataset_name, :source_type,
                        :access_method, :reliability_score, :license_status,
                        :website_url, TRUE, now(), now()
                    )
                    ON CONFLICT (provider_name, dataset_name)
                    DO UPDATE SET
                        website_url = COALESCE(EXCLUDED.website_url, evidence.sources.website_url),
                        updated_at = now()
                    RETURNING source_id
                """),
                {
                    "source_id": source_id,
                    "provider_name": source.provider_name.strip(),
                    "dataset_name": source.dataset_name.strip(),
                    "source_type": source.source_type,
                    "access_method": source.access_method,
                    "reliability_score": source.reliability_score,
                    "license_status": source.license_status,
                    "website_url": source.website_url,
                },
            ).scalar_one()
        return row

    def ingest_observation(
        self,
        *,
        source_id: uuid.UUID,
        title: str,
        payload: Mapping[str, Any],
        description: str | None = None,
        original_uri: str | None = None,
        published_at: datetime | None = None,
        observed_at: datetime | None = None,
        language_code: str | None = None,
        evidence_type: str = "API_DATA",
    ) -> EvidenceIngestionResult:
        if not title.strip():
            raise ValueError("title is required.")
        if evidence_type not in {"DOCUMENT", "ARTICLE", "REPORT", "IMAGE", "API_DATA", "MANUAL_NOTE", "OTHER"}:
            raise ValueError(f"Unsupported evidence_type: {evidence_type}")

        published_at = self._aware(published_at, "published_at")
        observed_at = self._aware(observed_at, "observed_at")
        canonical_payload = self._canonical_json(payload)
        content_hash = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()
        evidence_id = uuid.uuid4()

        with self.engine.begin() as connection:
            active_source = connection.execute(
                text("""
                    SELECT source_id FROM evidence.sources
                    WHERE source_id = :source_id AND is_active = TRUE
                """),
                {"source_id": source_id},
            ).scalar_one_or_none()
            if active_source is None:
                raise ValueError("Source does not exist or is not active.")

            lock_key = f"gold-evidence:{source_id}:{content_hash}"
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                {"key": lock_key},
            )

            existing_id = connection.execute(
                text("""
                    SELECT evidence_id
                    FROM evidence.evidence_items
                    WHERE source_id = :source_id AND content_hash = :content_hash
                    ORDER BY ingested_at DESC
                    LIMIT 1
                """),
                {"source_id": source_id, "content_hash": content_hash},
            ).scalar_one_or_none()

            if existing_id is not None:
                return EvidenceIngestionResult(
                    source_id=source_id,
                    evidence_id=existing_id,
                    content_hash=content_hash,
                    inserted=False,
                )

            connection.execute(
                text("""
                    INSERT INTO evidence.evidence_items (
                        evidence_id, source_id, evidence_type, title,
                        description, original_uri, content_hash,
                        published_at, observed_at, ingested_at,
                        language_code, metadata, created_at
                    ) VALUES (
                        :evidence_id, :source_id, :evidence_type, :title,
                        :description, :original_uri, :content_hash,
                        :published_at, :observed_at, :ingested_at,
                        :language_code, CAST(:metadata AS jsonb), :created_at
                    )
                """),
                {
                    "evidence_id": evidence_id,
                    "source_id": source_id,
                    "evidence_type": evidence_type,
                    "title": title.strip(),
                    "description": description,
                    "original_uri": original_uri,
                    "content_hash": content_hash,
                    "published_at": published_at,
                    "observed_at": observed_at,
                    "ingested_at": datetime.now(timezone.utc),
                    "language_code": language_code,
                    "metadata": canonical_payload,
                    "created_at": datetime.now(timezone.utc),
                },
            )

        return EvidenceIngestionResult(
            source_id=source_id,
            evidence_id=evidence_id,
            content_hash=content_hash,
            inserted=True,
        )
'@

Set-Content -Path $path -Value $content -Encoding UTF8
python -m compileall -q $path
if ($LASTEXITCODE -ne 0) { throw 'Gold ingestion service compilation failed.' }

Write-Host "Created: $path" -ForegroundColor Green
Write-Host 'Compilation: PASS' -ForegroundColor Green
