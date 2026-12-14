"""Foundational API endpoints for health, application metadata, and experiment metadata."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, status

from app.config import Settings, get_settings
from app.schemas.common import (
    DatabaseHealth,
    HealthResponse,
    MetadataResponse,
    ModuleStatus,
)
from app.schemas.experiment import (
    ExperimentCreate,
    ExperimentListResponse,
    ExperimentMetadata,
)
from app.storage.database import (
    check_database_health,
    create_experiment_metadata,
    list_experiments,
)

router = APIRouter(prefix="/api", tags=["foundation"])

PLANNED_MODULES: list[ModuleStatus] = [
    ModuleStatus(
        key="workspace",
        name="Experiment Workspace",
        status="implemented",
        summary="Unified experiment workspace with URL deep linking, persisted workflow tracking, and static public demonstration data-access mode.",
    ),
    ModuleStatus(
        key="mind_compiler",
        name="MindCompiler",
        status="implemented",
        summary="Deterministic rule-based requirements-to-specification compiler with ambiguity/conflict detection and human approval.",
    ),
    ModuleStatus(
        key="mutations",
        name="Test Generation & Controlled Mutation Engine",
        status="implemented",
        summary="Deterministic baseline test suite generation and controlled single-family prompt mutation engine with integrity verification and human review.",
    ),
    ModuleStatus(
        key="execution",
        name="Multi-model Execution Engine",
        status="implemented",
        summary="Immutable experiment planning, persistent budget accounting, response caching, pause/cancel/recovery, and sequential execution across free-tier adapters.",
    ),
    ModuleStatus(
        key="dna_analysis",
        name="Behavioral DNA & Failure Analysis Engine",
        status="implemented",
        summary="Reproducible Behavioral DNA fingerprints, matched-pair mutation degradation, fresh repeat consistency, latency/token telemetry, and deterministic failure grouping.",
    ),
    ModuleStatus(
        key="qualification",
        name="Constraint-based Model Qualification Engine",
        status="implemented",
        summary="Deterministic constraint satisfaction (Qualified/Disqualified/Inconclusive/Not evaluated), weighted ranking among qualified models, and evidence traceability.",
    ),
    ModuleStatus(
        key="reporting",
        name="Analytics and Reporting",
        status="implemented",
        summary="Model qualification comparison matrix, policy configuration, expandable evidence, and downloadable JSON/CSV reports.",
    ),
]


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Health check",
    description="Returns service health and SQLite database connectivity status.",
)
def get_health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    db_ok, schema_version, db_detail = check_database_health(
        settings.resolved_database_path
    )
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        service=settings.app_name,
        version=settings.app_version,
        operating_mode=settings.operating_mode,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
        database=DatabaseHealth(
            status="connected" if db_ok else "error",
            path=settings.database_path,
            schema_version=schema_version,
            detail=db_detail,
        ),
    )


@router.get(
    "/meta",
    response_model=MetadataResponse,
    summary="Application metadata",
    description="Returns current application identity, operating mode, and module implementation status.",
)
def get_metadata(settings: Settings = Depends(get_settings)) -> MetadataResponse:
    return MetadataResponse(
        app_name=settings.app_name,
        version=settings.app_version,
        phase=settings.phase,
        environment=settings.app_env,
        operating_mode=settings.operating_mode,
        persistence="sqlite",
        implemented_endpoints=[
            "GET /api/health",
            "GET /api/meta",
            "GET /api/experiments",
            "POST /api/experiments",
            "POST /api/compile",
            "GET /api/experiments/{id}/specifications",
            "PATCH /api/specifications/{id}",
            "DELETE /api/specifications/{id}",
            "POST /api/experiments/{id}/specifications/validate",
            "POST /api/experiments/{id}/specifications/approve",
            "GET /api/datasets",
            "GET /api/datasets/{id}",
            "POST /api/datasets/import",
            "POST /api/experiments/{id}/test-suites",
            "GET /api/experiments/{id}/test-suites",
            "GET /api/test-suites/{id}",
            "GET /api/test-suites/{id}/readiness",
            "POST /api/test-suites/{id}/cases",
            "PATCH /api/test-cases/{id}",
            "DELETE /api/test-cases/{id}",
            "POST /api/test-suites/{id}/validate",
            "POST /api/test-suites/{id}/approve",
            "POST /api/test-suites/{id}/mutations/generate",
            "GET /api/test-suites/{id}/mutations",
            "PATCH /api/mutations/{id}/review",
            "POST /api/test-suites/{id}/mutations/review-bulk",
            "GET /api/providers",
            "PATCH /api/providers/settings",
            "POST /api/providers/test-connection",
            "POST /api/providers/{provider}/refresh",
            "GET /api/execution/budget",
            "PATCH /api/execution/budget",
            "POST /api/experiments/{id}/execution-plans",
            "GET /api/experiments/{id}/execution-plans",
            "GET /api/execution/runs/{run_id}",
            "POST /api/execution/runs/{run_id}/start",
            "POST /api/execution/runs/{run_id}/resume",
            "POST /api/execution/runs/{run_id}/pause",
            "POST /api/execution/runs/{run_id}/cancel",
            "POST /api/execution/runs/{run_id}/evaluate",
            "GET /api/execution/runs/{run_id}/evaluations",
            "POST /api/execution/results/{result_id}/evaluate",
            "POST /api/execution/runs/{run_id}/analyze",
            "GET /api/execution/runs/{run_id}/fingerprints",
            "GET /api/experiments/{id}/fingerprints",
            "GET /api/fingerprints/{analysis_id}/failures",
            "POST /api/experiments/{id}/qualifications",
            "GET /api/experiments/{id}/qualifications",
            "GET /api/qualifications/{report_id}",
            "GET /api/qualifications/compare",
        ],
        modules=PLANNED_MODULES,
    )


@router.get(
    "/experiments",
    response_model=ExperimentListResponse,
    summary="List experiment metadata",
    description="Lists persisted experiment metadata records (foundation schema; no execution engine in Phase 1).",
)
def get_experiments(
    limit: int = Query(default=25, ge=1, le=100),
    settings: Settings = Depends(get_settings),
) -> ExperimentListResponse:
    items = list_experiments(settings.resolved_database_path, limit=limit)
    return ExperimentListResponse(items=items, count=len(items))


@router.post(
    "/experiments",
    response_model=ExperimentMetadata,
    status_code=status.HTTP_201_CREATED,
    summary="Register experiment metadata",
    description="Validates and stores a draft experiment metadata record in SQLite.",
)
def register_experiment(
    payload: ExperimentCreate,
    settings: Settings = Depends(get_settings),
) -> ExperimentMetadata:
    return create_experiment_metadata(
        db_path=settings.resolved_database_path,
        payload=payload,
        operating_mode=settings.operating_mode,
    )
