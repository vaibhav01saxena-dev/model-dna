"""Pydantic schemas for Behavioral DNA fingerprinting, mutation pairing, and failure analysis."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.providers import ProviderId

RepeatConsistencyOutcome = Literal[
    "correct_and_consistent",
    "incorrect_but_consistent",
    "inconsistent",
    "insufficient_evidence",
    "not_evaluable",
]

FailureCategory = Literal[
    "NUMERICAL_AMBIGUITY",
    "FORMAT_VIOLATION",
    "SEMANTIC_FIELD_MISMATCH",
    "INSTRUCTION_VIOLATION",
    "SYNTHETIC_DISCLOSURE_VIOLATION",
    "LATENCY_OR_TOKEN_VIOLATION",
    "MUTATION_INDUCED_REGRESSION",
    "INCONSISTENT_RESPONSES",
    "INCORRECT_ANSWER",
]


class MetricStat(BaseModel):
    """Explicit metric payload with formula, exact counts, exclusions, and caveats."""

    key: str
    label: str
    value: float | None = None
    unit: str | None = None
    numerator: int | None = None
    denominator: int | None = None
    sample_size: int = 0
    evidence_coverage: float | None = None
    formula: str
    exclusions: list[str] = Field(default_factory=list)
    limitations: str
    insufficient_sample: bool = False


class MatchedPairBreakdown(BaseModel):
    """Matched baseline-vs-mutation statistics with exact transition counts."""

    group_label: str
    matched_pairs: int
    distinct_baseline_cases: int | None = None
    unweighted_baseline_pass_rate: float | None = None
    baseline_weighting_skewed: bool = False
    baseline_pass_rate: float | None = None
    mutated_pass_rate: float | None = None
    degradation_pp: float | None = None
    conditional_robustness: float | None = None
    conditional_numerator: int = 0
    conditional_denominator: int = 0
    pass_to_pass: int = 0
    pass_to_fail: int = 0
    fail_to_pass: int = 0
    fail_to_fail: int = 0
    excluded_count: int = 0
    excluded_confounded_count: int = 0
    exclusion_reasons: list[str] = Field(default_factory=list)
    note: str


class RepeatConsistencyGroup(BaseModel):
    """Per-input repeat consistency verdict across fresh non-cached repetitions."""

    source_case_id: str
    mutation_id: str | None = None
    evaluation_method: str
    eligible_fresh_count: int
    excluded_cached_or_failed_count: int
    classification: RepeatConsistencyOutcome
    canonical_answers: list[str] = Field(default_factory=list)
    execution_result_ids: list[str] = Field(default_factory=list)
    explanation: str


class ConsistencySummary(BaseModel):
    """Aggregate repeat-response consistency across fresh execution groups."""

    total_groups: int
    evaluable_groups: int
    correct_and_consistent: int
    incorrect_but_consistent: int
    inconsistent: int
    insufficient_evidence: int
    not_evaluable: int
    excluded_cached_responses: int
    raw_agreement_rate: float | None = None
    correct_consistency_rate: float | None = None
    groups: list[RepeatConsistencyGroup] = Field(default_factory=list)


class LatencyStats(BaseModel):
    """Median and p95 fresh-request latency telemetry summary."""

    sample_size: int
    excluded_cached_or_non_live: int
    median_ms: float | None = None
    p95_ms: float | None = None
    min_ms: float | None = None
    max_ms: float | None = None
    note: str


class TokenUsageStats(BaseModel):
    """Aggregate token telemetry where reported by provider metadata."""

    sample_size: int
    missing_telemetry_count: int
    mean_prompt_tokens: float | None = None
    mean_completion_tokens: float | None = None
    mean_total_tokens: float | None = None
    total_tokens_sum: int | None = None


class ModelFingerprintProfile(BaseModel):
    """Complete Behavioral DNA profile scoped to a specific returned model identity."""

    model_identity_key: str
    provider: ProviderId
    requested_model_id: str
    returned_model_id: str | None = None
    version_warnings: list[str] = Field(default_factory=list)
    sample_warnings: list[str] = Field(default_factory=list)
    dimensions: dict[str, MetricStat]
    matched_mutation_overall: MatchedPairBreakdown
    mutation_by_family: list[MatchedPairBreakdown] = Field(default_factory=list)
    mutation_by_severity: list[MatchedPairBreakdown] = Field(default_factory=list)
    consistency: ConsistencySummary
    latency: LatencyStats
    token_usage: TokenUsageStats


class FailureRepresentativeExample(BaseModel):
    """Traceable raw evidence link for a categorized behavioral failure."""

    evaluation_result_id: str
    execution_result_id: str
    item_id: str
    source_case_id: str
    mutation_id: str | None = None
    original_prompt: str
    mutated_prompt: str | None = None
    expected_outcome: dict[str, Any]
    observed_raw_response: str | None = None
    observed_evidence: dict[str, Any]
    reason_codes: list[str]
    explanation: str
    checks: list[dict[str, Any]] = Field(default_factory=list)


class FailureGroupSchema(BaseModel):
    """Deterministic grouping of behavioral failures with denominators and raw examples."""

    group_id: str
    failure_category: FailureCategory
    provider: ProviderId
    model_id: str
    returned_model_id: str | None = None
    test_category: str
    mutation_family: str | None = None
    severity: int | None = None
    primary_reason_code: str
    frequency: int
    denominator: int
    failure_rate: float | None = None
    affected_case_ids: list[str] = Field(default_factory=list)
    examples: list[FailureRepresentativeExample] = Field(default_factory=list)


class OperationalExclusionSummary(BaseModel):
    """Non-behavioral execution/telemetry issues kept strictly separate from model failures."""

    execution_error_count: int
    uncertain_count: int
    skipped_count: int
    not_evaluable_count: int
    sample_records: list[dict[str, Any]] = Field(default_factory=list)


class AnalyzeFingerprintRequest(BaseModel):
    """Parameters for computing or retrieving a persisted Behavioral DNA analysis."""

    evaluator_version: str | None = Field(default=None, max_length=64)
    eval_run_id: str | None = Field(default=None, max_length=80)
    methodology_version: str = Field(default="fingerprint_v1", min_length=2, max_length=64)
    include_confounded: bool = False


class FingerprintAnalysisSummary(BaseModel):
    """Header metadata for a stored Behavioral DNA analysis."""

    id: str
    run_id: str
    eval_run_id: str
    experiment_id: str
    evaluator_version: str
    methodology_version: str
    include_confounded: bool
    config_hash: str
    model_count: int
    failure_group_count: int
    reused_existing: bool = False
    created_at: datetime


class FingerprintAnalysisDetail(FingerprintAnalysisSummary):
    """Full reproducible Behavioral DNA report and failure breakdown."""

    suite_id: str
    specification_revision: int
    warnings: list[str] = Field(default_factory=list)
    models: list[ModelFingerprintProfile]
    failure_groups: list[FailureGroupSchema]
    operational_exclusions: OperationalExclusionSummary


class ExperimentFingerprintsResponse(BaseModel):
    """Historical and latest Behavioral DNA analyses for an experiment or run."""

    analyses: list[FingerprintAnalysisDetail] = Field(default_factory=list)
    history: list[FingerprintAnalysisSummary] = Field(default_factory=list)


class FailureGroupsResponse(BaseModel):
    """Filtered failure groups response for Failure Inspector."""

    analysis_id: str
    total_groups: int
    groups: list[FailureGroupSchema]
    operational_exclusions: OperationalExclusionSummary
