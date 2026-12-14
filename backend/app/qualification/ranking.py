"""Weighted preference normalization and tie-aware ranking among qualified models."""

import math
from typing import Literal

from app.exceptions import AppError
from app.schemas.fingerprint import ModelFingerprintProfile
from app.schemas.qualification import (
    ModelQualificationDecision,
    PreferenceContribution,
)

METRIC_METADATA: dict[str, tuple[str, Literal["higher_is_better", "lower_is_better"]]] = {
    "baseline_accuracy": ("Baseline Accuracy", "higher_is_better"),
    "mutation_robustness": ("Matched Mutation Pass Rate", "higher_is_better"),
    "conditional_robustness": ("Conditional Robustness", "higher_is_better"),
    "instruction_compliance": ("Instruction Following Compliance", "higher_is_better"),
    "structured_output_compliance": ("Structured Output Compliance", "higher_is_better"),
    "reference_grounded_correctness": ("Reference-Grounded Correctness", "higher_is_better"),
    "synthetic_disclosure_compliance": ("Synthetic Disclosure Compliance", "higher_is_better"),
    "repeat_consistency": ("Repeat Consistency", "higher_is_better"),
    "latency_p95_ms": ("Fresh P95 Latency (ms)", "lower_is_better"),
    "latency_median_ms": ("Fresh Median Latency (ms)", "lower_is_better"),
    "tokens_mean_total": ("Mean Total Tokens", "lower_is_better"),
}


def _extract_raw_metric(
    profile: ModelFingerprintProfile, metric_key: str
) -> float | None:
    if metric_key == "latency_p95_ms":
        return profile.latency.p95_ms
    if metric_key == "latency_median_ms":
        return profile.latency.median_ms
    if metric_key == "tokens_mean_total":
        return profile.token_usage.mean_total_tokens
    stat = profile.dimensions.get(metric_key)
    return stat.value if stat is not None else None


def rank_qualified_models(
    *,
    decisions: list[ModelQualificationDecision],
    profiles_by_key: dict[str, ModelFingerprintProfile],
    explicit_weights: dict[str, float],
) -> tuple[
    Literal[
        "ranked_by_preferences",
        "no_weights_configured",
        "no_qualified_models",
        "incomparable_populations",
    ],
    list[str],
    bool,
    str,
    list[str],
]:
    """
    Rank ONLY models that satisfied every mandatory constraint.
    Never invents missing weights or substitutes unavailable scores.
    """
    qualified = [d for d in decisions if d.qualified]
    warnings: list[str] = []

    if not qualified:
        return (
            "no_qualified_models",
            [],
            False,
            "No suitable model qualified under the configured mandatory constraints and available evidence.",
            warnings,
        )

    clean_weights: dict[str, float] = {}
    for k, w in explicit_weights.items():
        if k not in METRIC_METADATA:
            raise AppError(
                code="UNSUPPORTED_PREFERENCE_METRIC",
                message=f"Soft preference metric '{k}' is not recognized.",
                status_code=422,
            )
        if not math.isfinite(float(w)) or float(w) <= 0.0:
            raise AppError(
                code="INVALID_PREFERENCE_WEIGHT",
                message=f"Preference weight for '{k}' must be a finite positive number.",
                status_code=422,
            )
        clean_weights[k] = float(w)

    if not clean_weights:
        tied = len(qualified) > 1
        for d in qualified:
            d.rank = 1
            d.is_tied_top = tied
        keys = [d.model_identity_key for d in qualified]
        return (
            "no_weights_configured",
            keys,
            tied,
            (
                f"{len(qualified)} model(s) qualified; no soft preference weights configured "
                "so no composite ranking score was invented."
            ),
            warnings,
        )

    # Check comparable evidence population across all qualified models
    comparable_keys: list[str] = []
    for mkey in clean_weights:
        vals = [
            _extract_raw_metric(profiles_by_key[d.model_identity_key], mkey)
            for d in qualified
        ]
        if any(v is None for v in vals):
            warnings.append(
                f"Weighted metric '{mkey}' is missing for at least one qualified model; excluded rather than substituting a synthetic score."
            )
            continue
        comparable_keys.append(mkey)

    if not comparable_keys:
        return (
            "incomparable_populations",
            [],
            False,
            "Qualified models lack comparable evidence for all configured preference weights; no recommendation ranked.",
            warnings,
        )

    total_weight = sum(clean_weights[k] for k in comparable_keys)
    # Precompute min/max for lower-is-better normalization across comparable qualified models
    bounds: dict[str, tuple[float, float]] = {}
    for mkey in comparable_keys:
        vals = [
            float(_extract_raw_metric(profiles_by_key[d.model_identity_key], mkey))
            for d in qualified
        ]
        bounds[mkey] = (min(vals), max(vals))

    for d in qualified:
        prof = profiles_by_key[d.model_identity_key]
        contributions: list[PreferenceContribution] = []
        total_score = 0.0

        for mkey, w in clean_weights.items():
            label, direction = METRIC_METADATA[mkey]
            raw = _extract_raw_metric(prof, mkey)
            if mkey not in comparable_keys or raw is None:
                contributions.append(
                    PreferenceContribution(
                        metric_key=mkey,
                        label=label,
                        direction=direction,
                        raw_value=raw,
                        normalized_score=None,
                        explicit_weight=w,
                        effective_weight=0.0,
                        weighted_contribution=0.0,
                        available=False,
                        formula="excluded_missing_in_comparable_population",
                    )
                )
                continue

            eff_w = w / total_weight
            if direction == "higher_is_better":
                norm = max(0.0, min(1.0, float(raw)))
                formula = "clamped_ratio_0_to_1"
            else:
                lo, hi = bounds[mkey]
                if hi > lo:
                    norm = (hi - float(raw)) / (hi - lo)
                    formula = f"(max({hi}) - val) / (max({hi}) - min({lo}))"
                else:
                    norm = 1.0
                    formula = "identical_values_tie_1.0"

            contrib = round(eff_w * norm, 6)
            total_score += contrib
            contributions.append(
                PreferenceContribution(
                    metric_key=mkey,
                    label=label,
                    direction=direction,
                    raw_value=round(float(raw), 4),
                    normalized_score=round(norm, 4),
                    explicit_weight=w,
                    effective_weight=round(eff_w, 4),
                    weighted_contribution=round(contrib, 4),
                    available=True,
                    formula=formula,
                )
            )

        d.preference_contributions = contributions
        d.composite_preference_score = round(total_score, 4)

    ordered = sorted(
        qualified,
        key=lambda d: (-(d.composite_preference_score or 0.0), d.model_identity_key),
    )
    top_score = ordered[0].composite_preference_score or 0.0
    tied_top = [
        d
        for d in ordered
        if math.isclose(d.composite_preference_score or 0.0, top_score, abs_tol=1e-6)
    ]
    is_tie = len(tied_top) > 1
    current_rank = 1
    for idx, d in enumerate(ordered):
        if idx > 0 and not math.isclose(
            d.composite_preference_score or 0.0,
            ordered[idx - 1].composite_preference_score or 0.0,
            abs_tol=1e-6,
        ):
            current_rank = idx + 1
        d.rank = current_rank
        d.is_tied_top = is_tie and current_rank == 1

    rec_keys = [d.model_identity_key for d in tied_top]
    if is_tie:
        summary = (
            f"Tie between {len(tied_top)} qualified models ({', '.join(rec_keys)}) "
            f"at composite preference score {top_score:.4f}."
        )
    else:
        summary = (
            f"Recommended qualified model: {rec_keys[0]} "
            f"(composite preference score {top_score:.4f})."
        )
    return "ranked_by_preferences", rec_keys, is_tie, summary, warnings
