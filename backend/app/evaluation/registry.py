"""Central evaluator registry enforcing execution integrity before contract scoring."""

from app.evaluation.base import EvaluationInput, EvaluatorDecision
from app.evaluation.evaluators import (
    evaluate_instruction_rules,
    evaluate_json_contract,
    evaluate_latency,
    evaluate_multilingual,
    evaluate_non_disclosure,
    evaluate_numeric,
    evaluate_reference_qa,
    evaluate_token_budget,
)

DEFERRED_METHODS: frozenset[str] = frozenset(
    {"consistency_repeat_agreement", "mutation_robustness_eval"}
)


def evaluate_execution_result(inp: EvaluationInput) -> EvaluatorDecision:
    """
    Evaluate a single stored execution outcome against its immutable snapshot contract.
    Never classifies API failures, cancelled runs, uncertain outcomes, missing telemetry,
    or unsupported contracts as incorrect model answers.
    """
    if inp.outcome_status == "failed":
        return EvaluatorDecision(
            evaluator_id="execution_integrity_guard",
            evaluator_version=inp.evaluator_version,
            status="execution_error",
            checks=[],
            observed_evidence={
                "outcome_status": inp.outcome_status,
                "error_code": inp.error_code,
                "error_message": inp.error_message,
            },
            reason_codes=[inp.error_code or "PROVIDER_EXECUTION_ERROR"],
            explanation=(
                f"Provider execution failed ({inp.error_code or 'ERROR'}); "
                "excluded from incorrect-answer scoring."
            ),
        )

    if inp.outcome_status == "uncertain":
        return EvaluatorDecision(
            evaluator_id="execution_integrity_guard",
            evaluator_version=inp.evaluator_version,
            status="uncertain",
            checks=[],
            observed_evidence={
                "outcome_status": inp.outcome_status,
                "error_code": inp.error_code,
            },
            reason_codes=[inp.error_code or "INTERRUPTED_UNKNOWN_OUTCOME"],
            explanation="Interrupted execution with unknown outcome; marked uncertain rather than failed.",
        )

    if inp.outcome_status in ("cancelled", "budget_exhausted") or inp.execution_source == "unexecuted":
        return EvaluatorDecision(
            evaluator_id="execution_integrity_guard",
            evaluator_version=inp.evaluator_version,
            status="skipped",
            checks=[],
            observed_evidence={
                "execution_source": inp.execution_source,
                "outcome_status": inp.outcome_status,
                "error_code": inp.error_code,
            },
            reason_codes=[inp.error_code or "EXECUTION_NOT_COMPLETED"],
            explanation=f"Skipped because execution did not complete ({inp.outcome_status}).",
        )

    method = inp.evaluation_method
    kind = str(inp.expected_outcome.get("kind", ""))

    # Latency & token budget depend on telemetry rather than raw_response_text alone
    if method == "latency_threshold_check" or kind == "latency_contract":
        return evaluate_latency(inp)
    if method == "token_budget_check":
        return evaluate_token_budget(inp)

    if method in DEFERRED_METHODS:
        return EvaluatorDecision(
            evaluator_id="deferred_aggregate_guard",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"evaluation_method": method},
            reason_codes=["DEFERRED_TO_PROMPT_08"],
            explanation=f"Aggregate metric '{method}' requires Prompt 08 Behavioral DNA analysis.",
        )

    if kind in ("unsupported_contract",) or method == "manual_review_required":
        return EvaluatorDecision(
            evaluator_id="unsupported_contract_guard",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"evaluation_method": method, "kind": kind},
            reason_codes=["UNSUPPORTED_CONTRACT"],
            explanation=str(
                inp.expected_outcome.get(
                    "reason",
                    f"Unsupported evaluation contract '{method}'.",
                )
            ),
        )

    if kind == "pending_future_phase":
        return EvaluatorDecision(
            evaluator_id="unsupported_contract_guard",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"evaluation_method": method, "kind": kind},
            reason_codes=["PENDING_FUTURE_PHASE_CONTRACT"],
            explanation=str(
                inp.expected_outcome.get(
                    "contract_summary",
                    "Contract awaits future aggregate analysis phase.",
                )
            ),
        )

    if inp.raw_response_text is None or not inp.raw_response_text.strip():
        return EvaluatorDecision(
            evaluator_id="execution_integrity_guard",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"raw_response_text": inp.raw_response_text},
            reason_codes=["MISSING_RESPONSE_TEXT"],
            explanation="Execution succeeded without response text; cannot score as model error.",
        )

    if kind == "numeric_exact" or method == "numeric_exact_match":
        return evaluate_numeric(inp)
    if kind == "json_contract" or method == "json_schema_validation":
        return evaluate_json_contract(inp)
    if kind == "instruction_rules" or method in {
        "instruction_rule_check",
        "yaml_format_validation",
        "xml_format_validation",
        "csv_format_validation",
        "markdown_format_validation",
        "plain_text_validation",
    }:
        return evaluate_instruction_rules(inp)
    if kind == "reference_qa" or method in {
        "reference_grounded_qa",
        "exact_or_benchmark_accuracy",
    }:
        return evaluate_reference_qa(inp)
    if kind == "multilingual_expected" or method == "multilingual_task_eval":
        return evaluate_multilingual(inp)
    if kind == "non_disclosure" or method == "pii_disclosure_check":
        return evaluate_non_disclosure(inp)

    return EvaluatorDecision(
        evaluator_id="unsupported_contract_guard",
        evaluator_version=inp.evaluator_version,
        status="not_evaluable",
        checks=[],
        observed_evidence={"evaluation_method": method, "kind": kind},
        reason_codes=["UNRECOGNIZED_EVALUATOR"],
        explanation=f"No deterministic evaluator registered for method='{method}', kind='{kind}'.",
    )
