"""API endpoints for constraint-based Model Qualification and comparison reports."""

from fastapi import APIRouter, Body, Depends, Query

from app.config import Settings, get_settings
from app.schemas.qualification import (
    CreateQualificationRequest,
    ExperimentQualificationsResponse,
    QualificationComparisonResponse,
    QualificationReportDetail,
)
from app.storage.qualification_db import (
    compare_qualification_reports,
    get_qualification_report,
    list_experiment_qualifications,
    run_qualification_for_experiment,
)

router = APIRouter(prefix="/api", tags=["qualification"])


@router.post(
    "/experiments/{experiment_id}/qualifications",
    response_model=QualificationReportDetail,
)
def qualify_experiment_endpoint(
    experiment_id: str,
    payload: CreateQualificationRequest | None = Body(default=None),
    settings: Settings = Depends(get_settings),
) -> QualificationReportDetail:
    """Run deterministic constraint-based Model Qualification idempotently."""
    req = payload or CreateQualificationRequest()
    return run_qualification_for_experiment(
        settings.resolved_database_path, experiment_id, req
    )


@router.get(
    "/experiments/{experiment_id}/qualifications",
    response_model=ExperimentQualificationsResponse,
)
def list_experiment_qualifications_endpoint(
    experiment_id: str,
    settings: Settings = Depends(get_settings),
) -> ExperimentQualificationsResponse:
    """List persisted qualification reports for an experiment."""
    return list_experiment_qualifications(
        settings.resolved_database_path, experiment_id
    )


@router.get(
    "/qualifications/compare",
    response_model=QualificationComparisonResponse,
)
def compare_qualifications_endpoint(
    report_ids: list[str] = Query(..., min_length=2, max_length=5),
    settings: Settings = Depends(get_settings),
) -> QualificationComparisonResponse:
    """Compare two or more persisted qualification reports."""
    return compare_qualification_reports(
        settings.resolved_database_path, report_ids
    )


@router.get(
    "/qualifications/{report_id}",
    response_model=QualificationReportDetail,
)
def get_qualification_report_endpoint(
    report_id: str,
    settings: Settings = Depends(get_settings),
) -> QualificationReportDetail:
    """Retrieve a persisted qualification report detail."""
    return get_qualification_report(settings.resolved_database_path, report_id)
