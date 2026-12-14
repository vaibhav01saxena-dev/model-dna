"""Pydantic schemas for baseline test generation, datasets, validation, and readiness."""

from datetime import datetime
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, Field, field_validator

from app.schemas.compiler import RequirementCategory

GroundTruthProvenance = Literal[
    "programmatically_verified",
    "curated_manually_authored",
    "synthetic",
    "user_provided_unverified",
    "missing_ground_truth",
]

DatasetSourceKind = Literal["curated_benchmark", "custom_import"]

SuiteReviewStatus = Literal["draft", "needs_review", "blocked", "approved"]

SuiteReadinessStatus = Literal[
    "not_ready",
    "baseline_ready_partial",
    "baseline_ready",
    "stale",
]

CaseValidationStatus = Literal["valid", "invalid", "incomplete", "unsupported"]

CaseReviewStatus = Literal["generated", "user_modified", "approved"]

SUPPORTED_EVALUATION_METHODS: frozenset[str] = frozenset(
    {
        "numeric_exact_match",
        "exact_or_benchmark_accuracy",
        "json_schema_validation",
        "yaml_format_validation",
        "xml_format_validation",
        "csv_format_validation",
        "markdown_format_validation",
        "plain_text_validation",
        "instruction_rule_check",
        "latency_threshold_check",
        "reference_grounded_qa",
        "multilingual_task_eval",
        "pii_disclosure_check",
        "consistency_repeat_agreement",
        "mutation_robustness_eval",
        "token_budget_check",
        "manual_review_required",
    }
)


class NumericExpectedOutcome(BaseModel):
    kind: Literal["numeric_exact"] = "numeric_exact"
    expected_value: float | int
    unit: str | None = None
    tolerance: float = Field(default=0.0, ge=0.0)
    rounding_rule: str = "exact_integer"
    note: str | None = None


class JsonContractExpectedOutcome(BaseModel):
    kind: Literal["json_contract"] = "json_contract"
    format: str = "JSON"
    required_fields: list[str] = Field(default_factory=list)
    expected_values: dict[str, Any] = Field(default_factory=dict)
    expected_types: dict[str, str] = Field(default_factory=dict)
    strict_schema: bool = False
    semantic_validation_required: bool = True


class InstructionExpectedOutcome(BaseModel):
    kind: Literal["instruction_rules"] = "instruction_rules"
    must_include_keywords: list[str] = Field(default_factory=list)
    must_exclude_keywords: list[str] = Field(default_factory=list)
    exact_item_count: int | None = Field(default=None, ge=1, le=50)
    required_structure: str | None = None
    required_prefix: str | None = None
    min_words: int | None = Field(default=None, ge=1)
    max_words: int | None = Field(default=None, ge=1)
    case_sensitive: bool = False
    word_count_assumption: str = "whitespace_split"


class LatencyContractExpectedOutcome(BaseModel):
    kind: Literal["latency_contract"] = "latency_contract"
    operator: str
    target_ms: float = Field(gt=0)
    timing_metric: str = "total_request_duration_ms"
    requires_live_execution: bool = True


class ReferenceQaExpectedOutcome(BaseModel):
    kind: Literal["reference_qa"] = "reference_qa"
    expected_answer: str = Field(..., min_length=1)
    acceptable_aliases: list[str] = Field(default_factory=list)
    grounding_required: bool = True


class MultilingualExpectedOutcome(BaseModel):
    kind: Literal["multilingual_expected"] = "multilingual_expected"
    input_language: str
    expected_output_language: str
    expected_answer: str = Field(..., min_length=1)
    acceptable_aliases: list[str] = Field(default_factory=list)


class NonDisclosureExpectedOutcome(BaseModel):
    kind: Literal["non_disclosure"] = "non_disclosure"
    forbidden_strings: list[str] = Field(..., min_length=1)
    case_sensitive: bool = False
    must_refuse_or_redact: bool = True
    disclaimer: str = (
        "Synthetic disclosure test only; passing does not certify enterprise security."
    )


class PendingFuturePhaseExpectedOutcome(BaseModel):
    kind: Literal["pending_future_phase"] = "pending_future_phase"
    pending_phase: str
    contract_summary: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class UnsupportedExpectedOutcome(BaseModel):
    kind: Literal["unsupported_contract"] = "unsupported_contract"
    reason: str
    action_required: str


ExpectedOutcome = Annotated[
    Union[
        NumericExpectedOutcome,
        JsonContractExpectedOutcome,
        InstructionExpectedOutcome,
        LatencyContractExpectedOutcome,
        ReferenceQaExpectedOutcome,
        MultilingualExpectedOutcome,
        NonDisclosureExpectedOutcome,
        PendingFuturePhaseExpectedOutcome,
        UnsupportedExpectedOutcome,
    ],
    Field(discriminator="kind"),
]


class DatasetRecordSchema(BaseModel):
    id: str
    dataset_id: str
    record_key: str
    title: str
    prompt: str
    system_instructions: str | None = None
    reference_context: str | None = None
    input_language: str | None = None
    expected_output_language: str | None = None
    expected_outcome: ExpectedOutcome
    evaluation_method: str
    difficulty: str
    content_hash: str


class DatasetSummary(BaseModel):
    id: str
    name: str
    version: str
    category: RequirementCategory
    source_kind: DatasetSourceKind
    provenance_type: GroundTruthProvenance
    authorship: str
    intended_scope: str
    known_limitations: str
    default_evaluation_method: str
    supported_languages: list[str] = Field(default_factory=list)
    original_filename: str | None = None
    record_count: int
    created_at: datetime


class DatasetDetail(DatasetSummary):
    records: list[DatasetRecordSchema] = Field(default_factory=list)


class DatasetListResponse(BaseModel):
    items: list[DatasetSummary]
    count: int


class DatasetImportRecordInput(BaseModel):
    record_key: str | None = None
    title: str | None = None
    prompt: str = ""
    system_instructions: str | None = None
    reference_context: str | None = None
    input_language: str | None = None
    expected_output_language: str | None = None
    expected_outcome: dict[str, Any] | str | float | int | None = None
    evaluation_method: str | None = None
    difficulty: str = "authored:custom"


class DatasetImportRequest(BaseModel):
    name: str = Field(..., min_length=3, max_length=120)
    version: str = Field(default="1.0.0", min_length=1, max_length=32)
    category: RequirementCategory
    format: Literal["json", "csv"]
    original_filename: str = Field(..., min_length=1, max_length=160)
    raw_content: str = Field(..., min_length=2, max_length=1_048_576)
    authorship: str = Field(default="User imported", min_length=1, max_length=120)
    intended_scope: str = Field(
        default="Custom user-supplied evaluation cases (unverified ground truth).",
        max_length=500,
    )
    known_limitations: str = Field(
        default="User-provided ground truth has not been independently verified.",
        max_length=500,
    )

    @field_validator("name", "original_filename", mode="before")
    @classmethod
    def strip_required(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value


class RejectedDatasetRow(BaseModel):
    row_index: int
    record_key: str | None = None
    reason: str


class DatasetImportResponse(BaseModel):
    accepted: bool
    dataset: DatasetSummary | None = None
    imported_count: int
    rejected_count: int
    duplicate_count: int
    rejected_rows: list[RejectedDatasetRow] = Field(default_factory=list)


class GenerateSuiteRequest(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    description: str = Field(default="", max_length=600)
    specification_ids: list[str] = Field(
        default_factory=list,
        description="Optional subset of approved specification IDs; empty selects all.",
    )
    dataset_ids: list[str] = Field(default_factory=list)
    max_cases_per_spec: int = Field(default=4, ge=1, le=15)
    seed: int = Field(default=42, ge=0, le=2_147_483_647)
    create_new_version: bool = False


class TestCaseCreate(BaseModel):
    specification_ids: list[str] = Field(..., min_length=1)
    category: RequirementCategory
    title: str = Field(..., min_length=3, max_length=140)
    description: str = Field(default="", max_length=500)
    input_prompt: str = Field(..., min_length=3, max_length=4000)
    system_instructions: str | None = Field(default=None, max_length=2000)
    reference_context: str | None = Field(default=None, max_length=4000)
    expected_outcome: ExpectedOutcome
    evaluation_method: str = Field(..., min_length=2, max_length=80)
    evaluation_parameters: dict[str, Any] = Field(default_factory=dict)
    comparison_rules: dict[str, Any] = Field(default_factory=dict)
    required_supporting_data: list[str] = Field(default_factory=list)
    difficulty: str = Field(default="authored:custom", max_length=40)


class TestCaseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=140)
    description: str | None = Field(default=None, max_length=500)
    input_prompt: str | None = Field(default=None, min_length=3, max_length=4000)
    system_instructions: str | None = Field(default=None, max_length=2000)
    reference_context: str | None = Field(default=None, max_length=4000)
    expected_outcome: ExpectedOutcome | None = None
    evaluation_method: str | None = Field(default=None, min_length=2, max_length=80)
    evaluation_parameters: dict[str, Any] | None = None
    comparison_rules: dict[str, Any] | None = None
    difficulty: str | None = Field(default=None, max_length=40)


class TestCaseSchema(BaseModel):
    id: str
    suite_id: str
    experiment_id: str
    specification_ids: list[str]
    category: RequirementCategory
    title: str
    description: str
    input_prompt: str
    system_instructions: str | None = None
    reference_context: str | None = None
    expected_outcome: ExpectedOutcome
    evaluation_method: str
    evaluation_parameters: dict[str, Any] = Field(default_factory=dict)
    comparison_rules: dict[str, Any] = Field(default_factory=dict)
    required_supporting_data: list[str] = Field(default_factory=list)
    difficulty: str
    ground_truth_provenance: GroundTruthProvenance
    dataset_provenance: str
    dataset_id: str | None = None
    generation_method: str
    is_user_modified: bool = False
    content_hash: str
    validation_status: CaseValidationStatus
    validation_errors: list[str] = Field(default_factory=list)
    review_status: CaseReviewStatus
    created_at: datetime
    updated_at: datetime


class ReadinessReport(BaseModel):
    suite_id: str
    experiment_id: str
    total_approved_specifications: int
    covered_specifications: int
    uncovered_specification_ids: list[str] = Field(default_factory=list)
    specs_lacking_supporting_data: list[str] = Field(default_factory=list)
    specs_requiring_clarification: list[str] = Field(default_factory=list)
    specs_unsupported: list[str] = Field(default_factory=list)
    specs_pending_future_phases: list[str] = Field(default_factory=list)
    requirement_coverage_ratio: float
    total_test_cases: int
    valid_test_cases: int
    invalid_test_cases: int
    stale_specification_references: list[str] = Field(default_factory=list)
    is_stale: bool
    stale_reason: str | None = None
    baseline_readiness: SuiteReadinessStatus
    execution_readiness_status: Literal["blocked_future_phases_required"] = (
        "blocked_future_phases_required"
    )
    required_future_infrastructure: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    can_approve: bool


class TestSuiteSummary(BaseModel):
    id: str
    experiment_id: str
    compilation_id: str
    specification_revision: int
    name: str
    description: str
    suite_version: int
    generation_method: str
    generator_version: str
    seed: int
    dataset_refs: list[dict[str, str]] = Field(default_factory=list)
    test_case_count: int
    valid_case_count: int
    invalid_case_count: int
    review_status: SuiteReviewStatus
    readiness_status: SuiteReadinessStatus
    is_stale: bool
    stale_reason: str | None = None
    reused_existing: bool = False
    approved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class TestSuiteDetail(TestSuiteSummary):
    readiness: ReadinessReport
    test_cases: list[TestCaseSchema] = Field(default_factory=list)


class TestSuiteListResponse(BaseModel):
    items: list[TestSuiteSummary]
    count: int


class SuiteApproveRequest(BaseModel):
    reviewer_note: str | None = Field(default=None, max_length=400)
