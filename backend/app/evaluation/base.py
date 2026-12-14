"""Base types and deterministic contract hashing for offline response evaluation."""

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from app.schemas.evaluation import EvaluationCheckResult, EvaluationStatus

DEFAULT_EVALUATOR_ENGINE_VERSION = "eval_engine_v1"


@dataclass(frozen=True)
class EvaluationInput:
    """Normalized execution + immutable snapshot inputs for offline evaluation."""

    execution_result_id: str
    run_id: str
    item_id: str
    experiment_id: str
    source_case_id: str
    mutation_id: str | None
    snapshot_case_hash: str
    provider: str
    model_id: str
    execution_source: str
    outcome_status: str
    raw_response_text: str | None
    latency_ms: float | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    error_code: str | None
    error_message: str | None
    evaluation_method: str
    expected_outcome: dict[str, Any]
    evaluation_parameters: dict[str, Any] = field(default_factory=dict)
    comparison_rules: dict[str, Any] = field(default_factory=dict)
    reference_context: str | None = None
    ground_truth_provenance: str = "curated_manually_authored"
    evaluator_version: str = DEFAULT_EVALUATOR_ENGINE_VERSION


@dataclass(frozen=True)
class EvaluatorDecision:
    """Deterministic output produced by an individual evaluator."""

    evaluator_id: str
    evaluator_version: str
    status: EvaluationStatus
    checks: list[EvaluationCheckResult]
    observed_evidence: dict[str, Any]
    reason_codes: list[str]
    explanation: str


def compute_contract_hash(
    *,
    evaluation_method: str,
    expected_outcome: dict[str, Any],
    evaluation_parameters: dict[str, Any],
    comparison_rules: dict[str, Any],
    reference_context: str | None,
) -> str:
    """Compute canonical SHA-256 hash of the immutable evaluation contract."""
    canonical = json.dumps(
        {
            "evaluation_method": evaluation_method,
            "expected_outcome": expected_outcome,
            "evaluation_parameters": evaluation_parameters,
            "comparison_rules": comparison_rules,
            "reference_context": reference_context or "",
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
