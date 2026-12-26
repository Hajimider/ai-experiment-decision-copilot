"""FastAPI REST endpoints implementing architecture_spec.md Section 4."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from experiment_copilot import __version__
from experiment_copilot.api.schemas import (
    AnalysisRequest,
    CopilotRequest,
    DesignRequest,
    DesignResult,
    Diagnosis,
    ExperimentPage,
    ExperimentRef,
    GoNoGoDecisionCard,
    Health,
    Series,
)
from experiment_copilot.copilot.router import CopilotOrchestrator
from experiment_copilot.data.repository import ExperimentRepository
from experiment_copilot.decision.service import DecisionService

router = APIRouter()


def get_repo(request: Request) -> ExperimentRepository:
    return request.app.state.repo


def get_service(request: Request) -> DecisionService:
    return request.app.state.service


def get_copilot(request: Request) -> CopilotOrchestrator:
    return request.app.state.copilot


@router.get("/healthz", response_model=Health, tags=["system"])
def healthz(repo: ExperimentRepository = Depends(get_repo)) -> Health:
    return Health(
        ready=repo.is_ready(),
        data_source=repo.data_source,
        version=__version__,
    )


@router.get("/v1/experiments", response_model=ExperimentPage, tags=["experiments"])
def list_experiments(
    batch_id: str = Query(..., min_length=1),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    repo: ExperimentRepository = Depends(get_repo),
) -> ExperimentPage:
    items, total = repo.list_experiments(batch_id.strip(), offset=offset, limit=limit)
    return ExperimentPage(
        items=[ExperimentRef(**item) for item in items],
        total=total,
    )


@router.get(
    "/v1/experiments/{experiment_id}/series",
    response_model=Series,
    tags=["experiments"],
)
def get_experiment_series(
    experiment_id: str,
    batch_id: str = Query(..., min_length=1),
    arm_id: str = Query(..., min_length=1),
    metric_id: str = Query(..., min_length=1),
    as_of_look: int = Query(..., ge=1),
    service: DecisionService = Depends(get_service),
) -> Series:
    return service.get_series(
        batch_id=batch_id.strip(),
        experiment_id=experiment_id.strip(),
        arm_id=arm_id.strip(),
        metric_id=metric_id.strip(),
        as_of_look=as_of_look,
    )


@router.post("/v1/design", response_model=DesignResult, tags=["design"])
def design_experiment_route(
    req: DesignRequest,
    service: DecisionService = Depends(get_service),
) -> DesignResult:
    return service.design(req)


@router.post("/v1/diagnose", response_model=Diagnosis, tags=["diagnostics"])
def diagnose_experiment_route(
    req: AnalysisRequest,
    service: DecisionService = Depends(get_service),
) -> Diagnosis:
    return service.diagnose(req)


@router.post("/v1/copilot/decide", response_model=GoNoGoDecisionCard, tags=["copilot"])
def copilot_decide_route(
    req: CopilotRequest,
    copilot: CopilotOrchestrator = Depends(get_copilot),
) -> GoNoGoDecisionCard:
    return copilot.decide(req)
