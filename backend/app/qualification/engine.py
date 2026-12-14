"""Deterministic Model Qualification and Decision Engine orchestrator."""

from datetime import datetime, timezone
from typing import Any

from app.qualification.mapper import evaluate_requirement_for_model
from app.qualification.ranking import rank_qualified_models
from app.schemas.fingerprint import FingerprintAnalysisDetail, ModelFingerprintProfile
from app.schemas.qualification import (
    ModelQualificationDecision,
    QualificationPolicyConfig,
    QualificationReportDetail,
    QualificationStatus,
)

QUALIFICATION_METHODOLOGY_VERSION = "qualification_v1"


def _effective_soft_weights(
    specs: list[dict[str, Any]],
    policy: QualificationPolicyConfig,
) -> dict[str, float]:
    """
    Use explicit policy soft_preferences; if absent, inspect explicit soft spec weights
    without ever inventing missing weights.
    """
    if policy.soft_preferences:
        return dict(policy.soft_preferences)
    derived: dict[str, float] = {}
    category_to_metric = {
        "correctness": "reference_grounded_correctness",
        "structured_output": "structured_output_compliance",
        "instruction_following": "instruction_compliance",
        "privacy": "synthetic_disclosure_compliance",
        "robustness": "conditional_robustness",
        "consistency": "repeat_consistency",
        "latency": "latency_p95_ms",
        "token_cost": "tokens_mean_total",
    }
    for sp in specs:
        w = sp.get("evaluation_weight")
        if sp.get("constraint_type") == "soft" and isinstance(w, (int, float)) and w > 0:
            mkey = category_to_metric.get(str(sp.get("category")))
            if mkey:
                derived[mkey] = float(w)
    return derived


def qualify_fingerprint_against_specs(
    *,
    report_id: str,
    policy_id: str,
    policy_hash: str,
    analysis: FingerprintAnalysisDetail,
    approved_specs: list[dict[str, Any]],
    records_by_model_key: dict[str, list[dict[str, Any]]],
    baseline_snapshot_map: dict[str, dict[str, Any]],
    policy: QualificationPolicyConfig,
    evidence_origin_label: str,
    created_at: datetime | None = None,
    reused_existing: bool = False,
) -> QualificationReportDetail:
    """
    Produce deterministic Qualified / Disqualified / Inconclusive / Not Evaluated verdicts
    for each model identity against approved specifications without external AI calls.
    """
    profiles_by_key: dict[str, ModelFingerprintProfile] = {
        m.model_identity_key: m for m in analysis.models
    }
    decisions: list[ModelQualificationDecision] = []
    global_warnings: list[str] = list(analysis.warnings)

    if evidence_origin_label == "synthetic_or_mocked_demo":
        global_warnings.append(
            "Evidence is marked demonstration/synthetic; qualification reflects fixture behavior, not live production reliability."
        )

    for profile in analysis.models:
        mkey = profile.model_identity_key
        mrecords = records_by_model_key.get(mkey, [])
        outcomes = [
            evaluate_requirement_for_model(
                spec=sp,
                profile=profile,
                model_records=mrecords,
                baseline_snapshot_map=baseline_snapshot_map,
                policy=policy,
            )
            for sp in approved_specs
        ]

        hard_outcomes = [o for o in outcomes if o.constraint_type == "hard"]
        soft_outcomes = [o for o in outcomes if o.constraint_type == "soft"]

        hard_sat = sum(1 for o in hard_outcomes if o.status == "satisfied")
        hard_viol = sum(1 for o in hard_outcomes if o.status == "violated")
        hard_inc = sum(1 for o in hard_outcomes if o.status == "inconclusive")
        hard_ne = sum(1 for o in hard_outcomes if o.status == "not_evaluated")

        soft_sat = sum(1 for o in soft_outcomes if o.status == "satisfied")
        soft_viol = sum(1 for o in soft_outcomes if o.status == "violated")

        any_evaluable = any(o.status in ("satisfied", "violated", "inconclusive") for o in outcomes)

        q_status: QualificationStatus
        if not any_evaluable or (outcomes and all(o.status == "not_evaluated" for o in outcomes)):
            q_status = "not_evaluated"
            expl = "No relevant experimental evidence exists for any approved requirement."
        elif hard_viol > 0:
            q_status = "disqualified"
            expl = f"Disqualified: {hard_viol} mandatory (hard) requirement(s) violated."
        elif hard_inc > 0 or hard_ne > 0:
            q_status = "inconclusive"
            expl = (
                f"Inconclusive: {hard_inc} inconclusive and {hard_ne} unevaluated mandatory "
                "requirement(s) prevent qualification."
            )
        elif soft_outcomes and hard_outcomes == [] and all(o.status != "satisfied" for o in soft_outcomes):
            q_status = "inconclusive"
            expl = "No satisfied soft or hard constraints established."
        else:
            q_status = "qualified"
            expl = f"Qualified: all {hard_sat} mandatory requirement(s) satisfied with required coverage."

        hard_violations = [
            f"[{o.specification_id}] {o.explanation}"
            for o in hard_outcomes
            if o.status == "violated"
        ]
        missing_reasons = [
            f"[{o.specification_id}] {o.reason_code}: {o.explanation}"
            for o in outcomes
            if o.status in ("inconclusive", "not_evaluated")
        ]
        warnings = list(profile.version_warnings) + list(profile.sample_warnings)

        decisions.append(
            ModelQualificationDecision(
                model_identity_key=mkey,
                provider=profile.provider,
                requested_model_id=profile.requested_model_id,
                returned_model_id=profile.returned_model_id,
                qualification_status=q_status,
                qualified=(q_status == "qualified"),
                hard_satisfied_count=hard_sat,
                hard_violated_count=hard_viol,
                hard_inconclusive_count=hard_inc,
                hard_not_evaluated_count=hard_ne,
                soft_satisfied_count=soft_sat,
                soft_violated_count=soft_viol,
                requirement_outcomes=outcomes,
                hard_violations=hard_violations,
                missing_evidence_reasons=missing_reasons,
                warnings=warnings,
                explanation=expl,
                limitations=(
                    "Observed benchmark compliance under this test suite does not guarantee "
                    "production reliability or constitute enterprise certification."
                ),
            )
        )

    eff_weights = _effective_soft_weights(approved_specs, policy)
    ranking_status, rec_keys, is_tie, rec_summary, rank_warnings = rank_qualified_models(
        decisions=decisions,
        profiles_by_key=profiles_by_key,
        explicit_weights=eff_weights,
    )
    global_warnings.extend(rank_warnings)

    counts = {
        s: sum(1 for d in decisions if d.qualification_status == s)
        for s in ("qualified", "disqualified", "inconclusive", "not_evaluated")
    }

    return QualificationReportDetail(
        id=report_id,
        experiment_id=analysis.experiment_id,
        run_id=analysis.run_id,
        eval_run_id=analysis.eval_run_id,
        analysis_id=analysis.id,
        policy_id=policy_id,
        policy_name=policy.name,
        policy_hash=policy_hash,
        specification_revision=analysis.specification_revision,
        evaluator_version=analysis.evaluator_version,
        fingerprint_methodology_version=analysis.methodology_version,
        qualification_methodology_version=QUALIFICATION_METHODOLOGY_VERSION,
        evidence_origin_label=evidence_origin_label,
        qualified_count=counts["qualified"],
        disqualified_count=counts["disqualified"],
        inconclusive_count=counts["inconclusive"],
        not_evaluated_count=counts["not_evaluated"],
        recommended_model_keys=rec_keys,
        reused_existing=reused_existing,
        created_at=created_at or datetime.now(timezone.utc),
        policy=policy,
        approved_specifications=approved_specs,
        ranking_status=ranking_status,
        is_tie=is_tie,
        recommendation_summary=rec_summary,
        global_warnings=global_warnings,
        decisions=decisions,
    )
