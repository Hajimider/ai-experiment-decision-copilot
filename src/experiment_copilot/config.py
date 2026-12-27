"""Configuration loading, validation, and shared domain error hierarchy."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class CopilotError(Exception):
    """Base error with machine-readable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class NotFoundError(CopilotError):
    """Requested resource does not exist (HTTP 404)."""

    def __init__(self, message: str, code: str = "NOT_FOUND") -> None:
        super().__init__(code=code, message=message)


class SnapshotConflictError(CopilotError):
    """Snapshot, batch, or plan ownership conflict (HTTP 409)."""

    def __init__(self, message: str, code: str = "SNAPSHOT_CONFLICT") -> None:
        super().__init__(code=code, message=message)


class DomainValidationError(CopilotError):
    """Invalid input parameter or data contract violation (HTTP 422)."""

    def __init__(self, message: str, code: str = "VALIDATION_ERROR") -> None:
        super().__init__(code=code, message=message)


class EvidenceVerificationError(CopilotError):
    """Evidence chain missing, inconsistent, wrong unit, or tampered (HTTP 502)."""

    def __init__(self, message: str, code: str = "EVIDENCE_VERIFICATION_FAILED") -> None:
        super().__init__(code=code, message=message)


class UpstreamUnavailableError(CopilotError):
    """External LLM or database dependency unavailable (HTTP 503)."""

    def __init__(self, message: str, code: str = "UPSTREAM_UNAVAILABLE") -> None:
        super().__init__(code=code, message=message)


def project_root() -> Path:
    """Resolve repository root relative to this package file."""
    return Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class AppConfig:
    """Runtime configuration derived strictly from environment variables and relative defaults."""

    data_mode: str = "demo"
    database_url: str | None = None
    asos_parquet: Path | None = None
    ai_api_key: str | None = None
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-4o-mini"
    plans_path: Path = field(default_factory=lambda: project_root() / "config" / "plans.yaml")
    output_dir: Path = field(default_factory=lambda: project_root() / "outputs")
    sql_dir: Path = field(default_factory=lambda: project_root() / "sql")
    eval_dir: Path = field(default_factory=lambda: project_root() / "eval")
    portal_dir: Path = field(default_factory=lambda: project_root() / "portal")

    def validate(self) -> None:
        if self.data_mode not in {"demo", "asos"}:
            raise DomainValidationError(
                f"DATA_MODE must be 'demo' or 'asos', got {self.data_mode!r}."
            )
        if self.data_mode == "asos" and self.asos_parquet is None:
            raise DomainValidationError(
                "DATA_MODE='asos' requires ASOS_PARQUET environment variable or --parquet path."
            )

    @classmethod
    def from_env(cls) -> AppConfig:
        root = project_root()
        try:
            from dotenv import load_dotenv

            load_dotenv(dotenv_path=root / ".env", override=False)
        except ImportError:
            pass
        data_mode = os.getenv("DATA_MODE", "demo").strip().lower() or "demo"
        db_url = os.getenv("DATABASE_URL", "").strip() or None
        parquet_raw = os.getenv("ASOS_PARQUET", "").strip()
        asos_parquet = Path(parquet_raw) if parquet_raw else None
        ai_api_key = os.getenv("AI_API_KEY", "").strip() or None
        ai_base_url = os.getenv("AI_BASE_URL", "https://api.openai.com/v1").strip()
        ai_model = os.getenv("AI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"

        plans_raw = os.getenv("PLANS_PATH", "").strip()
        plans_path = Path(plans_raw) if plans_raw else root / "config" / "plans.yaml"
        if not plans_path.is_absolute():
            plans_path = root / plans_path

        out_raw = os.getenv("OUTPUT_DIR", "").strip()
        output_dir = Path(out_raw) if out_raw else root / "outputs"
        if not output_dir.is_absolute():
            output_dir = root / output_dir

        return cls(
            data_mode=data_mode,
            database_url=db_url,
            asos_parquet=asos_parquet,
            ai_api_key=ai_api_key,
            ai_base_url=ai_base_url,
            ai_model=ai_model,
            plans_path=plans_path,
            output_dir=output_dir,
            sql_dir=root / "sql",
            eval_dir=root / "eval",
            portal_dir=root / "portal",
        )


def load_plans_config(path: Path | None = None) -> dict[str, Any]:
    """Load and minimally validate config/plans.yaml."""
    target = path or (project_root() / "config" / "plans.yaml")
    if not target.exists():
        raise NotFoundError(f"Plans configuration file not found: {target.name}")
    with target.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict) or "defaults" not in data or "metrics" not in data:
        raise DomainValidationError("Invalid plans.yaml structure: missing 'defaults' or 'metrics'.")
    return data
