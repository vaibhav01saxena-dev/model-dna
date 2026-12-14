"""Pydantic schemas for the Controlled Mutation Engine (Prompt 04)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.test_generation import ExpectedOutcome

MutationFamily = Literal[
    "typographical_noise",
    "whitespace_formatting",
    "template_paraphrase",
    "irrelevant_distractor",
    "instruction_reordering",
]

MUTATION_FAMILIES: tuple[MutationFamily, ...] = (
    "typographical_noise",
    "whitespace_formatting",
    "template_paraphrase",
    "irrelevant_distractor",
    "instruction_reordering",
)

EquivalenceAssurance = Literal[
    "template_guaranteed",
    "structurally_validated",
    "human_reviewed",
]

MutationValidationStatus = Literal["valid", "invalid"]
MutationReviewStatus = Literal["pending_review", "approved", "rejected"]

MAX_VARIANTS_PER_REQUEST = 200


class MutationGenerateRequest(BaseModel):
    """Parameters for generating deterministic controlled prompt mutations."""

    families: list[MutationFamily] = Field(
        default_factory=lambda: list(MUTATION_FAMILIES),
        min_length=1,
        description="Mutation families to apply (one family per generated variant).",
    )
    severity: int = Field(default=1, ge=1, le=3)
    max_variants_per_case: int = Field(default=3, ge=1, le=5)
    seed: int = Field(default=42, ge=0, le=2_147_483_647)
    parent_case_ids: list[str] = Field(
        default_factory=list,
        description="Optional subset of valid baseline test case IDs; empty selects all valid cases.",
    )


class MutationReviewRequest(BaseModel):
    """Human review decision for an individual mutated test case."""

    review_status: Literal["approved", "rejected"]
    reviewer_note: str | None = Field(default=None, max_length=400)


class MutationBulkReviewRequest(BaseModel):
    """Batch human review decision for valid non-stale mutations in a suite."""

    mutation_ids: list[str] = Field(..., min_length=1, max_length=200)
    review_status: Literal["approved", "rejected"]
    reviewer_note: str | None = Field(default=None, max_length=400)


class MutationRejectionSchema(BaseModel):
    """Recorded explanation when a candidate mutation is skipped or rejected."""

    id: str
    run_id: str
    suite_id: str
    parent_case_id: str
    mutation_family: MutationFamily
    severity: int
    reason_code: str
    reason_detail: str
    candidate_prompt: str | None = None


class MutatedTestCaseSchema(BaseModel):
    """Persisted single-family controlled mutation derived from a baseline test case."""

    id: str
    run_id: str
    suite_id: str
    experiment_id: str
    parent_case_id: str
    baseline_content_hash: str
    suite_revision: int
    mutation_family: MutationFamily
    severity: int
    operator_version: str
    seed: int
    original_prompt: str
    mutated_prompt: str
    reference_context: str | None = None
    system_instructions: str | None = None
    expected_outcome: ExpectedOutcome
    evaluation_method: str
    transformation_details: dict[str, Any] = Field(default_factory=dict)
    equivalence_assurance: EquivalenceAssurance
    validation_status: MutationValidationStatus
    validation_errors: list[str] = Field(default_factory=list)
    review_status: MutationReviewStatus
    reviewer_note: str | None = None
    is_stale: bool = False
    stale_reason: str | None = None
    content_hash: str
    created_at: datetime
    updated_at: datetime


class MutationSummary(BaseModel):
    """Actual generation, validation, review, and coverage counts for suite mutations."""

    total_baseline_cases: int
    covered_baseline_cases: int
    total_mutations: int
    valid_mutations: int
    invalid_mutations: int
    pending_review_count: int
    approved_count: int
    rejected_review_count: int
    stale_count: int
    operator_rejection_count: int
    qualified_for_future_execution_count: int


class SuiteMutationsResponse(BaseModel):
    """Full mutation workspace payload for a test suite."""

    suite_id: str
    experiment_id: str
    suite_is_stale: bool
    suite_stale_reason: str | None = None
    latest_run_id: str | None = None
    reused_existing: bool = False
    summary: MutationSummary
    mutations: list[MutatedTestCaseSchema] = Field(default_factory=list)
    rejections: list[MutationRejectionSchema] = Field(default_factory=list)
