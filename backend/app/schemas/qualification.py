"""Pydantic schemas for constraint-based model qualification and decision reports."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.providers import ProviderId

RequirementStatus = Literal[
    "satisfied",
    "violated",
    "inconclusive",
    "not_evaluated",
]

QualificationStatus = Literal[
    "qualified",
    "disqualified",
    "inconclusive",
    "not_evaluated",
]


class QualificationPolicyConfig(BaseModel):
    """Explicit user-configured qualification rules and optional soft preference weights."""

    name: str = Field(default="default_strict_policy", min_length=2, max_length=80)
    min_samples_per_requirement: int = Field(default=1, ge=1, le=50)
    min_latency_samples: int = Field(default=1, ge=1, le=50)
    min_evidence_coverage: float = Field(default=0.5, gt=0.0, le=1.0)
    require_correct_consistency: bool = True
    latency_percentile: Literal["p95", "median"] = "p95"
    include_confounded_mutations: bool = False
    # Optional per-specification constraint override (e.g. force soft -> hard)
    constraint_overrides: dict[str, Literal["hard", "soft"]] = Field(
        default_factory=dict
    )
    # Explicit positive preference weights over comparable metrics (never invented!)
    soft_preferences: dict[str, float] = Field(default_factory=dict)


class CreateQualificationRequest(BaseModel):
    """Request to run deterministic qualification over a persisted Behavioral DNA analysis."""

    analysis_id: str | None = Field(default=None, max_length=80)
    run_id: str | None = Field(default=None, max_length=80)
    policy: QualificationPolicyConfig = Field(default_factory=QualificationPolicyConfig)
    methodology_version: str = Field(default="qualification_v1", min_length=2, max_length=64)
    evidence_origin_label: Literal[
        "synthetic_or_mocked_demo",
        "local_recorded_experiment",
    ] = "synthetic_or_mocked_demo"


class RequirementOutcome(BaseModel):
    """Individual requirement verification outcome with full traceability."""

    specification_id: str
    requirement_description: str
    category: str
    constraint_type: Literal["hard", "soft"]
    operator: str | None = None
    expected_threshold: float | str | None = None
    expected_unit: str | None = None
    observed_value: float | str | None = None
    observed_unit: str | None = None
    sample_size: int = 0
    evidence_coverage: float | None = None
    status: RequirementStatus
    reason_code: str
    explanation: str
    exclusions: list[str] = Field(default_factory=list)
    supporting_evidence: dict[str, Any] = Field(default_factory=dict)


class PreferenceContribution(BaseModel):
    """Documented weighted preference calculation for one metric on a qualified model."""

    metric_key: str
    label: str
    direction: Literal["higher_is_better", "lower_is_better"]
    raw_value: float | None = None
    normalized_score: float | None = None
    explicit_weight: float
    effective_weight: float = 0.0
    weighted_contribution: float = 0.0
    available: bool = True
    formula: str


class ModelQualificationDecision(BaseModel):
    """Complete qualification verdict and evidence breakdown for one model identity."""

    model_identity_key: str
    provider: ProviderId
    requested_model_id: str
    returned_model_id: str | None = None
    qualification_status: QualificationStatus
    qualified: bool
    hard_satisfied_count: int
    hard_violated_count: int
    hard_inconclusive_count: int
    hard_not_evaluated_count: int
    soft_satisfied_count: int
    soft_violated_count: int
    composite_preference_score: float | None = None
    rank: int | None = None
    is_tied_top: bool = False
    requirement_outcomes: list[RequirementOutcome]
    hard_violations: list[str] = Field(default_factory=list)
    missing_evidence_reasons: list[str] = Field(default_factory=list)
    preference_contributions: list[PreferenceContribution] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    explanation: str
    limitations: str


class QualificationReportSummary(BaseModel):
    """Header metadata for a stored qualification report."""

    id: str
    experiment_id: str
    run_id: str
    eval_run_id: str
    analysis_id: str
    policy_id: str
    policy_name: str
    policy_hash: str
    specification_revision: int
    evaluator_version: str
    fingerprint_methodology_version: str
    qualification_methodology_version: str
    evidence_origin_label: str
    qualified_count: int
    disqualified_count: int
    inconclusive_count: int
    not_evaluated_count: int
    recommended_model_keys: list[str] = Field(default_factory=list)
    reused_existing: bool = False
    created_at: datetime


class QualificationReportDetail(QualificationReportSummary):
    """Full reproducible Model Qualification decision report."""

    policy: QualificationPolicyConfig
    approved_specifications: list[dict[str, Any]]
    ranking_status: Literal[
        "ranked_by_preferences",
        "no_weights_configured",
        "no_qualified_models",
        "incomparable_populations",
    ]
    is_tie: bool = False
    recommendation_summary: str
    global_warnings: list[str] = Field(default_factory=list)
    decisions: list[ModelQualificationDecision]


class ExperimentQualificationsResponse(BaseModel):
    """Persisted qualification reports for an experiment."""

    reports: list[QualificationReportDetail] = Field(default_factory=list)
    history: list[QualificationReportSummary] = Field(default_factory=list)


class QualificationComparisonResponse(BaseModel):
    """Side-by-side comparison of historical qualification reports."""

    reports: list[QualificationReportSummary]
    model_status_matrix: dict[str, dict[str, QualificationStatus]]
    notes: list[str] = Field(default_factory=list)
