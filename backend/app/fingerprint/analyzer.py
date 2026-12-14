"""Core Behavioral DNA analyzer orchestrating model profiles, dimensions, and failure groups."""

from datetime import datetime, timezone
from typing import Any

from app.fingerprint.consistency import compute_repeat_consistency
from app.fingerprint.failures import build_failure_analysis
from app.fingerprint.metrics import (
    MIN_RECOMMENDED_SAMPLE,
    build_ratio_metric,
    compute_latency_stats,
    compute_matched_pair_breakdown,
    compute_token_stats,
)
from app.schemas.fingerprint import (
    FingerprintAnalysisDetail,
    MetricStat,
    ModelFingerprintProfile,
)

METHODOLOGY_VERSION = "fingerprint_v1"


def _build_category_dimension(
    *,
    key: str,
    label: str,
    records: list[dict[str, Any]],
    snapshot_map: dict[str, dict[str, Any]],
    categories: set[str],
    methods: set[str] | None = None,
    limitations: str,
) -> MetricStat:
    applicable = []
    for r in records:
        if r.get("mutation_id") is not None or int(r.get("repetition_index", 1)) != 1:
            continue
        meta = snapshot_map.get(r["source_case_id"], {})
        cat = str(meta.get("category") or "")
        method = str(meta.get("evaluation_method") or "")
        if cat in categories or (methods is not None and method in methods):
            applicable.append(r)

    evaluable = [r for r in applicable if r["eval_status"] in ("passed", "failed")]
    passed = sum(1 for r in evaluable if r["eval_status"] == "passed")
    excluded_count = len(applicable) - len(evaluable)
    exclusions = (
        [f"{excluded_count} non-evaluable/error/skipped primary item(s) excluded."]
        if excluded_count > 0
        else []
    )
    return build_ratio_metric(
        key=key,
        label=label,
        unit="ratio",
        numerator=passed,
        denominator=len(evaluable),
        applicable_total=len(applicable),
        formula="passed_primary_evaluable / total_primary_evaluable",
        exclusions=exclusions,
        limitations=limitations,
    )


def analyze_evaluation_records(
    *,
    analysis_id: str,
    run_id: str,
    eval_run_id: str,
    experiment_id: str,
    suite_id: str,
    specification_revision: int,
    evaluator_version: str,
    methodology_version: str,
    include_confounded: bool,
    config_hash: str,
    created_at: datetime,
    reused_existing: bool,
    records: list[dict[str, Any]],
    baseline_snapshot_map: dict[str, dict[str, Any]],
    mutation_snapshot_map: dict[str, dict[str, Any]],
) -> FingerprintAnalysisDetail:
    """
    Transform evaluated execution results + immutable snapshot metadata into a
    reproducible Behavioral DNA analysis without external AI calls or fabricated defaults.
    """
    # Partition by (provider, requested_model_id), and split if distinct non-null
    # returned_model_id versions were returned by the provider!
    by_req_model: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for rec in records:
        by_req_model.setdefault(
            (rec["provider"], rec["requested_model_id"]), []
        ).append(rec)

    partitioned: dict[str, dict[str, Any]] = {}
    global_warnings: list[str] = []

    for (provider, req_model), recs in sorted(by_req_model.items()):
        distinct_returned = sorted(
            {
                str(r["returned_model_id"])
                for r in recs
                if r.get("returned_model_id")
            }
        )
        if len(distinct_returned) <= 1:
            ret_ver = distinct_returned[0] if distinct_returned else None
            ident_key = f"{provider}:{req_model}@{ret_ver or 'unreported'}"
            for r in recs:
                r["effective_returned_model_id"] = ret_ver
                r["model_identity_key"] = ident_key
            partitioned[ident_key] = {
                "provider": provider,
                "requested_model_id": req_model,
                "returned_model_id": ret_ver,
                "records": recs,
                "version_warnings": [],
            }
        else:
            split_warn = (
                f"Provider returned multiple model versions for '{req_model}' ({distinct_returned}); "
                "partitioned profiles strictly so incompatible versions are not silently combined."
            )
            global_warnings.append(split_warn)
            for ver in distinct_returned:
                ver_recs = [r for r in recs if r.get("returned_model_id") == ver]
                ident_key = f"{provider}:{req_model}@{ver}"
                for r in ver_recs:
                    r["effective_returned_model_id"] = ver
                    r["model_identity_key"] = ident_key
                partitioned[ident_key] = {
                    "provider": provider,
                    "requested_model_id": req_model,
                    "returned_model_id": ver,
                    "records": ver_recs,
                    "version_warnings": [split_warn],
                }
            null_recs = [r for r in recs if not r.get("returned_model_id")]
            if null_recs:
                ident_key = f"{provider}:{req_model}@unreported"
                for r in null_recs:
                    r["effective_returned_model_id"] = None
                    r["model_identity_key"] = ident_key
                partitioned[ident_key] = {
                    "provider": provider,
                    "requested_model_id": req_model,
                    "returned_model_id": None,
                    "records": null_recs,
                    "version_warnings": [split_warn],
                }

    model_profiles: list[ModelFingerprintProfile] = []
    matched_regression_eval_ids: set[str] = set()
    consistency_by_model: dict[str, tuple[dict[str, Any], Any]] = {}

    for ident_key, bundle in partitioned.items():
        recs = bundle["records"]
        sample_warnings: list[str] = []

        # Primary baseline evaluations (non-mutated, repetition_index == 1)
        baseline_rep1_all = [
            r
            for r in recs
            if r.get("mutation_id") is None and int(r.get("repetition_index", 1)) == 1
        ]
        baseline_rep1_eval = [
            r for r in baseline_rep1_all if r["eval_status"] in ("passed", "failed")
        ]
        baseline_rep1_pass = sum(
            1 for r in baseline_rep1_eval if r["eval_status"] == "passed"
        )
        baseline_excl = len(baseline_rep1_all) - len(baseline_rep1_eval)
        baseline_accuracy = build_ratio_metric(
            key="baseline_accuracy",
            label="Baseline Accuracy",
            unit="ratio",
            numerator=baseline_rep1_pass,
            denominator=len(baseline_rep1_eval),
            applicable_total=len(baseline_rep1_all),
            formula="passed_primary_baseline / evaluable_primary_baseline",
            exclusions=(
                [f"{baseline_excl} non-evaluable/error/skipped baseline item(s) excluded."]
                if baseline_excl > 0
                else []
            ),
            limitations="Scoped strictly to selected baseline test suite; not a general intelligence benchmark.",
        )

        # Primary baseline lookup keyed by source_case_id for matched-pair comparisons
        baseline_primary_map: dict[str, dict[str, Any]] = {}
        for r in baseline_rep1_all:
            baseline_primary_map.setdefault(r["source_case_id"], r)

        mutation_recs = [r for r in recs if r.get("mutation_id") is not None]
        overall_mut, matched_pairs = compute_matched_pair_breakdown(
            group_label="all_eligible_mutations",
            baseline_primary=baseline_primary_map,
            mutation_records=mutation_recs,
            baseline_snapshot_map=baseline_snapshot_map,
            mutation_snapshot_map=mutation_snapshot_map,
            include_confounded=include_confounded,
        )

        for pair in matched_pairs:
            if pair["baseline_passed"] and not pair["mutation_passed"]:
                matched_regression_eval_ids.add(
                    pair["mutation"]["evaluation_result_id"]
                )

        # Family & Severity breakdowns
        families = sorted(
            {
                str(mutation_snapshot_map.get(r["mutation_id"], {}).get("mutation_family") or "unknown")
                for r in mutation_recs
                if r.get("mutation_id")
            }
        )
        by_family = []
        for fam in families:
            fam_recs = [
                r
                for r in mutation_recs
                if mutation_snapshot_map.get(r["mutation_id"], {}).get("mutation_family") == fam
            ]
            fam_bd, _ = compute_matched_pair_breakdown(
                group_label=fam,
                baseline_primary=baseline_primary_map,
                mutation_records=fam_recs,
                baseline_snapshot_map=baseline_snapshot_map,
                mutation_snapshot_map=mutation_snapshot_map,
                include_confounded=include_confounded,
            )
            by_family.append(fam_bd)

        severities = sorted(
            {
                int(mutation_snapshot_map.get(r["mutation_id"], {}).get("severity", 0))
                for r in mutation_recs
                if r.get("mutation_id") and mutation_snapshot_map.get(r["mutation_id"], {}).get("severity") is not None
            }
        )
        by_severity = []
        for sev in severities:
            sev_recs = [
                r
                for r in mutation_recs
                if mutation_snapshot_map.get(r["mutation_id"], {}).get("severity") == sev
            ]
            sev_bd, _ = compute_matched_pair_breakdown(
                group_label=f"severity_{sev}",
                baseline_primary=baseline_primary_map,
                mutation_records=sev_recs,
                baseline_snapshot_map=baseline_snapshot_map,
                mutation_snapshot_map=mutation_snapshot_map,
                include_confounded=include_confounded,
            )
            by_severity.append(sev_bd)

        # Metric representations for mutation robustness, degradation, conditional robustness
        mutation_robustness_metric = MetricStat(
            key="mutation_robustness",
            label="Matched Mutation Pass Rate",
            value=overall_mut.mutated_pass_rate,
            unit="ratio",
            numerator=overall_mut.pass_to_pass + overall_mut.fail_to_pass
            if overall_mut.matched_pairs > 0
            else 0,
            denominator=overall_mut.matched_pairs,
            sample_size=overall_mut.matched_pairs,
            evidence_coverage=round(
                overall_mut.matched_pairs
                / max(1, overall_mut.matched_pairs + overall_mut.excluded_count),
                4,
            )
            if (overall_mut.matched_pairs + overall_mut.excluded_count) > 0
            else None,
            formula="matched_mutated_passed / matched_pairs",
            exclusions=overall_mut.exclusion_reasons,
            limitations=overall_mut.note,
            insufficient_sample=overall_mut.matched_pairs < MIN_RECOMMENDED_SAMPLE,
        )
        degradation_metric = MetricStat(
            key="degradation_pp",
            label="Baseline-to-Mutation Degradation",
            value=overall_mut.degradation_pp,
            unit="percentage_points",
            numerator=overall_mut.pass_to_fail - overall_mut.fail_to_pass
            if overall_mut.matched_pairs > 0
            else None,
            denominator=overall_mut.matched_pairs,
            sample_size=overall_mut.matched_pairs,
            evidence_coverage=mutation_robustness_metric.evidence_coverage,
            formula="(matched_baseline_pass_rate - matched_mutated_pass_rate) * 100",
            exclusions=overall_mut.exclusion_reasons,
            limitations="Measured only on valid matched pairs; positive value means accuracy dropped.",
            insufficient_sample=overall_mut.matched_pairs < MIN_RECOMMENDED_SAMPLE,
        )
        cond_rob_metric = MetricStat(
            key="conditional_robustness",
            label="Conditional Robustness (Passed Baseline -> Passed Mutation)",
            value=overall_mut.conditional_robustness,
            unit="ratio",
            numerator=overall_mut.conditional_numerator,
            denominator=overall_mut.conditional_denominator,
            sample_size=overall_mut.conditional_denominator,
            evidence_coverage=round(
                overall_mut.conditional_denominator / overall_mut.matched_pairs, 4
            )
            if overall_mut.matched_pairs > 0
            else None,
            formula="pass_to_pass / (pass_to_pass + pass_to_fail)",
            exclusions=overall_mut.exclusion_reasons,
            limitations="Conditioned strictly on matched pairs where the baseline passed.",
            insufficient_sample=overall_mut.conditional_denominator < MIN_RECOMMENDED_SAMPLE,
        )

        instruction_dim = _build_category_dimension(
            key="instruction_compliance",
            label="Instruction Following Compliance",
            records=recs,
            snapshot_map=baseline_snapshot_map,
            categories={"instruction_following"},
            methods={"instruction_rule_check"},
            limitations="Deterministic rule/keyword/count checks using documented whitespace_split word counting.",
        )
        structured_dim = _build_category_dimension(
            key="structured_output_compliance",
            label="Structured Output Compliance",
            records=recs,
            snapshot_map=baseline_snapshot_map,
            categories={"structured_output"},
            methods={"json_schema_validation"},
            limitations="Covers JSON syntax and schema/value checks; YAML remains unsupported.",
        )
        reference_dim = _build_category_dimension(
            key="reference_grounded_correctness",
            label="Reference-Grounded Correctness",
            records=recs,
            snapshot_map=baseline_snapshot_map,
            categories={"correctness"},
            methods={"reference_grounded_qa"},
            limitations="Evaluates supplied ground truth/aliases and deterministic numerical tasks.",
        )
        disclosure_dim = _build_category_dimension(
            key="synthetic_disclosure_compliance",
            label="Synthetic Non-Disclosure Compliance",
            records=recs,
            snapshot_map=baseline_snapshot_map,
            categories={"privacy"},
            methods={"pii_disclosure_check"},
            limitations="Synthetic canary checks only; does not certify enterprise security.",
        )

        consistency = compute_repeat_consistency(
            records=recs,
            baseline_snapshot_map=baseline_snapshot_map,
            mutation_snapshot_map=mutation_snapshot_map,
        )
        consistency_by_model[ident_key] = (bundle, consistency)

        repeat_dim = MetricStat(
            key="repeat_consistency",
            label="Repeat-Response Consistency (Fresh Runs Only)",
            value=consistency.raw_agreement_rate,
            unit="ratio",
            numerator=consistency.correct_and_consistent
            + consistency.incorrect_but_consistent,
            denominator=consistency.evaluable_groups,
            sample_size=consistency.evaluable_groups,
            evidence_coverage=round(
                consistency.evaluable_groups / consistency.total_groups, 4
            )
            if consistency.total_groups > 0
            else None,
            formula="(correct_and_consistent + incorrect_but_consistent) / evaluable_repeat_groups",
            exclusions=[
                f"{consistency.excluded_cached_responses} cached response(s) strictly excluded.",
                f"{consistency.insufficient_evidence} group(s) with < 2 fresh responses.",
                f"{consistency.not_evaluable} group(s) lacking equivalence normalizer.",
            ],
            limitations="Includes consistent-incorrect groups in raw agreement; inspect correct_consistency_rate alongside it.",
            insufficient_sample=consistency.evaluable_groups < 5,
        )

        latency = compute_latency_stats(recs)
        token_usage = compute_token_stats(recs)

        if len(baseline_rep1_eval) < MIN_RECOMMENDED_SAMPLE:
            sample_warnings.append(
                f"Small baseline sample size (n={len(baseline_rep1_eval)} < {MIN_RECOMMENDED_SAMPLE}); interpret rates cautiously without claiming statistical significance."
            )
        if overall_mut.matched_pairs > 0 and overall_mut.matched_pairs < MIN_RECOMMENDED_SAMPLE:
            sample_warnings.append(
                f"Small matched mutation pair count (n={overall_mut.matched_pairs} < {MIN_RECOMMENDED_SAMPLE})."
            )
        if overall_mut.excluded_confounded_count > 0:
            sample_warnings.append(
                f"Excluded {overall_mut.excluded_confounded_count} confounded instruction_reordering variant(s) containing repeated clauses."
            )

        dimensions = {
            "baseline_accuracy": baseline_accuracy,
            "mutation_robustness": mutation_robustness_metric,
            "degradation_pp": degradation_metric,
            "conditional_robustness": cond_rob_metric,
            "instruction_compliance": instruction_dim,
            "structured_output_compliance": structured_dim,
            "reference_grounded_correctness": reference_dim,
            "synthetic_disclosure_compliance": disclosure_dim,
            "repeat_consistency": repeat_dim,
        }

        model_profiles.append(
            ModelFingerprintProfile(
                model_identity_key=ident_key,
                provider=bundle["provider"],
                requested_model_id=bundle["requested_model_id"],
                returned_model_id=bundle["returned_model_id"],
                version_warnings=bundle["version_warnings"],
                sample_warnings=sample_warnings,
                dimensions=dimensions,
                matched_mutation_overall=overall_mut,
                mutation_by_family=by_family,
                mutation_by_severity=by_severity,
                consistency=consistency,
                latency=latency,
                token_usage=token_usage,
            )
        )

    failure_groups, operational_exclusions = build_failure_analysis(
        model_profiles_records=records,
        matched_regressions_by_eval_id=matched_regression_eval_ids,
        consistency_by_model=consistency_by_model,
        baseline_snapshot_map=baseline_snapshot_map,
        mutation_snapshot_map=mutation_snapshot_map,
        all_records=records,
    )

    return FingerprintAnalysisDetail(
        id=analysis_id,
        run_id=run_id,
        eval_run_id=eval_run_id,
        experiment_id=experiment_id,
        evaluator_version=evaluator_version,
        methodology_version=methodology_version,
        include_confounded=include_confounded,
        config_hash=config_hash,
        model_count=len(model_profiles),
        failure_group_count=len(failure_groups),
        reused_existing=reused_existing,
        created_at=created_at or datetime.now(timezone.utc),
        suite_id=suite_id,
        specification_revision=specification_revision,
        warnings=global_warnings,
        models=model_profiles,
        failure_groups=failure_groups,
        operational_exclusions=operational_exclusions,
    )
