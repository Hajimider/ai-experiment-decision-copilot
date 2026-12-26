"""FastAPI application factory, exception handlers, and optional static portal mount."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from experiment_copilot import __version__
from experiment_copilot.api.routes import router
from experiment_copilot.api.schemas import ErrorResponse
from experiment_copilot.config import (
    AppConfig,
    DomainValidationError,
    EvidenceVerificationError,
    NotFoundError,
    SnapshotConflictError,
    UpstreamUnavailableError,
)
from experiment_copilot.copilot.router import CopilotOrchestrator
from experiment_copilot.data.asos import load_asos_parquet
from experiment_copilot.data.demo import generate_demo_batch
from experiment_copilot.data.repository import (
    ExperimentRepository,
    InMemoryRepository,
    PostgresRepository,
)
from experiment_copilot.decision.service import DecisionService


def _build_default_repository(config: AppConfig) -> ExperimentRepository:
    if config.database_url:
        return PostgresRepository(config.database_url, data_source=f"postgres:{config.data_mode}")

    repo = InMemoryRepository(data_source=config.data_mode)
    if config.data_mode == "asos" and config.asos_parquet is not None:
        payload = load_asos_parquet(config.asos_parquet)
    else:
        payload = generate_demo_batch(seed=2026)
    repo.load_batch(payload.batch, payload.checkpoints, payload.plans)
    return repo


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    err = ErrorResponse(code=code, message=message, trace_id=f"err_{uuid.uuid4().hex[:12]}")
    return JSONResponse(status_code=status_code, content=err.model_dump())


def create_app(
    *,
    repo: ExperimentRepository | None = None,
    config: AppConfig | None = None,
    portal_dir: Path | None = None,
) -> FastAPI:
    """Create configured FastAPI application with strict error mapping and optional portal mount."""
    cfg = config or AppConfig.from_env()
    active_repo = repo or _build_default_repository(cfg)
    service = DecisionService(active_repo)
    copilot = CopilotOrchestrator(service, active_repo, cfg)

    app = FastAPI(
        title="AI Experiment Decision Copilot",
        version=__version__,
        description=(
            "Deterministic A/B experimentation diagnostic engine, pre-experiment power designer, "
            "and evidence-verified AI launch decision copilot."
        ),
    )

    app.state.config = cfg
    app.state.repo = active_repo
    app.state.service = service
    app.state.copilot = copilot

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(NotFoundError)
    async def handle_not_found(_request: Request, exc: NotFoundError) -> JSONResponse:
        return _error_response(404, exc.code, exc.message)

    @app.exception_handler(SnapshotConflictError)
    async def handle_conflict(_request: Request, exc: SnapshotConflictError) -> JSONResponse:
        return _error_response(409, exc.code, exc.message)

    @app.exception_handler(DomainValidationError)
    async def handle_domain_validation(
        _request: Request, exc: DomainValidationError
    ) -> JSONResponse:
        return _error_response(422, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = "; ".join(
            f"{'.'.join(str(x) for x in err.get('loc', ()))}: {err.get('msg', '')}"
            for err in exc.errors()
        )
        return _error_response(422, "VALIDATION_ERROR", details)

    @app.exception_handler(EvidenceVerificationError)
    async def handle_evidence_error(
        _request: Request, exc: EvidenceVerificationError
    ) -> JSONResponse:
        return _error_response(502, exc.code, exc.message)

    @app.exception_handler(UpstreamUnavailableError)
    async def handle_upstream_error(
        _request: Request, exc: UpstreamUnavailableError
    ) -> JSONResponse:
        return _error_response(503, exc.code, exc.message)

    app.include_router(router)

    # Mount static portal at / if portal/index.html exists (API routes registered first take precedence)
    static_root = portal_dir or cfg.portal_dir
    if static_root.exists() and (static_root / "index.html").is_file():
        app.mount("/", StaticFiles(directory=str(static_root), html=True), name="portal")

    return app


app = create_app()
