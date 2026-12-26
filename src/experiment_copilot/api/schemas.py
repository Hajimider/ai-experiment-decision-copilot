"""Strict Pydantic v2 request and response contracts matching architecture_spec.md Section 4."""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NonEmptyStr = Annotated[str, Field(min_length=1)]


def _check_non_empty(value: str) -> str:
    if not value or not value.strip():
        raise ValueError("Identifier must be a non-empty string.")
    return value.strip()


def _check_finite_float(value: float | None) -> float | None:
    if value is not None and not math.isfinite(value):
        raise ValueError("Numeric values must be finite (no NaN or Infinity).")
    return value


class StrictRequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class StrictResponseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Health(StrictResponseModel):
    ready: bool
    data_source: str
    version: str


class ExperimentRef(StrictResponseModel):
    batch_id: str
    experiment_id: str
    arms: list[str]
    metrics: list[str]
    plan_ids: list[str]


class ExperimentPage(StrictResponseModel):
    items: list[ExperimentRef]
    total: int


class Checkpoint(StrictResponseModel):
    batch_id: str
    experiment_id: str
    arm_id: str
    metric_id: str
    look: int
    time_since_start: float | None = None
    n_c: int
    n_t: int
    mean_c: float
    mean_t: float
    var_c: float | None = None
    var_t: float | None = None
    prev_n_c: int | None = None
    prev_n_t: int | None = None
    flags: list[str] = Field(default_factory=list)


class Series(StrictResponseModel):
    points: list[Checkpoint]
    flags: list[str]


class AnalysisRequest(StrictRequestModel):
    batch_id: NonEmptyStr
    experiment_id: NonEmptyStr
    arm_id: NonEmptyStr
    metric_id: NonEmptyStr
    plan_id: NonEmptyStr
    version: int = Field(ge=1)
    as_of_look: int = Field(ge=1)

    @field_validator("batch_id", "experiment_id", "arm_id", "metric_id", "plan_id")
    @classmethod
    def validate_ids(cls, v: str) -> str:
        return _check_non_empty(v)


class DesignRequest(StrictRequestModel):
    kind: Literal["binary", "continuous"]
    baseline: float | None = None
    sd: float | None = None
    alpha: float = 0.05
    power: float = 0.80
    mde: float | None = None
    n_per_arm: int | None = None
    daily_total: int | None = None

    @field_validator("baseline", "sd", "alpha", "power", "mde")
    @classmethod
    def validate_finite(cls, v: float | None) -> float | None:
        return _check_finite_float(v)

    @model_validator(mode="after")
    def validate_design_contract(self) -> DesignRequest:
        if not (0.0 < self.alpha < 0.5):
            raise ValueError("alpha must satisfy 0 < alpha < 0.5.")
        if not (0.5 < self.power < 1.0):
            raise ValueError("power must satisfy 0.5 < power < 1.")
        if (self.mde is None) == (self.n_per_arm is None):
            raise ValueError("Exactly one of mde or n_per_arm must be specified.")
        if self.kind == "binary":
            if self.baseline is None or not (0.0 < self.baseline < 1.0):
                raise ValueError("Binary design requires baseline strictly in (0, 1).")
            if self.sd is not None:
                raise ValueError("Binary design derives variance from baseline; sd must be omitted.")
            if self.mde is not None and (
                self.mde <= 0.0
                or self.mde >= 1.0
                or (self.baseline + self.mde >= 1.0 and self.baseline - self.mde <= 0.0)
            ):
                raise ValueError("Binary mde must be positive and within probability bounds.")
        else:
            if self.sd is None or self.sd <= 0.0:
                raise ValueError("Continuous design requires sd > 0.")
            if self.mde is not None and self.mde <= 0.0:
                raise ValueError("mde must be strictly positive.")
        if self.n_per_arm is not None and self.n_per_arm < 2:
            raise ValueError("n_per_arm must be >= 2.")
        if self.daily_total is not None and self.daily_total <= 0:
            raise ValueError("daily_total must be > 0.")
        return self


class DesignResult(StrictResponseModel):
    n_per_arm: int
    total: int
    mde: float
    days: int | None
    assumptions: list[str]
    inputs: DesignRequest


class Interval(StrictResponseModel):
    low: float | None = None
    high: float | None = None


class Adjusted(StrictResponseModel):
    bh: float | None = None
    holm: float | None = None


class Sequence(StrictResponseModel):
    p_av: float | None = None
    z: float | None = None
    boundary: float | None = None


class Posterior(StrictResponseModel):
    probability: float | None = None
    interval: Interval | None = None


ActionType = Literal["GO", "NO_GO", "HOLD", "BLOCK", "PLAN", "CLARIFY"]


class Diagnosis(StrictResponseModel):
    scope: Literal["prospective", "retrospective"]
    method: Literal["fixed_welch", "msprt", "obf"]
    look: int
    first_crossing: int | None = None
    effect: float | None = None
    srm_p: float | None = None
    welch_p: float | None = None
    ci: Interval | None = None
    adjusted: Adjusted
    sequence: Sequence
    bayes: Posterior
    flags: list[str]
    action: Literal["GO", "NO_GO", "HOLD", "BLOCK"]
    reason_code: str
    review_only: bool


class CopilotRequest(StrictRequestModel):
    question: str = Field(min_length=1, max_length=1000)
    mode: Literal["offline", "online"] = "offline"
    analysis: AnalysisRequest | None = None
    design: DesignRequest | None = None

    @field_validator("question")
    @classmethod
    def validate_question(cls, v: str) -> str:
        return _check_non_empty(v)

    @model_validator(mode="after")
    def validate_mutual_exclusion(self) -> CopilotRequest:
        if self.analysis is not None and self.design is not None:
            raise ValueError("'analysis' and 'design' contexts are mutually exclusive.")
        return self


class Evidence(StrictResponseModel):
    call_id: str
    path: str
    unit: str
    raw: Decimal
    display: str


class GoNoGoDecisionCard(StrictResponseModel):
    trace_id: str
    mode: Literal["offline", "online"]
    scope: Literal["prospective", "retrospective", "design", "clarification"]
    action: ActionType
    reason_code: str
    review_only: bool
    summary: str
    evidence: list[Evidence]
    warnings: list[str]


class ErrorResponse(StrictResponseModel):
    code: str
    message: str
    trace_id: str
