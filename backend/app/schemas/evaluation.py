"""Pydantic schemas for deterministic offline response evaluation (Prompt 07)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.execution import ExecutionSource
from app.schemas.providers import ProviderId

EvaluationStatus = Literal[
    "passed",
    "failed",
    "not_evaluable",
    "execution_error",
    "skipped",
    "uncertain",
]


class EvaluationCheckResult(BaseModel):
    """Individual atomic check preserved inside a multi-check evaluation."""

    check_id: str
    label: str
    passed: bool | None = None
    reason_code: str
    detail: str


class EvaluationResultSchema(BaseModel):
    """Strongly typed deterministic evaluation outcome for a single execution result."""

    id: str
    eval_run_id: str
    execution_result_id: str
    run_id: str
    item_id: str
    experiment_id: str
    source_case_id: str
    mutation_id: str | None = None
    snapshot_case_hash: str
    contract_hash: str
    evaluator_id: str
    evaluator_version: str
    model_id: str
    provider: ProviderId
    execution_source: ExecutionSource
    status: EvaluationStatus
    checks: list[EvaluationCheckResult] = Field(default_factory=list)
    expected_outcome: dict[str, Any]
    observed_evidence: dict[str, Any]
    reason_codes: list[str]
    explanation: str
    ground_truth_provenance: str
    evaluated_at: datetime


class EvaluateRunRequest(BaseModel):
    """Parameters for deterministic evaluation over a stored execution run."""

    evaluator_version: str = Field(default="eval_engine_v1", min_length=2, max_length=64)


class EvaluationRunSummary(BaseModel):
    """Aggregate outcome counters with explicit denominators."""

    id: str
    run_id: str
    experiment_id: str
    evaluator_version: str
    config_hash: str
    total_results: int
    passed_count: int
    failed_count: int
    not_evaluable_count: int
    execution_error_count: int
    skipped_count: int
    uncertain_count: int
    evaluable_denominator: int
    reused_existing: bool = False
    created_at: datetime


class EvaluationRunDetail(EvaluationRunSummary):
    """Full evaluation run report including individual per-result check breakdowns."""

    results: list[EvaluationResultSchema]


class RunEvaluationsResponse(BaseModel):
    """Historical and latest evaluation runs for an execution run."""

    run_id: str
    latest_evaluation: EvaluationRunDetail | None = None
    history: list[EvaluationRunSummary] = Field(default_factory=list)
