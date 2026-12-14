"""Pydantic schemas for experiment execution planning, budgeting, caching, and runs."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.providers import ProviderId

RunStatus = Literal[
    "draft",
    "queued",
    "running",
    "paused",
    "completed",
    "partially_completed",
    "failed",
    "cancelled",
]

ExecutionItemStatus = Literal[
    "pending",
    "in_flight",
    "completed",
    "cached",
    "failed",
    "uncertain",
    "skipped_budget",
    "cancelled",
]

ExecutionSource = Literal["live", "cache", "unexecuted"]

OutcomeStatus = Literal[
    "succeeded",
    "failed",
    "uncertain",
    "cancelled",
    "budget_exhausted",
]


class ExecutionModelSelection(BaseModel):
    """Explicitly identified provider + free-tier model target."""

    provider: ProviderId
    model_id: str = Field(..., min_length=2, max_length=120)


class GenerationParams(BaseModel):
    """Controlled generation settings frozen into the experiment snapshot."""

    temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    max_output_tokens: int = Field(default=128, ge=16, le=2048)
    timeout_seconds: float = Field(default=15.0, ge=1.0, le=60.0)


class ExecutionPlanCreateRequest(BaseModel):
    """Request to freeze an immutable experiment plan and preview request budget."""

    suite_id: str = Field(..., min_length=3, max_length=80)
    name: str | None = Field(default=None, max_length=120)
    models: list[ExecutionModelSelection] = Field(..., min_length=1, max_length=6)
    baseline_case_ids: list[str] | None = Field(default=None, max_length=200)
    mutation_ids: list[str] = Field(default_factory=list, max_length=200)
    include_all_valid_baseline: bool = True
    repetitions: int = Field(default=1, ge=1, le=5)
    generation_params: GenerationParams = Field(default_factory=GenerationParams)
    use_cache: bool = True
    max_external_requests: int = Field(default=20, ge=1, le=50)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value


class ExecutionActionRequest(BaseModel):
    """Explicit user confirmation before starting or resuming live inference."""

    confirm_live_inference: bool = Field(
        ...,
        description="Must be explicitly true before dispatching external provider calls.",
    )


class ExecutionBudgetUpdateRequest(BaseModel):
    """Configure cross-experiment request ceiling (hard cap 50)."""

    global_max_requests: int = Field(..., ge=1, le=50)


class ExecutionBudgetSummary(BaseModel):
    """Persistent atomic budget accounting across experiments."""

    global_max_requests: int = Field(ge=1, le=50)
    global_requests_used: int = Field(ge=0)
    global_requests_remaining: int = Field(ge=0)


class ExecutionItemSchema(BaseModel):
    """Single planned work item inside an execution run."""

    id: str
    run_id: str
    sequence_index: int
    item_kind: Literal["baseline", "mutation", "repetition"]
    source_case_id: str
    mutation_id: str | None = None
    provider: ProviderId
    model_id: str
    repetition_index: int
    bypass_cache: bool
    cache_key: str
    status: ExecutionItemStatus


class ExecutionResultSchema(BaseModel):
    """Recorded attempt or cached result with strict metadata honesty."""

    id: str
    run_id: str
    item_id: str
    attempt_number: int
    provider: ProviderId
    requested_model_id: str
    returned_model_id: str | None = None
    execution_source: ExecutionSource
    outcome_status: OutcomeStatus
    raw_response_text: str | None = None
    finish_reason: str | None = None
    latency_ms: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    cache_key: str | None = None
    started_at: datetime
    finished_at: datetime | None = None


class ExecutionPlanSummary(BaseModel):
    """Summary and live progress of an execution plan / run."""

    id: str
    experiment_id: str
    suite_id: str
    suite_version: int
    specification_revision: int
    name: str
    status: RunStatus
    models: list[ExecutionModelSelection]
    baseline_case_count: int
    mutation_count: int
    repetitions: int
    generation_params: GenerationParams
    use_cache: bool
    max_external_requests: int
    requests_reserved: int
    requests_executed: int
    planned_baseline_calls: int
    planned_mutation_calls: int
    planned_repetition_calls: int
    planned_cache_hits: int
    planned_max_external_requests: int
    total_items: int
    completed_items: int
    cached_items: int
    failed_items: int
    uncertain_items: int
    unexecuted_items: int
    evaluation_readiness: Literal["blocked_future_scoring_phase"] = "blocked_future_scoring_phase"
    budget_warning: str | None = None
    last_error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class ExecutionPlanDetail(ExecutionPlanSummary):
    """Full run details including planned items, immutable snapshot metadata, and results."""

    immutable_snapshot: dict
    items: list[ExecutionItemSchema]
    results: list[ExecutionResultSchema]
    budget: ExecutionBudgetSummary


class ExecutionPlanListResponse(BaseModel):
    """List of experiment execution plans/runs alongside global budget state."""

    budget: ExecutionBudgetSummary
    runs: list[ExecutionPlanSummary]
