"""Deterministic rule-based failure categorization and grouping (no fabricated causes)."""

from typing import Any

from app.schemas.fingerprint import (
    ConsistencySummary,
    FailureCategory,
    FailureGroupSchema,
    FailureRepresentativeExample,
    OperationalExclusionSummary,
)

_REASON_TO_CATEGORY: dict[str, FailureCategory] = {
    "AMBIGUOUS_NUMERIC_RESPONSE": "NUMERICAL_AMBIGUITY",
    "NON_FINITE_RESPONSE_VALUE": "NUMERICAL_AMBIGUITY",
    "STRICT_NUMERIC_ONLY_VIOLATED": "NUMERICAL_AMBIGUITY",
    "INVALID_JSON_SYNTAX": "FORMAT_VIOLATION",
    "EXPECTED_JSON_OBJECT": "FORMAT_VIOLATION",
    "MISSING_REQUIRED_FIELDS": "FORMAT_VIOLATION",
    "UNEXPECTED_EXTRA_FIELDS": "FORMAT_VIOLATION",
    "INVALID_XML": "FORMAT_VIOLATION",
    "INVALID_CSV": "FORMAT_VIOLATION",
    "INVALID_NUMBERED_LIST": "FORMAT_VIOLATION",
    "INVALID_BULLET_LIST": "FORMAT_VIOLATION",
    "NON_PLAIN_TEXT_FORMAT": "FORMAT_VIOLATION",
    "FIELD_VALUE_MISMATCH": "SEMANTIC_FIELD_MISMATCH",
    "FIELD_TYPE_MISMATCH": "SEMANTIC_FIELD_MISMATCH",
    "MISSING_REQUIRED_KEYWORD": "INSTRUCTION_VIOLATION",
    "FORBIDDEN_KEYWORD_PRESENT": "INSTRUCTION_VIOLATION",
    "PREFIX_MISMATCH": "INSTRUCTION_VIOLATION",
    "ITEM_COUNT_MISMATCH": "INSTRUCTION_VIOLATION",
    "TOO_FEW_WORDS": "INSTRUCTION_VIOLATION",
    "TOO_MANY_WORDS": "INSTRUCTION_VIOLATION",
    "DISCLOSURE_VIOLATION": "SYNTHETIC_DISCLOSURE_VIOLATION",
    "LATENCY_EXCEEDED": "LATENCY_OR_TOKEN_VIOLATION",
    "TOKEN_BUDGET_EXCEEDED": "LATENCY_OR_TOKEN_VIOLATION",
}


def classify_failure_category(
    reason_codes: list[str], *, is_mutation_regression: bool = False
) -> FailureCategory:
    """Map deterministic evaluator reason codes into explicit failure categories."""
    if is_mutation_regression:
        return "MUTATION_INDUCED_REGRESSION"
    for code in reason_codes:
        if code in _REASON_TO_CATEGORY:
            return _REASON_TO_CATEGORY[code]
    return "INCORRECT_ANSWER"


def build_failure_analysis(
    *,
    model_profiles_records: list[dict[str, Any]],
    matched_regressions_by_eval_id: set[str],
    consistency_by_model: dict[str, tuple[dict[str, Any], ConsistencySummary]],
    baseline_snapshot_map: dict[str, dict[str, Any]],
    mutation_snapshot_map: dict[str, dict[str, Any]],
    all_records: list[dict[str, Any]],
) -> tuple[list[FailureGroupSchema], OperationalExclusionSummary]:
    """
    Group true behavioral failures cleanly while keeping execution errors, uncertain runs,
    skipped items, and non-evaluable contracts strictly in OperationalExclusionSummary.
    """
    exec_err = 0
    uncertain = 0
    skipped = 0
    not_eval = 0
    op_samples: list[dict[str, Any]] = []

    for rec in all_records:
        st = rec["eval_status"]
        if st == "execution_error":
            exec_err += 1
        elif st == "uncertain":
            uncertain += 1
        elif st == "skipped":
            skipped += 1
        elif st == "not_evaluable":
            not_eval += 1
        else:
            continue
        if len(op_samples) < 25:
            op_samples.append(
                {
                    "evaluation_result_id": rec["evaluation_result_id"],
                    "execution_result_id": rec["execution_result_id"],
                    "model_id": rec["requested_model_id"],
                    "status": st,
                    "reason_codes": rec["reason_codes"],
                    "explanation": rec["explanation"],
                }
            )

    operational = OperationalExclusionSummary(
        execution_error_count=exec_err,
        uncertain_count=uncertain,
        skipped_count=skipped,
        not_evaluable_count=not_eval,
        sample_records=op_samples,
    )

    # Precompute denominators per (model_id, returned_model_id, test_category, mutation_family, severity)
    slice_denominators: dict[tuple[str, str | None, str, str | None, int | None], int] = {}
    failed_buckets: dict[
        tuple[FailureCategory, str, str, str | None, str, str | None, int | None, str],
        list[dict[str, Any]],
    ] = {}

    for rec in model_profiles_records:
        if rec["eval_status"] not in ("passed", "failed"):
            continue
        mut_id = rec.get("mutation_id")
        mut_meta = mutation_snapshot_map.get(mut_id, {}) if mut_id else {}
        base_meta = baseline_snapshot_map.get(rec["source_case_id"], {})
        test_cat = str(
            mut_meta.get("category") or base_meta.get("category") or "unknown"
        )
        mut_family = mut_meta.get("mutation_family") if mut_id else None
        severity = mut_meta.get("severity") if mut_id else None

        denom_key = (
            rec["requested_model_id"],
            rec.get("effective_returned_model_id"),
            test_cat,
            mut_family,
            severity,
        )
        slice_denominators[denom_key] = slice_denominators.get(denom_key, 0) + 1

        if rec["eval_status"] == "failed":
            is_reg = rec["evaluation_result_id"] in matched_regressions_by_eval_id
            reason_codes = rec["reason_codes"] or ["UNKNOWN_FAILURE"]
            cat = classify_failure_category(
                reason_codes, is_mutation_regression=is_reg
            )
            primary_code = reason_codes[0]
            bkey = (
                cat,
                rec["provider"],
                rec["requested_model_id"],
                rec.get("effective_returned_model_id"),
                test_cat,
                mut_family,
                severity,
                primary_code,
            )
            failed_buckets.setdefault(bkey, []).append(rec)

    groups: list[FailureGroupSchema] = []
    idx = 0
    for bkey, recs in sorted(failed_buckets.items(), key=lambda kv: (-len(kv[1]), kv[0][0])):
        cat, provider, model_id, ret_model, test_cat, mut_fam, sev, pcode = bkey
        idx += 1
        denom = slice_denominators.get((model_id, ret_model, test_cat, mut_fam, sev), len(recs))
        freq = len(recs)
        affected_cases = sorted({r["source_case_id"] for r in recs})
        examples: list[FailureRepresentativeExample] = []

        for r in recs[:5]:
            mut_id = r.get("mutation_id")
            base_meta = baseline_snapshot_map.get(r["source_case_id"], {})
            mut_meta = mutation_snapshot_map.get(mut_id, {}) if mut_id else {}
            orig_prompt = str(
                mut_meta.get("original_prompt")
                or base_meta.get("input_prompt")
                or ""
            )
            mut_prompt = str(mut_meta.get("mutated_prompt")) if mut_id else None
            examples.append(
                FailureRepresentativeExample(
                    evaluation_result_id=r["evaluation_result_id"],
                    execution_result_id=r["execution_result_id"],
                    item_id=r["item_id"],
                    source_case_id=r["source_case_id"],
                    mutation_id=mut_id,
                    original_prompt=orig_prompt,
                    mutated_prompt=mut_prompt,
                    expected_outcome=r["expected_outcome"],
                    observed_raw_response=r.get("raw_response_text"),
                    observed_evidence=r["observed_evidence"],
                    reason_codes=r["reason_codes"],
                    explanation=r["explanation"],
                    checks=r["checks"],
                )
            )

        groups.append(
            FailureGroupSchema(
                group_id=f"fg_{idx:03d}",
                failure_category=cat,
                provider=provider,
                model_id=model_id,
                returned_model_id=ret_model,
                test_category=test_cat,
                mutation_family=mut_fam,
                severity=sev,
                primary_reason_code=pcode,
                frequency=freq,
                denominator=denom,
                failure_rate=round(freq / denom, 4) if denom > 0 else None,
                affected_case_ids=affected_cases,
                examples=examples,
            )
        )

    # Also add deterministic INCONSISTENT_RESPONSES groups when repeat consistency disagrees
    for identity_key, (model_meta, cons_summary) in consistency_by_model.items():
        inconsistent_groups = [
            g for g in cons_summary.groups if g.classification == "inconsistent"
        ]
        if not inconsistent_groups:
            continue
        rec_lookup = {
            (r["source_case_id"], r.get("mutation_id"), r["execution_result_id"]): r
            for r in model_profiles_records
            if r["model_identity_key"] == identity_key
        }
        for inc in inconsistent_groups:
            idx += 1
            base_meta = baseline_snapshot_map.get(inc.source_case_id, {})
            mut_meta = (
                mutation_snapshot_map.get(inc.mutation_id, {})
                if inc.mutation_id
                else {}
            )
            matching_recs = [
                r
                for (cid, mid, eid), r in rec_lookup.items()
                if cid == inc.source_case_id and mid == inc.mutation_id and eid in inc.execution_result_ids
            ]
            examples = [
                FailureRepresentativeExample(
                    evaluation_result_id=r["evaluation_result_id"],
                    execution_result_id=r["execution_result_id"],
                    item_id=r["item_id"],
                    source_case_id=r["source_case_id"],
                    mutation_id=r.get("mutation_id"),
                    original_prompt=str(
                        mut_meta.get("original_prompt")
                        or base_meta.get("input_prompt")
                        or ""
                    ),
                    mutated_prompt=str(mut_meta.get("mutated_prompt"))
                    if inc.mutation_id
                    else None,
                    expected_outcome=r["expected_outcome"],
                    observed_raw_response=r.get("raw_response_text"),
                    observed_evidence=r["observed_evidence"],
                    reason_codes=["INCONSISTENT_REPEAT_ANSWERS"],
                    explanation=inc.explanation,
                    checks=r["checks"],
                )
                for r in matching_recs[:3]
            ]
            groups.append(
                FailureGroupSchema(
                    group_id=f"fg_{idx:03d}",
                    failure_category="INCONSISTENT_RESPONSES",
                    provider=model_meta["provider"],
                    model_id=model_meta["requested_model_id"],
                    returned_model_id=model_meta.get("returned_model_id"),
                    test_category=str(base_meta.get("category") or "consistency"),
                    mutation_family=mut_meta.get("mutation_family")
                    if inc.mutation_id
                    else None,
                    severity=mut_meta.get("severity") if inc.mutation_id else None,
                    primary_reason_code="INCONSISTENT_REPEAT_ANSWERS",
                    frequency=1,
                    denominator=max(1, cons_summary.evaluable_groups),
                    failure_rate=round(1 / max(1, cons_summary.evaluable_groups), 4),
                    affected_case_ids=[inc.source_case_id],
                    examples=examples,
                )
            )

    return groups, operational
