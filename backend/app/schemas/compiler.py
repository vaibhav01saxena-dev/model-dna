"""Pydantic schemas for MindCompiler structured requirements, ambiguities, and conflicts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

RequirementCategory = Literal[
    "correctness",
    "consistency",
    "robustness",
    "instruction_following",
    "structured_output",
    "multilingual",
    "latency",
    "token_cost",
    "privacy",
    "custom_unsupported",
]

ConstraintType = Literal["hard", "soft"]

ComparisonOperator = Literal[
    "lte",
    "lt",
    "gte",
    "gt",
    "eq",
    "neq",
    "between",
    "contains",
    "not_contains",
    "matches",
]

CompilationStatus = Literal[
    "compiled",
    "needs_clarification",
    "needs_supporting_data",
    "unsupported",
    "conflict",
]

ReviewStatus = Literal[
    "draft",
    "needs_clarification",
    "conflict_detected",
    "ready_for_review",
    "approved",
]

ApprovalState = Literal[
    "uncompiled",
    "blocked",
    "ready_for_approval",
    "approved",
]

VALID_CATEGORIES: tuple[str, ...] = (
    "correctness",
    "consistency",
    "robustness",
    "instruction_following",
    "structured_output",
    "multilingual",
    "latency",
    "token_cost",
    "privacy",
    "custom_unsupported",
)

DEFAULT_EVALUATION_METHODS: dict[str, str] = {
    "correctness": "exact_or_benchmark_accuracy",
    "consistency": "consistency_repeat_agreement",
    "robustness": "mutation_robustness_eval",
    "instruction_following": "instruction_rule_check",
    "structured_output": "json_schema_validation",
    "multilingual": "multilingual_task_eval",
    "latency": "latency_threshold_check",
    "token_cost": "token_budget_check",
    "privacy": "pii_disclosure_check",
    "custom_unsupported": "manual_review_required",
}


class CompileRequest(BaseModel):
    """Input payload for compiling natural-language requirements."""

    experiment_id: str = Field(..., min_length=4, max_length=64)
    requirements_text: str = Field(
        ...,
        min_length=5,
        max_length=15000,
        description="Natural-language system requirements to compile.",
    )
    has_ground_truth_dataset: bool = False
    has_multilingual_dataset: bool = False

    @field_validator("experiment_id", "requirements_text", mode="before")
    @classmethod
    def strip_strings(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("requirements_text")
    @classmethod
    def ensure_meaningful_text(cls, value: str) -> str:
        if len(value) < 5:
            raise ValueError(
                "Requirements text must contain at least 5 non-whitespace characters."
            )
        return value


class CompiledSpecification(BaseModel):
    """Structured, measurable, editable specification compiled from a requirement."""

    id: str
    experiment_id: str
    compilation_id: str
    original_text: str
    source_excerpt: str
    source_start: int = Field(ge=0)
    source_end: int = Field(ge=0)
    normalized_description: str
    category: RequirementCategory
    evaluation_method: str
    operator: ComparisonOperator | None = None
    target_value: float | str | None = None
    target_max_value: float | None = None
    unit: str | None = None
    required_languages: list[str] = Field(default_factory=list)
    required_format: str | None = None
    exclusivity: bool = False
    negated: bool = False
    scope_hint: str | None = None
    constraint_type: ConstraintType = "hard"
    evaluation_weight: float | None = Field(default=None, gt=0.0, le=1.0)
    dependencies: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    compilation_status: CompilationStatus
    review_status: ReviewStatus
    explanation: str
    is_executable_candidate: bool = False
    revision: int = Field(default=1, ge=1)
    created_at: datetime
    updated_at: datetime


class AmbiguityItem(BaseModel):
    """Detected ambiguity or missing criterion requiring human clarification."""

    id: str
    specification_id: str
    original_statement: str
    category: RequirementCategory
    reason: str
    missing_information: list[str]
    clarification_question: str
    suggested_interpretation: str
    resolved: bool = False


class ConflictItem(BaseModel):
    """Detected contradiction between two or more specifications in the same scope."""

    id: str
    specification_ids: list[str]
    metric_or_scope: str
    explanation: str
    severity: Literal["hard", "warning"] = "hard"
    suggested_resolution: str
    resolved: bool = False


class CompileSummary(BaseModel):
    """Exact deterministic counts derived from the current specification set."""

    extracted_count: int
    needs_clarification_count: int
    needs_supporting_data_count: int
    conflict_count: int
    unsupported_count: int
    ready_for_review_count: int
    approved_count: int
    can_approve: bool


class SpecificationUpdate(BaseModel):
    """Editable fields when a reviewer refines or clarifies a compiled specification."""

    normalized_description: str | None = Field(default=None, min_length=3, max_length=500)
    category: RequirementCategory | None = None
    evaluation_method: str | None = Field(default=None, min_length=2, max_length=100)
    operator: ComparisonOperator | None = None
    target_value: float | str | None = None
    target_max_value: float | None = None
    unit: str | None = Field(default=None, max_length=40)
    required_languages: list[str] | None = None
    required_format: str | None = Field(default=None, max_length=40)
    exclusivity: bool | None = None
    negated: bool | None = None
    scope_hint: str | None = Field(default=None, max_length=120)
    constraint_type: ConstraintType | None = None
    evaluation_weight: float | None = Field(default=None, gt=0.0, le=1.0)
    dependencies: list[str] | None = None
    clear_target: bool = False

    @field_validator(
        "normalized_description",
        "evaluation_method",
        "unit",
        "required_format",
        "scope_hint",
        mode="before",
    )
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        return value

    @model_validator(mode="after")
    def validate_range_bounds(self) -> "SpecificationUpdate":
        if self.operator == "between":
            if (
                not isinstance(self.target_value, (int, float))
                or self.target_max_value is None
            ):
                raise ValueError(
                    "Operator 'between' requires numeric target_value and target_max_value."
                )
            if float(self.target_value) > float(self.target_max_value):
                raise ValueError("target_value cannot exceed target_max_value.")
        return self


class ApproveRequest(BaseModel):
    """Explicit human approval confirmation payload."""

    reviewer_note: str | None = Field(default=None, max_length=400)


class ExperimentSpecificationsResponse(BaseModel):
    """Complete compiled specification state for an experiment."""

    experiment_id: str
    latest_compilation_id: str | None = None
    compiler_engine: str = "deterministic_rule_compiler_v1"
    raw_input: str | None = None
    compiled_at: datetime | None = None
    approval_status: ApprovalState
    approved_at: datetime | None = None
    revision: int = 0
    summary: CompileSummary
    specifications: list[CompiledSpecification] = Field(default_factory=list)
    ambiguities: list[AmbiguityItem] = Field(default_factory=list)
    conflicts: list[ConflictItem] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
