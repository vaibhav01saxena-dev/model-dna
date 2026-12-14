"""API endpoints for Behavioral DNA fingerprinting and deterministic failure analysis."""

from fastapi import APIRouter, Body, Depends, Query

from app.config import Settings, get_settings
from app.schemas.fingerprint import (
    AnalyzeFingerprintRequest,
    ExperimentFingerprintsResponse,
    FailureGroupsResponse,
    FingerprintAnalysisDetail,
)
from app.storage.fingerprint_db import (
    analyze_run_fingerprint,
    filter_analysis_failures,
    list_experiment_fingerprints,
    list_run_fingerprints,
)

router = APIRouter(prefix="/api", tags=["fingerprint"])


@router.post(
    "/execution/runs/{run_id}/analyze",
    response_model=FingerprintAnalysisDetail,
)
def analyze_run_endpoint(
    run_id: str,
    payload: AnalyzeFingerprintRequest | None = Body(default=None),
    settings: Settings = Depends(get_settings),
) -> FingerprintAnalysisDetail:
    """Compute or retrieve a reproducible Behavioral DNA & Failure Analysis report."""
    req = payload or AnalyzeFingerprintRequest()
    return analyze_run_fingerprint(settings.resolved_database_path, run_id, req)


@router.get(
    "/execution/runs/{run_id}/fingerprints",
    response_model=ExperimentFingerprintsResponse,
)
def get_run_fingerprints_endpoint(
    run_id: str,
    settings: Settings = Depends(get_settings),
) -> ExperimentFingerprintsResponse:
    """List persisted Behavioral DNA analyses for an execution run."""
    return list_run_fingerprints(settings.resolved_database_path, run_id)


@router.get(
    "/experiments/{experiment_id}/fingerprints",
    response_model=ExperimentFingerprintsResponse,
)
def get_experiment_fingerprints_endpoint(
    experiment_id: str,
    settings: Settings = Depends(get_settings),
) -> ExperimentFingerprintsResponse:
    """List persisted Behavioral DNA analyses across runs of an experiment."""
    return list_experiment_fingerprints(settings.resolved_database_path, experiment_id)


@router.get(
    "/fingerprints/{analysis_id}/failures",
    response_model=FailureGroupsResponse,
)
def get_analysis_failures_endpoint(
    analysis_id: str,
    model_id: str | None = Query(default=None),
    failure_category: str | None = Query(default=None),
    mutation_family: str | None = Query(default=None),
    severity: int | None = Query(default=None, ge=1, le=3),
    reason_code: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    settings: Settings = Depends(get_settings),
) -> FailureGroupsResponse:
    """Query filtered/searchable failure groups for a Behavioral DNA analysis."""
    return filter_analysis_failures(
        settings.resolved_database_path,
        analysis_id,
        model_id=model_id,
        failure_category=failure_category,
        mutation_family=mutation_family,
        severity=severity,
        reason_code=reason_code,
        search=search,
    )
