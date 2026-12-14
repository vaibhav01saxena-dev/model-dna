"""Metric helpers, latency/token stats, and controlled matched-pair calculations."""

import math
import re
import statistics
from typing import Any

from app.schemas.fingerprint import (
    LatencyStats,
    MatchedPairBreakdown,
    MetricStat,
    TokenUsageStats,
)

MIN_RECOMMENDED_SAMPLE = 10
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def build_ratio_metric(
    *,
    key: str,
    label: str,
    unit: str,
    numerator: int,
    denominator: int,
    applicable_total: int,
    formula: str,
    exclusions: list[str],
    limitations: str,
) -> MetricStat:
    """Construct an explicit MetricStat returning null when denominator is zero."""
    if denominator <= 0:
        return MetricStat(
            key=key,
            label=label,
            value=None,
            unit=unit,
            numerator=0,
            denominator=0,
            sample_size=0,
            evidence_coverage=0.0 if applicable_total > 0 else None,
            formula=formula,
            exclusions=exclusions,
            limitations=limitations,
            insufficient_sample=True,
        )
    raw_val = numerator / denominator
    val = round(raw_val * 100.0, 2) if unit == "percentage" else round(raw_val, 4)
    coverage = round(denominator / applicable_total, 4) if applicable_total > 0 else 1.0
    return MetricStat(
        key=key,
        label=label,
        value=val,
        unit=unit,
        numerator=numerator,
        denominator=denominator,
        sample_size=denominator,
        evidence_coverage=coverage,
        formula=formula,
        exclusions=exclusions,
        limitations=limitations,
        insufficient_sample=denominator < MIN_RECOMMENDED_SAMPLE,
    )


def compute_latency_stats(records: list[dict[str, Any]]) -> LatencyStats:
    """Compute median and p95 fresh live latency, strictly excluding cached/non-live items."""
    fresh_ms: list[float] = []
    excluded = 0
    for rec in records:
        if (
            rec["execution_source"] == "live"
            and rec["outcome_status"] == "succeeded"
            and rec["latency_ms"] is not None
            and math.isfinite(float(rec["latency_ms"]))
        ):
            fresh_ms.append(float(rec["latency_ms"]))
        else:
            excluded += 1

    if not fresh_ms:
        return LatencyStats(
            sample_size=0,
            excluded_cached_or_non_live=excluded,
            median_ms=None,
            p95_ms=None,
            min_ms=None,
            max_ms=None,
            note="No fresh live succeeded latency telemetry available; cached latency is strictly excluded.",
        )

    ordered = sorted(fresh_ms)
    n = len(ordered)
    median_val = round(statistics.median(ordered), 2)
    p95_idx = min(n - 1, max(0, math.ceil(0.95 * n) - 1))
    p95_val = round(ordered[p95_idx], 2)
    return LatencyStats(
        sample_size=n,
        excluded_cached_or_non_live=excluded,
        median_ms=median_val,
        p95_ms=p95_val,
        min_ms=round(ordered[0], 2),
        max_ms=round(ordered[-1], 2),
        note=(
            f"Computed over {n} fresh live succeeded request(s); excluded {excluded} "
            "cached/failed/unexecuted item(s). Nearest-rank 95th percentile."
        ),
    )


def compute_token_stats(records: list[dict[str, Any]]) -> TokenUsageStats:
    """Aggregate reported token counts without inventing zeros for missing metadata."""
    prompts: list[int] = []
    completions: list[int] = []
    totals: list[int] = []
    missing = 0

    for rec in records:
        if rec["execution_source"] not in ("live", "cache") or rec["outcome_status"] != "succeeded":
            continue
        p = rec["prompt_tokens"]
        c = rec["completion_tokens"]
        t = rec["total_tokens"]
        if t is None and p is not None and c is not None:
            t = p + c
        if t is None:
            missing += 1
            continue
        totals.append(int(t))
        if p is not None:
            prompts.append(int(p))
        if c is not None:
            completions.append(int(c))

    if not totals:
        return TokenUsageStats(sample_size=0, missing_telemetry_count=missing)

    return TokenUsageStats(
        sample_size=len(totals),
        missing_telemetry_count=missing,
        mean_prompt_tokens=round(sum(prompts) / len(prompts), 2) if prompts else None,
        mean_completion_tokens=round(sum(completions) / len(completions), 2)
        if completions
        else None,
        mean_total_tokens=round(sum(totals) / len(totals), 2),
        total_tokens_sum=sum(totals),
    )


def is_confounded_mutation(
    mut_meta: dict[str, Any], baseline_prompt: str | None
) -> tuple[bool, str | None]:
    """
    Detect instruction_reordering mutations that repeat instructions or inject reminder wrappers,
    which confound pure ordering effects unless independently verified.
    """
    family = str(mut_meta.get("mutation_family") or "")
    if family != "instruction_reordering":
        return False, None

    details = mut_meta.get("transformation_details") or {}
    if isinstance(details, dict):
        if details.get("independently_verified") is True:
            return False, None
        strategy = str(details.get("strategy") or "")
        if strategy in {
            "sandwich_instruction_placement",
            "sandwich_single_clause",
            "bracketed_instruction_anchor",
            "lead_instruction_anchor",
        }:
            return (
                True,
                f"instruction_reordering strategy '{strategy}' repeats or adds instructional wrappers.",
            )

    mut_prompt = str(mut_meta.get("mutated_prompt") or "")
    if "Reminder:" in mut_prompt or "Important constraint:" in mut_prompt:
        return True, "Prompt injects repeated reminder wrapper."

    if baseline_prompt:
        orig_clauses = [
            s.strip().lower() for s in _SENTENCE_SPLIT_RE.split(baseline_prompt.strip()) if len(s.strip()) >= 8
        ]
        mut_lower = mut_prompt.lower()
        for clause in orig_clauses:
            if mut_lower.count(clause) > baseline_prompt.lower().count(clause):
                return (
                    True,
                    "Originating clause appears repeated inside instruction_reordering mutation.",
                )

    return False, None


def compute_matched_pair_breakdown(
    *,
    group_label: str,
    baseline_primary: dict[str, dict[str, Any]],
    mutation_records: list[dict[str, Any]],
    baseline_snapshot_map: dict[str, dict[str, Any]],
    mutation_snapshot_map: dict[str, dict[str, Any]],
    include_confounded: bool = False,
) -> tuple[MatchedPairBreakdown, list[dict[str, Any]]]:
    """
    Pair evaluated mutations strictly with their matching baseline evaluation under the same
    model identity, run configuration, parent case, evaluator version, and contract method.
    Returns (MatchedPairBreakdown, list_of_matched_pair_dicts_for_failure_regression).
    """
    matched = 0
    p2p = 0
    p2f = 0
    f2p = 0
    f2f = 0
    excluded = 0
    excluded_confounded = 0
    reasons: set[str] = set()
    matched_pair_details: list[dict[str, Any]] = []
    baseline_case_outcomes: dict[str, bool] = {}
    mutations_per_case: dict[str, int] = {}

    # Pair each distinct mutation variant (use rep == 1 if repetitions exist)
    seen_mut_ids: set[str] = set()
    for mut_rec in sorted(mutation_records, key=lambda r: (r["repetition_index"], r["sequence_index"])):
        mid = mut_rec.get("mutation_id")
        if not mid or mid in seen_mut_ids:
            continue
        seen_mut_ids.add(mid)

        mut_meta = mutation_snapshot_map.get(mid, {})
        parent_id = mut_rec["source_case_id"]
        base_meta = baseline_snapshot_map.get(parent_id)
        base_rec = baseline_primary.get(parent_id)

        if base_rec is None or base_meta is None:
            excluded += 1
            reasons.add("Unmatched mutation missing corresponding baseline evaluation.")
            continue

        if mut_meta.get("evaluation_method") != base_meta.get("evaluation_method"):
            excluded += 1
            reasons.add("Incompatible evaluation_method between baseline and mutation.")
            continue

        mut_base_hash = mut_meta.get("baseline_content_hash")
        base_hash = base_meta.get("content_hash")
        if mut_base_hash and base_hash and mut_base_hash != base_hash:
            excluded += 1
            reasons.add(
                "Mutation baseline_content_hash does not match baseline snapshot content_hash."
            )
            continue

        confounded, conf_reason = is_confounded_mutation(
            mut_meta, base_meta.get("input_prompt")
        )
        if confounded and not include_confounded:
            excluded += 1
            excluded_confounded += 1
            reasons.add(f"Confounded mutation excluded: {conf_reason}")
            continue

        if base_rec["eval_status"] not in ("passed", "failed") or mut_rec["eval_status"] not in (
            "passed",
            "failed",
        ):
            excluded += 1
            reasons.add(
                f"Non-evaluable/error observation excluded (baseline={base_rec['eval_status']}, mut={mut_rec['eval_status']})."
            )
            continue

        matched += 1
        b_pass = base_rec["eval_status"] == "passed"
        m_pass = mut_rec["eval_status"] == "passed"
        baseline_case_outcomes[parent_id] = b_pass
        mutations_per_case[parent_id] = mutations_per_case.get(parent_id, 0) + 1
        if b_pass and m_pass:
            p2p += 1
        elif b_pass and not m_pass:
            p2f += 1
        elif not b_pass and m_pass:
            f2p += 1
        else:
            f2f += 1

        matched_pair_details.append(
            {
                "baseline": base_rec,
                "mutation": mut_rec,
                "baseline_passed": b_pass,
                "mutation_passed": m_pass,
                "mutation_family": mut_meta.get("mutation_family"),
                "severity": mut_meta.get("severity"),
            }
        )

    if matched == 0:
        return (
            MatchedPairBreakdown(
                group_label=group_label,
                matched_pairs=0,
                excluded_count=excluded,
                excluded_confounded_count=excluded_confounded,
                exclusion_reasons=sorted(reasons),
                note="No valid matched baseline-mutation pairs available; severity tiers are rule-defined heuristics, not calibrated difficulty.",
            ),
            matched_pair_details,
        )

    base_pass_count = p2p + p2f
    mut_pass_count = p2p + f2p
    base_rate = round(base_pass_count / matched, 4)
    mut_rate = round(mut_pass_count / matched, 4)
    degradation = round((base_rate - mut_rate) * 100.0, 2)
    cond_rob = round(p2p / base_pass_count, 4) if base_pass_count > 0 else None

    distinct_cases = len(baseline_case_outcomes)
    unweighted_base_rate = (
        round(
            sum(1 for passed in baseline_case_outcomes.values() if passed)
            / distinct_cases,
            4,
        )
        if distinct_cases > 0
        else None
    )
    counts_set = set(mutations_per_case.values())
    weighting_skewed = len(counts_set) > 1 or (
        distinct_cases > 0 and matched > distinct_cases and base_rate != unweighted_base_rate
    )
    note_text = (
        "Positive degradation_pp indicates accuracy drop under mutation; rule-defined severities 1-3 are not calibrated difficulty."
    )
    if len(counts_set) > 1:
        note_text += (
            f" Uneven mutation fan-out across {distinct_cases} distinct baseline cases "
            f"(pair-weighted baseline={base_rate:.2%} vs unweighted distinct-case={unweighted_base_rate:.2%})."
        )

    return (
        MatchedPairBreakdown(
            group_label=group_label,
            matched_pairs=matched,
            distinct_baseline_cases=distinct_cases,
            unweighted_baseline_pass_rate=unweighted_base_rate,
            baseline_weighting_skewed=weighting_skewed,
            baseline_pass_rate=base_rate,
            mutated_pass_rate=mut_rate,
            degradation_pp=degradation,
            conditional_robustness=cond_rob,
            conditional_numerator=p2p,
            conditional_denominator=base_pass_count,
            pass_to_pass=p2p,
            pass_to_fail=p2f,
            fail_to_pass=f2p,
            fail_to_fail=f2f,
            excluded_count=excluded,
            excluded_confounded_count=excluded_confounded,
            exclusion_reasons=sorted(reasons),
            note=note_text,
        ),
        matched_pair_details,
    )
