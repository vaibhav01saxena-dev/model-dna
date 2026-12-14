"""API endpoints for deterministic offline response evaluation (Prompt 07)."""

from fastapi import APIRouter, Body, Depends

from app.config import Settings, get_settings
from app.evaluation import DEFAULT_EVALUATOR_ENGINE_VERSION
from app.schemas.evaluation import (
    EvaluateRunRequest,
    EvaluationResultSchema,
    EvaluationRunDetail,
    RunEvaluationsResponse,
)
from app.storage.evaluation_db import (
    evaluate_execution_run,
    evaluate_single_execution_result,
    list_run_evaluations,
)

router = APIRouter(prefix="/api", tags=["evaluation"])


@router.post(
    "/execution/runs/{run_id}/evaluate",
    response_model=EvaluationRunDetail,
)
def evaluate_run_endpoint(
    run_id: str,
    payload: EvaluateRunRequest | None = Body(default=None),
    settings: Settings = Depends(get_settings),
) -> EvaluationRunDetail:
    """Evaluate all recorded results for an execution run offline (idempotent per version)."""
    version = (
        payload.evaluator_version
        if payload is not None
        else DEFAULT_EVALUATOR_ENGINE_VERSION
    )
    return evaluate_execution_run(
        settings.resolved_database_path,
        run_id,
        evaluator_version=version,
    )


@router.get(
    "/execution/runs/{run_id}/evaluations",
    response_model=RunEvaluationsResponse,
)
def list_run_evaluations_endpoint(
    run_id: str,
    settings: Settings = Depends(get_settings),
) -> RunEvaluationsResponse:
    """Retrieve latest and historical offline evaluation runs for an execution run."""
    return list_run_evaluations(settings.resolved_database_path, run_id)


@router.post(
    "/execution/results/{result_id}/evaluate",
    response_model=EvaluationResultSchema,
)
def evaluate_single_result_endpoint(
    result_id: str,
    payload: EvaluateRunRequest | None = Body(default=None),
    settings: Settings = Depends(get_settings),
) -> EvaluationResultSchema:
    """Evaluate a single stored execution result offline (idempotent per version)."""
    version = (
        payload.evaluator_version
        if payload is not None
        else DEFAULT_EVALUATOR_ENGINE_VERSION
    )
    return evaluate_single_execution_result(
        settings.resolved_database_path,
        result_id,
        evaluator_version=version,
    )
