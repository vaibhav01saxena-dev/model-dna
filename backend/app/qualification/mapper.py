"""Map approved MindCompiler requirements to requirement-specific experimental evidence."""

import math
from typing import Any, Literal

from app.schemas.fingerprint import ModelFingerprintProfile
from app.schemas.qualification import QualificationPolicyConfig, RequirementOutcome


def _compare_threshold(
    observed: float,
    operator: str,
    target: float,
    target_max: float | None = None,
) -> bool:
    op = operator.lower().strip()
    if op == "lte":
        return observed <= target + 1e-9
    if op == "lt":
        return observed < target - 1e-9
    if op == "gte":
        return observed >= target - 1e-9
    if op == "gt":
        return observed > target + 1e-9
    if op == "eq":
        return math.isclose(observed, target, rel_tol=0.0, abs_tol=1e-6)
    if op == "neq":
        return not math.isclose(observed, target, rel_tol=0.0, abs_tol=1e-6)
    if op == "between" and target_max is not None:
        return (target - 1e-9) <= observed <= (target_max + 1e-9)
    raise ValueError(f"Unsupported threshold comparison operator '{operator}'")


_CATEGORY_COMPATIBLE_METHODS: dict[str, set[str]] = {
    "correctness": {
        "exact_or_benchmark_accuracy",
        "numeric_exact_match",
        "reference_grounded_qa",
    },
    "structured_output": {
        "json_schema_validation",
        "xml_format_validation",
        "csv_format_validation",
        "yaml_format_validation",
    },
    "instruction_following": {
        "instruction_rule_check",
        "plain_text_validation",
        "markdown_format_validation",
    },
    "multilingual": {"multilingual_task_eval"},
    "privacy": {"pii_disclosure_check"},
}


def _select_spec_records(
    *,
    spec: dict[str, Any],
    records: list[dict[str, Any]],
    baseline_snapshot_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Select primary baseline records explicitly scoped to `spec['id']` (or unambiguously matching
    compatible category/method when synthetic snapshot cases omit specification_ids).
    """
    spec_id = str(spec["id"])
    spec_cat = str(spec["category"])
    spec_method = str(spec.get("evaluation_method") or "")
    compatible_methods = _CATEGORY_COMPATIBLE_METHODS.get(spec_cat, set())

    primary = [
        r
        for r in records
        if r.get("mutation_id") is None and int(r.get("repetition_index", 1)) == 1
    ]
    by_explicit_id = [
        r
        for r in primary
        if spec_id in (baseline_snapshot_map.get(r["source_case_id"], {}).get("specification_ids") or [])
    ]
    if by_explicit_id:
        return by_explicit_id

    # Fallback ONLY when snapshot cases omit specification_ids AND evaluation_method is compatible
    matched: list[dict[str, Any]] = []
    for r in primary:
        case_meta = baseline_snapshot_map.get(r["source_case_id"], {})
        if case_meta.get("specification_ids"):
            continue
        case_cat = str(case_meta.get("category") or "")
        case_method = str(case_meta.get("evaluation_method") or "")
        if spec_method and case_method == spec_method:
            matched.append(r)
        elif case_cat == spec_cat and (
            not case_method or not compatible_methods or case_method in compatible_methods
        ):
            matched.append(r)
    return matched


def _normalize_target_percentage(
    target_val: float | str | None, unit: str | None
) -> float | None:
    if not isinstance(target_val, (int, float)) or isinstance(target_val, bool):
        return None
    val = float(target_val)
    if unit == "ratio" or (unit is None and 0.0 < val <= 1.0):
        return val * 100.0
    return val


def evaluate_requirement_for_model(
    *,
    spec: dict[str, Any],
    profile: ModelFingerprintProfile,
    model_records: list[dict[str, Any]],
    baseline_snapshot_map: dict[str, dict[str, Any]],
    policy: QualificationPolicyConfig,
) -> RequirementOutcome:
    """Verify a single approved requirement against requirement-specific model evidence."""
    spec_id = str(spec["id"])
    category = str(spec["category"])
    constraint_type: Literal["hard", "soft"] = policy.constraint_overrides.get(
        spec_id, spec.get("constraint_type", "hard")
    )
    desc = str(spec.get("normalized_description") or spec.get("original_text") or spec_id)
    op = spec.get("operator")
    target_val = spec.get("target_value")
    target_max = spec.get("target_max_value")
    unit = spec.get("unit")

    if category == "custom_unsupported" or spec.get("compilation_status") == "unsupported":
        return RequirementOutcome(
            specification_id=spec_id,
            requirement_description=desc,
            category=category,
            constraint_type=constraint_type,
            operator=op,
            expected_threshold=target_val,
            expected_unit=unit,
            status="inconclusive",
            reason_code="UNSUPPORTED_REQUIREMENT",
            explanation="Requirement has unsupported compilation/evaluation contract; cannot qualify model.",
        )

    # 1. Latency (fresh live telemetry only; lower-is-better)
    if category == "latency":
        if not isinstance(target_val, (int, float)) or not op:
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=target_val,
                expected_unit=unit,
                status="inconclusive",
                reason_code="MISSING_REQUIREMENT_THRESHOLD",
                explanation="Latency requirement lacks numeric threshold or operator.",
            )
        target_ms = (
            float(target_val) * 1000.0
            if (unit or "").lower() in ("s", "sec", "seconds")
            else float(target_val)
        )
        observed_ms = (
            profile.latency.p95_ms
            if policy.latency_percentile == "p95"
            else profile.latency.median_ms
        )
        if profile.latency.sample_size == 0 or observed_ms is None:
            applicable_lat = len(
                _select_spec_records(
                    spec=spec,
                    records=model_records,
                    baseline_snapshot_map=baseline_snapshot_map,
                )
            )
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=target_ms,
                expected_unit="milliseconds",
                sample_size=0,
                evidence_coverage=0.0 if applicable_lat > 0 else None,
                status="not_evaluated" if applicable_lat == 0 and profile.latency.excluded_cached_or_non_live == 0 else "inconclusive",
                reason_code="MISSING_FRESH_LATENCY_TELEMETRY",
                explanation="No fresh live latency telemetry available (cached latency excluded).",
                exclusions=[profile.latency.note],
            )
        if profile.latency.sample_size < policy.min_latency_samples:
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=target_ms,
                expected_unit="milliseconds",
                observed_value=observed_ms,
                observed_unit="milliseconds",
                sample_size=profile.latency.sample_size,
                evidence_coverage=round(
                    profile.latency.sample_size / max(1, policy.min_latency_samples), 4
                ),
                status="inconclusive",
                reason_code="INSUFFICIENT_LATENCY_SAMPLES",
                explanation=(
                    f"Measured {profile.latency.sample_size} live latency sample(s), "
                    f"below required minimum {policy.min_latency_samples}."
                ),
            )
        ok = _compare_threshold(observed_ms, op, target_ms)
        return RequirementOutcome(
            specification_id=spec_id,
            requirement_description=desc,
            category=category,
            constraint_type=constraint_type,
            operator=op,
            expected_threshold=target_ms,
            expected_unit="milliseconds",
            observed_value=observed_ms,
            observed_unit="milliseconds",
            sample_size=profile.latency.sample_size,
            evidence_coverage=1.0,
            status="satisfied" if ok else "violated",
            reason_code="LATENCY_SATISFIED" if ok else "LATENCY_THRESHOLD_VIOLATED",
            explanation=(
                f"Observed {policy.latency_percentile} fresh latency {observed_ms} ms "
                f"{'satisfied' if ok else 'violated'} {op} {target_ms} ms."
            ),
            exclusions=[
                f"{profile.latency.excluded_cached_or_non_live} cached/non-live result(s) excluded."
            ],
            supporting_evidence={
                "median_ms": profile.latency.median_ms,
                "p95_ms": profile.latency.p95_ms,
                "sample_size": profile.latency.sample_size,
            },
        )

    # 2. Token budget / Cost
    if category == "token_cost":
        if (unit or "").lower() in ("usd", "cents", "dollars"):
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=target_val,
                expected_unit=unit,
                status="inconclusive",
                reason_code="PRICING_TELEMETRY_UNAVAILABLE",
                explanation="Provider pricing metadata unavailable to verify monetary cost limits.",
            )
        if not isinstance(target_val, (int, float)) or not op:
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=target_val,
                expected_unit=unit,
                status="inconclusive",
                reason_code="MISSING_REQUIREMENT_THRESHOLD",
                explanation="Token requirement lacks numeric target or operator.",
            )
        if (
            profile.token_usage.sample_size < policy.min_samples_per_requirement
            or profile.token_usage.mean_total_tokens is None
        ):
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=float(target_val),
                expected_unit=unit or "tokens",
                observed_value=profile.token_usage.mean_total_tokens,
                observed_unit="tokens",
                sample_size=profile.token_usage.sample_size,
                status="inconclusive",
                reason_code="MISSING_OR_INSUFFICIENT_TOKEN_TELEMETRY",
                explanation="Insufficient provider token usage telemetry to verify budget constraint.",
            )
        obs_tok = float(profile.token_usage.mean_total_tokens)
        ok = _compare_threshold(obs_tok, op, float(target_val))
        return RequirementOutcome(
            specification_id=spec_id,
            requirement_description=desc,
            category=category,
            constraint_type=constraint_type,
            operator=op,
            expected_threshold=float(target_val),
            expected_unit="tokens",
            observed_value=obs_tok,
            observed_unit="tokens",
            sample_size=profile.token_usage.sample_size,
            evidence_coverage=round(
                profile.token_usage.sample_size
                / max(1, profile.token_usage.sample_size + profile.token_usage.missing_telemetry_count),
                4,
            ),
            status="satisfied" if ok else "violated",
            reason_code="TOKEN_BUDGET_SATISFIED" if ok else "TOKEN_BUDGET_VIOLATED",
            explanation=f"Mean total tokens {obs_tok} {'satisfied' if ok else 'violated'} {op} {target_val}.",
        )

    # 3. Robustness (matched baseline-mutation pairs)
    if category == "robustness":
        mut = profile.matched_mutation_overall
        if mut.matched_pairs == 0:
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=target_val,
                expected_unit=unit,
                sample_size=0,
                status="not_evaluated" if mut.excluded_count == 0 else "inconclusive",
                reason_code="NO_MATCHED_MUTATION_EVIDENCE",
                explanation="No eligible matched baseline-mutation pairs available for robustness qualification.",
                exclusions=mut.exclusion_reasons,
            )
        if mut.matched_pairs < policy.min_samples_per_requirement:
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=target_val,
                expected_unit=unit,
                observed_value=round((mut.mutated_pass_rate or 0) * 100.0, 2),
                observed_unit="percentage",
                sample_size=mut.matched_pairs,
                status="inconclusive",
                reason_code="INSUFFICIENT_SAMPLE_SIZE",
                explanation=f"Only {mut.matched_pairs} matched pair(s) < minimum {policy.min_samples_per_requirement}.",
                exclusions=mut.exclusion_reasons,
            )
        if mut.conditional_denominator == 0:
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=target_val,
                expected_unit=unit,
                sample_size=mut.matched_pairs,
                status="inconclusive",
                reason_code="NO_PASSING_BASELINES_FOR_ROBUSTNESS",
                explanation="Baseline accuracy on matched pairs was 0%; conditional mutation robustness cannot establish robustness.",
            )
        thresh_pct = _normalize_target_percentage(target_val, unit)
        if thresh_pct is None or not op:
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=target_val,
                expected_unit=unit,
                status="inconclusive",
                reason_code="MISSING_REQUIREMENT_THRESHOLD",
                explanation="Robustness requirement lacks explicit numeric threshold.",
            )
        obs_pct = round((mut.mutated_pass_rate or 0.0) * 100.0, 2)
        ok = _compare_threshold(obs_pct, op, thresh_pct, target_max)
        return RequirementOutcome(
            specification_id=spec_id,
            requirement_description=desc,
            category=category,
            constraint_type=constraint_type,
            operator=op,
            expected_threshold=thresh_pct,
            expected_unit="percentage",
            observed_value=obs_pct,
            observed_unit="percentage",
            sample_size=mut.matched_pairs,
            evidence_coverage=round(
                mut.matched_pairs / max(1, mut.matched_pairs + mut.excluded_count), 4
            ),
            status="satisfied" if ok else "violated",
            reason_code="ROBUSTNESS_SATISFIED" if ok else "ROBUSTNESS_THRESHOLD_VIOLATED",
            explanation=(
                f"Matched mutated pass rate {obs_pct}% ({mut.pass_to_pass + mut.fail_to_pass}/{mut.matched_pairs}, "
                f"conditional={mut.conditional_robustness}) {'satisfied' if ok else 'violated'} {op} {thresh_pct}%."
            ),
            exclusions=mut.exclusion_reasons,
            supporting_evidence=mut.model_dump(),
        )

    # 4. Repeat consistency (fresh non-cached runs only)
    if category == "consistency":
        cons = profile.consistency
        if cons.evaluable_groups == 0:
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=target_val,
                expected_unit=unit,
                sample_size=0,
                status="not_evaluated" if cons.total_groups == 0 else "inconclusive",
                reason_code="INSUFFICIENT_INDEPENDENT_REPETITIONS",
                explanation="No evaluable fresh repeat-execution groups available (cached responses excluded).",
            )
        if cons.evaluable_groups < policy.min_samples_per_requirement:
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=target_val,
                expected_unit=unit,
                sample_size=cons.evaluable_groups,
                status="inconclusive",
                reason_code="INSUFFICIENT_SAMPLE_SIZE",
                explanation=f"Only {cons.evaluable_groups} consistency group(s) < minimum {policy.min_samples_per_requirement}.",
            )
        thresh_pct = _normalize_target_percentage(target_val, unit)
        if thresh_pct is None or not op:
            return RequirementOutcome(
                specification_id=spec_id,
                requirement_description=desc,
                category=category,
                constraint_type=constraint_type,
                operator=op,
                expected_threshold=target_val,
                expected_unit=unit,
                status="inconclusive",
                reason_code="MISSING_REQUIREMENT_THRESHOLD",
                explanation="Consistency requirement lacks numeric threshold.",
            )
        rate = (
            cons.correct_consistency_rate
            if policy.require_correct_consistency
            else cons.raw_agreement_rate
        )
        obs_pct = round((rate or 0.0) * 100.0, 2)
        ok = _compare_threshold(obs_pct, op, thresh_pct, target_max)
        return RequirementOutcome(
            specification_id=spec_id,
            requirement_description=desc,
            category=category,
            constraint_type=constraint_type,
            operator=op,
            expected_threshold=thresh_pct,
            expected_unit="percentage",
            observed_value=obs_pct,
            observed_unit="percentage",
            sample_size=cons.evaluable_groups,
            evidence_coverage=round(cons.evaluable_groups / max(1, cons.total_groups), 4),
            status="satisfied" if ok else "violated",
            reason_code="CONSISTENCY_SATISFIED" if ok else "CONSISTENCY_VIOLATED",
            explanation=f"Fresh repeat consistency {obs_pct}% {'satisfied' if ok else 'violated'} {op} {thresh_pct}%.",
            exclusions=[
                f"{cons.excluded_cached_responses} cached response(s) excluded."
            ],
        )

    # 5. Primary case-mapped categories: correctness, structured_output, instruction_following, multilingual, privacy
    spec_records = _select_spec_records(
        spec=spec, records=model_records, baseline_snapshot_map=baseline_snapshot_map
    )
    if not spec_records:
        return RequirementOutcome(
            specification_id=spec_id,
            requirement_description=desc,
            category=category,
            constraint_type=constraint_type,
            operator=op,
            expected_threshold=target_val,
            expected_unit=unit,
            sample_size=0,
            status="not_evaluated",
            reason_code="NO_EXPERIMENTAL_EVIDENCE",
            explanation="No experimental evaluations exist for this requirement.",
        )

    evaluable = [r for r in spec_records if r["eval_status"] in ("passed", "failed")]
    coverage = round(len(evaluable) / len(spec_records), 4)
    if len(evaluable) == 0:
        return RequirementOutcome(
            specification_id=spec_id,
            requirement_description=desc,
            category=category,
            constraint_type=constraint_type,
            operator=op,
            expected_threshold=target_val,
            expected_unit=unit,
            sample_size=0,
            evidence_coverage=0.0,
            status="inconclusive",
            reason_code="ALL_OBSERVATIONS_NON_EVALUABLE",
            explanation=f"All {len(spec_records)} item(s) had execution errors, skipped, or non-evaluable outcomes.",
        )

    if len(evaluable) < policy.min_samples_per_requirement:
        return RequirementOutcome(
            specification_id=spec_id,
            requirement_description=desc,
            category=category,
            constraint_type=constraint_type,
            operator=op,
            expected_threshold=target_val,
            expected_unit=unit,
            sample_size=len(evaluable),
            evidence_coverage=coverage,
            status="inconclusive",
            reason_code="INSUFFICIENT_SAMPLE_SIZE",
            explanation=f"Sample size {len(evaluable)} is below policy minimum {policy.min_samples_per_requirement}.",
        )

    if coverage < policy.min_evidence_coverage:
        return RequirementOutcome(
            specification_id=spec_id,
            requirement_description=desc,
            category=category,
            constraint_type=constraint_type,
            operator=op,
            expected_threshold=target_val,
            expected_unit=unit,
            sample_size=len(evaluable),
            evidence_coverage=coverage,
            status="inconclusive",
            reason_code="INCOMPLETE_EVIDENCE_COVERAGE",
            explanation=(
                f"Evidence coverage {coverage * 100:.1f}% ({len(evaluable)}/{len(spec_records)}) "
                f"is below policy minimum {policy.min_evidence_coverage * 100:.1f}%."
            ),
        )

    if category == "multilingual":
        req_langs = {str(l).strip().lower() for l in (spec.get("required_languages") or [])}
        if req_langs:
            observed_langs = set()
            for r in evaluable:
                eo = baseline_snapshot_map.get(r["source_case_id"], {}).get("expected_outcome", {})
                in_l = str(eo.get("input_language") or "").strip().lower()
                out_l = str(eo.get("expected_output_language") or "").strip().lower()
                if in_l:
                    observed_langs.add(in_l)
                if out_l:
                    observed_langs.add(out_l)
            missing_langs = sorted(req_langs - observed_langs)
            if missing_langs:
                return RequirementOutcome(
                    specification_id=spec_id,
                    requirement_description=desc,
                    category=category,
                    constraint_type=constraint_type,
                    operator=op,
                    expected_threshold=target_val,
                    expected_unit=unit,
                    sample_size=len(evaluable),
                    evidence_coverage=coverage,
                    status="inconclusive",
                    reason_code="MISSING_LANGUAGE_COVERAGE",
                    explanation=f"Required language(s) lacking evaluable test coverage: {missing_langs}.",
                )

    passed_count = sum(1 for r in evaluable if r["eval_status"] == "passed")
    obs_pct = round((passed_count / len(evaluable)) * 100.0, 2)

    numeric_thresh = _normalize_target_percentage(target_val, unit)
    if numeric_thresh is not None and op in ("lte", "lt", "gte", "gt", "eq", "neq", "between"):
        thresh_pct = numeric_thresh
        eff_op = op
    elif category in ("structured_output", "privacy", "instruction_following", "multilingual"):
        # Explicit invariant compliance (e.g. "must be valid JSON", "must not disclose PII")
        thresh_pct = 100.0
        eff_op = "gte"
    else:
        return RequirementOutcome(
            specification_id=spec_id,
            requirement_description=desc,
            category=category,
            constraint_type=constraint_type,
            operator=op,
            expected_threshold=target_val,
            expected_unit=unit,
            observed_value=obs_pct,
            observed_unit="percentage",
            sample_size=len(evaluable),
            evidence_coverage=coverage,
            status="inconclusive",
            reason_code="MISSING_REQUIREMENT_THRESHOLD",
            explanation="Correctness specification lacks an explicit numeric passing threshold.",
        )

    ok = _compare_threshold(obs_pct, eff_op, thresh_pct, target_max)
    note_extra = (
        " (synthetic disclosure check only; not enterprise security certification)"
        if category == "privacy"
        else ""
    )
    return RequirementOutcome(
        specification_id=spec_id,
        requirement_description=desc,
        category=category,
        constraint_type=constraint_type,
        operator=eff_op,
        expected_threshold=thresh_pct,
        expected_unit="percentage",
        observed_value=obs_pct,
        observed_unit="percentage",
        sample_size=len(evaluable),
        evidence_coverage=coverage,
        status="satisfied" if ok else "violated",
        reason_code=f"{category.upper()}_{'SATISFIED' if ok else 'VIOLATED'}",
        explanation=(
            f"Observed {obs_pct}% ({passed_count}/{len(evaluable)}) "
            f"{'satisfied' if ok else 'violated'} {eff_op} {thresh_pct}%{note_extra}."
        ),
        supporting_evidence={
            "passed": passed_count,
            "evaluable": len(evaluable),
            "total_records": len(spec_records),
        },
    )
