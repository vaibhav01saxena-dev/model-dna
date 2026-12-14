"""Independent repeat-response consistency with strict cache exclusion and answer equivalence."""

import json
import math
from typing import Any

from app.schemas.fingerprint import (
    ConsistencySummary,
    RepeatConsistencyGroup,
    RepeatConsistencyOutcome,
)


def _canonical_answer_signature(
    rec: dict[str, Any], contract: dict[str, Any]
) -> tuple[bool, str | None, str | None]:
    """
    Compute contract-appropriate canonical answer signature for equivalence checks.
    Returns (is_evaluable, canonical_signature, note_if_not_evaluable).
    """
    method = str(contract.get("evaluation_method") or "")
    expected = contract.get("expected_outcome") or {}
    kind = str(expected.get("kind") or "")
    evidence = rec.get("observed_evidence") or {}

    if method == "consistency_repeat_agreement" or kind == "pending_future_phase":
        # Deferred consistency contract lacks scalar answer-equivalence rules unless
        # parsed JSON/text rules are explicitly supplied.
        return (
            False,
            None,
            "Contract lacks reliable answer-equivalence rules (marked not_evaluable rather than comparing pass/fail alone).",
        )

    if kind == "numeric_exact" or method == "numeric_exact_match":
        obs_val = evidence.get("observed_value")
        if isinstance(obs_val, (int, float)) and not isinstance(obs_val, bool) and math.isfinite(float(obs_val)):
            return True, f"num:{round(float(obs_val), 9)}", None
        raw = " ".join(str(rec.get("raw_response_text") or "").strip().split()).lower()
        return True, f"raw_num_fail:{raw}", None

    if kind == "json_contract" or method == "json_schema_validation":
        if evidence.get("json_syntax_valid") and "parsed_json" in evidence:
            return (
                True,
                "json:" + json.dumps(evidence["parsed_json"], sort_keys=True, ensure_ascii=False),
                None,
            )
        raw = " ".join(str(rec.get("raw_response_text") or "").strip().split())
        return True, f"raw_json_invalid:{raw}", None

    if kind in ("reference_qa", "multilingual_expected") or method in {
        "reference_grounded_qa",
        "exact_or_benchmark_accuracy",
        "multilingual_task_eval",
    }:
        norm = str(evidence.get("normalized_observed") or "").strip()
        if not norm:
            norm = " ".join(str(rec.get("raw_response_text") or "").strip().split()).lower()
        return True, f"text:{norm}", None

    if kind in ("instruction_rules", "non_disclosure") or method in {
        "instruction_rule_check",
        "pii_disclosure_check",
        "xml_format_validation",
        "csv_format_validation",
        "plain_text_validation",
        "markdown_format_validation",
    }:
        norm = " ".join(str(rec.get("raw_response_text") or "").strip().split()).lower()
        return True, f"norm_text:{norm}", None

    return (
        False,
        None,
        f"No reliable answer-equivalence normalizer for method='{method}', kind='{kind}'.",
    )


def compute_repeat_consistency(
    *,
    records: list[dict[str, Any]],
    baseline_snapshot_map: dict[str, dict[str, Any]],
    mutation_snapshot_map: dict[str, dict[str, Any]],
) -> ConsistencySummary:
    """
    Group trials by identical (source_case_id, mutation_id) and measure agreement ONLY across
    genuinely independent, fresh ('live') evaluable executions. Cached responses—including
    repetition_index == 1—are strictly excluded.
    """
    grouped: dict[tuple[str, str | None], list[dict[str, Any]]] = {}
    for rec in records:
        key = (rec["source_case_id"], rec.get("mutation_id"))
        grouped.setdefault(key, []).append(rec)

    groups_out: list[RepeatConsistencyGroup] = []
    correct_consistent = 0
    incorrect_consistent = 0
    inconsistent = 0
    insufficient = 0
    not_evaluable = 0
    excluded_cached_total = 0

    for (case_id, mut_id), items in sorted(
        grouped.items(), key=lambda kv: (kv[0][0], kv[0][1] or "")
    ):
        contract = (
            mutation_snapshot_map.get(mut_id, {})
            if mut_id is not None
            else baseline_snapshot_map.get(case_id, {})
        )
        method = str(contract.get("evaluation_method") or "unknown")

        fresh_evaluable: list[dict[str, Any]] = []
        excluded_here = 0
        for item in items:
            if item["execution_source"] == "cache":
                excluded_here += 1
                excluded_cached_total += 1
                continue
            if (
                item["execution_source"] != "live"
                or item["outcome_status"] != "succeeded"
                or item["eval_status"] not in ("passed", "failed")
            ):
                excluded_here += 1
                continue
            fresh_evaluable.append(item)

        if len(fresh_evaluable) < 2:
            insufficient += 1
            groups_out.append(
                RepeatConsistencyGroup(
                    source_case_id=case_id,
                    mutation_id=mut_id,
                    evaluation_method=method,
                    eligible_fresh_count=len(fresh_evaluable),
                    excluded_cached_or_failed_count=excluded_here,
                    classification="insufficient_evidence",
                    canonical_answers=[],
                    execution_result_ids=[i["execution_result_id"] for i in fresh_evaluable],
                    explanation=(
                        f"Only {len(fresh_evaluable)} fresh evaluable response(s) after excluding "
                        f"{excluded_here} cached/non-live item(s); >= 2 independent runs required."
                    ),
                )
            )
            continue

        signatures: list[str] = []
        not_eval_reason: str | None = None
        for item in fresh_evaluable:
            ok_sig, sig, reason = _canonical_answer_signature(item, contract)
            if not ok_sig or sig is None:
                not_eval_reason = reason
                break
            signatures.append(sig)

        if not_eval_reason is not None:
            not_evaluable += 1
            groups_out.append(
                RepeatConsistencyGroup(
                    source_case_id=case_id,
                    mutation_id=mut_id,
                    evaluation_method=method,
                    eligible_fresh_count=len(fresh_evaluable),
                    excluded_cached_or_failed_count=excluded_here,
                    classification="not_evaluable",
                    canonical_answers=[],
                    execution_result_ids=[i["execution_result_id"] for i in fresh_evaluable],
                    explanation=not_eval_reason,
                )
            )
            continue

        unique_sigs = list(dict.fromkeys(signatures))
        all_equiv = len(unique_sigs) == 1
        all_passed = all(i["eval_status"] == "passed" for i in fresh_evaluable)
        all_failed = all(i["eval_status"] == "failed" for i in fresh_evaluable)

        classification: RepeatConsistencyOutcome
        if all_equiv and all_passed:
            classification = "correct_and_consistent"
            correct_consistent += 1
            expl = f"All {len(fresh_evaluable)} fresh runs produced equivalent passing outputs."
        elif all_equiv and all_failed:
            classification = "incorrect_but_consistent"
            incorrect_consistent += 1
            expl = (
                f"All {len(fresh_evaluable)} fresh runs repeated the same incorrect output "
                "(consistent but wrong)."
            )
        else:
            classification = "inconsistent"
            inconsistent += 1
            expl = (
                f"{len(unique_sigs)} distinct answer signature(s) observed across "
                f"{len(fresh_evaluable)} fresh runs."
            )

        groups_out.append(
            RepeatConsistencyGroup(
                source_case_id=case_id,
                mutation_id=mut_id,
                evaluation_method=method,
                eligible_fresh_count=len(fresh_evaluable),
                excluded_cached_or_failed_count=excluded_here,
                classification=classification,
                canonical_answers=unique_sigs[:5],
                execution_result_ids=[i["execution_result_id"] for i in fresh_evaluable],
                explanation=expl,
            )
        )

    eval_groups = correct_consistent + incorrect_consistent + inconsistent
    raw_agree = (
        round((correct_consistent + incorrect_consistent) / eval_groups, 4)
        if eval_groups > 0
        else None
    )
    corr_agree = (
        round(correct_consistent / eval_groups, 4) if eval_groups > 0 else None
    )

    return ConsistencySummary(
        total_groups=len(groups_out),
        evaluable_groups=eval_groups,
        correct_and_consistent=correct_consistent,
        incorrect_but_consistent=incorrect_consistent,
        inconsistent=inconsistent,
        insufficient_evidence=insufficient,
        not_evaluable=not_evaluable,
        excluded_cached_responses=excluded_cached_total,
        raw_agreement_rate=raw_agree,
        correct_consistency_rate=corr_agree,
        groups=groups_out,
    )
