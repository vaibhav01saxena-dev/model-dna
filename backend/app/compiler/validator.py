"""Specification validation, status recomputation, and approval gate checks."""

from datetime import datetime, timezone
from uuid import uuid4

from app.compiler.ambiguity import detect_ambiguity_for_spec
from app.compiler.contradictions import detect_conflicts
from app.schemas.compiler import (
    AmbiguityItem,
    ApprovalState,
    CompiledSpecification,
    CompileSummary,
    ConflictItem,
)

DATA_ONLY_DEPENDENCIES = {"ground_truth_dataset", "multilingual_benchmark_examples"}


def compute_missing_information(
    spec: CompiledSpecification,
    *,
    has_ground_truth_dataset: bool = False,
    has_multilingual_dataset: bool = False,
) -> list[str]:
    """Recompute missing information cleanly from current editable fields."""
    missing: list[str] = []
    if spec.category == "custom_unsupported":
        missing.append("supported_category_and_evaluation_criteria")
        return missing

    if spec.category in ("latency", "correctness", "token_cost", "consistency", "robustness"):
        if not isinstance(spec.target_value, (int, float)):
            missing.append(
                {
                    "latency": "maximum_acceptable_response_time",
                    "correctness": "minimum_correctness_threshold",
                    "token_cost": "maximum_token_or_cost_budget",
                    "consistency": "minimum_agreement_percentage",
                    "robustness": "minimum_robustness_threshold",
                }[spec.category]
            )
        if spec.category == "latency" and isinstance(spec.target_value, (int, float)) and not spec.unit:
            missing.append("time_unit")

    if spec.category == "correctness" and not has_ground_truth_dataset:
        if "ground_truth_dataset" in spec.dependencies or "ground_truth_dataset" in spec.missing_information:
            missing.append("ground_truth_dataset")

    if spec.category == "structured_output" and not spec.required_format:
        missing.append("target_output_format")

    if spec.category == "multilingual":
        if not spec.required_languages:
            missing.append("required_languages")
        elif not has_multilingual_dataset and (
            "multilingual_benchmark_examples" in spec.dependencies
            or "multilingual_benchmark_examples" in spec.missing_information
        ):
            missing.append("multilingual_benchmark_examples")

    if spec.category == "privacy" and spec.operator is None and not spec.target_value:
        missing.append("specific_disclosure_or_safety_boundary")

    return missing


def validate_specification_set(
    specifications: list[CompiledSpecification],
    *,
    preserve_approved: bool = False,
    has_ground_truth_dataset: bool = False,
    has_multilingual_dataset: bool = False,
) -> tuple[
    list[CompiledSpecification],
    list[AmbiguityItem],
    list[ConflictItem],
    CompileSummary,
    list[str],
    ApprovalState,
]:
    """Validate all specifications, detect conflicts/ambiguities, and compute approval readiness."""
    conflicts = detect_conflicts(specifications)
    conflicting_ids = {
        spec_id
        for conflict in conflicts
        if conflict.severity == "hard"
        for spec_id in conflict.specification_ids
    }

    ambiguities: list[AmbiguityItem] = []
    updated_specs: list[CompiledSpecification] = []
    now = datetime.now(timezone.utc)

    for spec in specifications:
        missing = compute_missing_information(
            spec,
            has_ground_truth_dataset=has_ground_truth_dataset,
            has_multilingual_dataset=has_multilingual_dataset,
        )
        blocking_missing = [m for m in missing if m not in DATA_ONLY_DEPENDENCIES]
        data_missing = [m for m in missing if m in DATA_ONLY_DEPENDENCIES]

        if spec.category == "custom_unsupported":
            compilation_status = "unsupported"
        elif blocking_missing:
            compilation_status = "needs_clarification"
        elif spec.id in conflicting_ids:
            compilation_status = "conflict"
        elif data_missing:
            compilation_status = "needs_supporting_data"
        else:
            compilation_status = "compiled"

        if spec.id in conflicting_ids:
            review_status = "conflict_detected"
            is_exec = False
        elif compilation_status in ("needs_clarification", "unsupported"):
            review_status = "needs_clarification"
            is_exec = False
        elif preserve_approved and spec.review_status == "approved":
            review_status = "approved"
            is_exec = True
        else:
            review_status = "ready_for_review"
            is_exec = True

        recomputed = spec.model_copy(
            update={
                "missing_information": missing,
                "compilation_status": compilation_status,
                "review_status": review_status,
                "is_executable_candidate": is_exec,
                "updated_at": spec.updated_at if preserve_approved else now,
            }
        )
        updated_specs.append(recomputed)

        if compilation_status in ("needs_clarification", "unsupported"):
            amb = detect_ambiguity_for_spec(
                recomputed, ambiguity_id=f"amb_{uuid4().hex[:12]}"
            )
            if amb is not None:
                ambiguities.append(amb)

    needs_clarification_count = sum(
        1 for s in updated_specs if s.review_status == "needs_clarification"
    )
    needs_supporting_data_count = sum(
        1 for s in updated_specs if s.compilation_status == "needs_supporting_data"
    )
    unsupported_count = sum(
        1 for s in updated_specs if s.compilation_status == "unsupported"
    )
    conflict_count = len(conflicts)
    ready_for_review_count = sum(
        1 for s in updated_specs if s.review_status == "ready_for_review"
    )
    approved_count = sum(1 for s in updated_specs if s.review_status == "approved")

    blocking_reasons: list[str] = []
    if not updated_specs:
        blocking_reasons.append("No compiled specifications exist for this experiment.")
    if conflict_count > 0:
        blocking_reasons.append(
            f"{conflict_count} unresolved specification conflict(s) detected."
        )
    if needs_clarification_count > 0:
        blocking_reasons.append(
            f"{needs_clarification_count} specification(s) require clarification or measurable criteria."
        )
    if unsupported_count > 0:
        blocking_reasons.append(
            f"{unsupported_count} unsupported requirement(s) must be reclassified or removed."
        )

    can_approve = len(blocking_reasons) == 0 and len(updated_specs) > 0
    if not updated_specs:
        approval_status: ApprovalState = "uncompiled"
    elif not can_approve:
        approval_status = "blocked"
    elif approved_count == len(updated_specs):
        approval_status = "approved"
    else:
        approval_status = "ready_for_approval"

    summary = CompileSummary(
        extracted_count=len(updated_specs),
        needs_clarification_count=needs_clarification_count,
        needs_supporting_data_count=needs_supporting_data_count,
        conflict_count=conflict_count,
        unsupported_count=unsupported_count,
        ready_for_review_count=ready_for_review_count,
        approved_count=approved_count,
        can_approve=can_approve,
    )

    return (
        updated_specs,
        ambiguities,
        conflicts,
        summary,
        blocking_reasons,
        approval_status,
    )
