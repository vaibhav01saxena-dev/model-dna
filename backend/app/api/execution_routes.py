"""API endpoints for experiment execution planning, budgeting, lifecycle control, and results."""

import httpx
from fastapi import APIRouter, Depends, Request, status

from app.api.provider_routes import get_http_client
from app.config import Settings, get_settings
from app.execution.runner import ExecutionManager
from app.schemas.execution import (
    ExecutionActionRequest,
    ExecutionBudgetSummary,
    ExecutionBudgetUpdateRequest,
    ExecutionPlanCreateRequest,
    ExecutionPlanDetail,
    ExecutionPlanListResponse,
)
from app.storage.execution_db import (
    create_execution_plan,
    get_execution_budget,
    get_execution_plan_detail,
    list_experiment_execution_plans,
    update_execution_budget,
)

router = APIRouter(prefix="/api", tags=["execution"])


def get_execution_manager(request: Request) -> ExecutionManager:
    return request.app.state.execution_manager


@router.get("/execution/budget", response_model=ExecutionBudgetSummary)
def read_execution_budget(
    settings: Settings = Depends(get_settings),
) -> ExecutionBudgetSummary:
    """Return persistent cross-experiment external request budget accounting."""
    return get_execution_budget(settings.resolved_database_path)


@router.patch("/execution/budget", response_model=ExecutionBudgetSummary)
def patch_execution_budget(
    payload: ExecutionBudgetUpdateRequest,
    settings: Settings = Depends(get_settings),
) -> ExecutionBudgetSummary:
    """Configure global cross-experiment request ceiling (1..50)."""
    return update_execution_budget(
        settings.resolved_database_path, payload.global_max_requests
    )


@router.post(
    "/experiments/{experiment_id}/execution-plans",
    response_model=ExecutionPlanDetail,
    status_code=status.HTTP_201_CREATED,
)
def plan_experiment_execution(
    experiment_id: str,
    payload: ExecutionPlanCreateRequest,
    settings: Settings = Depends(get_settings),
) -> ExecutionPlanDetail:
    """Freeze an immutable execution plan and compute request budget preview."""
    return create_execution_plan(
        settings.resolved_database_path, experiment_id, payload
    )


@router.get(
    "/experiments/{experiment_id}/execution-plans",
    response_model=ExecutionPlanListResponse,
)
def list_experiment_runs(
    experiment_id: str,
    settings: Settings = Depends(get_settings),
) -> ExecutionPlanListResponse:
    """List planned and executed runs for an experiment alongside global budget."""
    return list_experiment_execution_plans(
        settings.resolved_database_path, experiment_id
    )


@router.get("/execution/runs/{run_id}", response_model=ExecutionPlanDetail)
def read_execution_run(
    run_id: str,
    settings: Settings = Depends(get_settings),
) -> ExecutionPlanDetail:
    """Retrieve execution plan details, item progress, and raw results."""
    return get_execution_plan_detail(settings.resolved_database_path, run_id)


@router.post("/execution/runs/{run_id}/start", response_model=ExecutionPlanDetail)
async def start_execution_run(
    run_id: str,
    payload: ExecutionActionRequest,
    settings: Settings = Depends(get_settings),
    manager: ExecutionManager = Depends(get_execution_manager),
    http_client: httpx.Client | None = Depends(get_http_client),
) -> ExecutionPlanDetail:
    """Start execution after prerequisite revalidation and explicit confirmation."""
    return await manager.start_or_resume(
        settings.resolved_database_path,
        settings,
        run_id,
        confirm_live_inference=payload.confirm_live_inference,
        http_client=http_client,
    )


@router.post("/execution/runs/{run_id}/resume", response_model=ExecutionPlanDetail)
async def resume_execution_run(
    run_id: str,
    payload: ExecutionActionRequest,
    settings: Settings = Depends(get_settings),
    manager: ExecutionManager = Depends(get_execution_manager),
    http_client: httpx.Client | None = Depends(get_http_client),
) -> ExecutionPlanDetail:
    """Safely resume remaining pending items without repeating interrupted uncertain items."""
    return await manager.start_or_resume(
        settings.resolved_database_path,
        settings,
        run_id,
        confirm_live_inference=payload.confirm_live_inference,
        http_client=http_client,
    )


@router.post("/execution/runs/{run_id}/pause", response_model=ExecutionPlanDetail)
async def pause_execution_run(
    run_id: str,
    settings: Settings = Depends(get_settings),
    manager: ExecutionManager = Depends(get_execution_manager),
) -> ExecutionPlanDetail:
    """Pause an active run cleanly before the next item."""
    return await manager.pause_run(settings.resolved_database_path, run_id)


@router.post("/execution/runs/{run_id}/cancel", response_model=ExecutionPlanDetail)
async def cancel_execution_run(
    run_id: str,
    settings: Settings = Depends(get_settings),
    manager: ExecutionManager = Depends(get_execution_manager),
) -> ExecutionPlanDetail:
    """Cancel remaining pending items and mark the run cancelled."""
    return await manager.cancel_run(settings.resolved_database_path, run_id)
