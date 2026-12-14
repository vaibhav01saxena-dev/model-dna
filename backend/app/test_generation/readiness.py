"""Readiness, coverage, and stale-suite assessment for baseline test suites."""

from app.schemas.compiler import CompiledSpecification
from app.schemas.test_generation import (
    ReadinessReport,
    SuiteReadinessStatus,
    SuiteReviewStatus,
    TestCaseSchema,
)


def compute_suite_readiness(
    *,
    suite_id: str,
    experiment_id: str,
    snapshot_specs: list[CompiledSpecification],
    test_cases: list[TestCaseSchema],
    missing_data_reasons_by_spec: dict[str, list[str]] | None = None,
    is_stale: bool = False,
    stale_reason: str | None = None,
    preserve_approved: bool = False,
) -> tuple[ReadinessReport, SuiteReviewStatus, SuiteReadinessStatus]:
    """Compute honest requirement coverage, blocking reasons, and baseline readiness."""
    missing_map = missing_data_reasons_by_spec or {}
    total_specs = len(snapshot_specs)
    valid_cases = [c for c in test_cases if c.validation_status == "valid"]
    invalid_cases = [c for c in test_cases if c.validation_status == "invalid"]
    unsupported_cases = [c for c in test_cases if c.validation_status == "unsupported"]

    valid_spec_ids: set[str] = {
        sid
        for case in valid_cases
        for sid in case.specification_ids
    }

    uncovered_ids: list[str] = []
    lacking_data_ids: list[str] = []
    clarification_ids: list[str] = []
    unsupported_spec_ids: list[str] = []
    pending_future_ids: list[str] = []

    for spec in snapshot_specs:
        if spec.category == "custom_unsupported" or spec.compilation_status == "unsupported":
            unsupported_spec_ids.append(spec.id)
        if spec.review_status == "needs_clarification":
            clarification_ids.append(spec.id)
        if spec.category in ("consistency", "robustness", "token_cost", "latency"):
            pending_future_ids.append(spec.id)
        if spec.id in missing_map and missing_map[spec.id]:
            lacking_data_ids.append(spec.id)
        elif spec.id not in valid_spec_ids:
            # Check if a valid case covers it; if not and it requires supporting data, flag lacking data
            if spec.compilation_status == "needs_supporting_data" or spec.dependencies:
                if spec.category in ("correctness", "multilingual"):
                    lacking_data_ids.append(spec.id)
            uncovered_ids.append(spec.id)

    covered_count = sum(1 for spec in snapshot_specs if spec.id in valid_spec_ids)
    coverage_ratio = round(covered_count / total_specs, 4) if total_specs > 0 else 0.0

    required_future: list[str] = [
        "Multi-model Execution Engine & free-tier provider adapters (Phase 3+)",
        "Deterministic & automated response evaluators (Phase 4+)",
    ]
    if any(s.category == "robustness" for s in snapshot_specs):
        required_future.append("Controlled Prompt Mutation Engine (Prompt 04)")
    if any(s.category == "consistency" for s in snapshot_specs):
        required_future.append("Repeated trial execution for consistency scoring (Phase 3+)")

    blocking_reasons: list[str] = []
    if is_stale:
        blocking_reasons.append(
            stale_reason
            or "Originating MindCompiler specifications have changed since this suite was generated."
        )
    if len(valid_cases) == 0:
        blocking_reasons.append("Suite contains zero valid baseline test cases.")
    if invalid_cases:
        blocking_reasons.append(
            f"{len(invalid_cases)} test case(s) failed ground-truth or contract validation."
        )
    if unsupported_cases or unsupported_spec_ids:
        blocking_reasons.append(
            f"{len(set(unsupported_spec_ids))} specification(s) have unsupported evaluation contracts."
        )
    if lacking_data_ids:
        blocking_reasons.append(
            f"{len(set(lacking_data_ids))} specification(s) are missing required benchmark datasets."
        )
    if uncovered_ids:
        blocking_reasons.append(
            f"{len(set(uncovered_ids))} approved specification(s) have no valid test coverage."
        )

    can_approve = (
        not is_stale
        and len(valid_cases) > 0
        and len(invalid_cases) == 0
        and len(unsupported_cases) == 0
        and len(lacking_data_ids) == 0
        and len(uncovered_ids) == 0
    )

    if is_stale:
        readiness_status: SuiteReadinessStatus = "stale"
        review_status: SuiteReviewStatus = "blocked"
    elif len(valid_cases) == 0 or invalid_cases:
        readiness_status = "not_ready"
        review_status = "blocked"
    elif lacking_data_ids or uncovered_ids or unsupported_spec_ids:
        readiness_status = "baseline_ready_partial"
        review_status = "blocked"
    else:
        readiness_status = "baseline_ready"
        review_status = "approved" if preserve_approved else "needs_review"

    stale_refs = [s.id for s in snapshot_specs] if is_stale else []

    report = ReadinessReport(
        suite_id=suite_id,
        experiment_id=experiment_id,
        total_approved_specifications=total_specs,
        covered_specifications=covered_count,
        uncovered_specification_ids=sorted(set(uncovered_ids)),
        specs_lacking_supporting_data=sorted(set(lacking_data_ids)),
        specs_requiring_clarification=sorted(set(clarification_ids)),
        specs_unsupported=sorted(set(unsupported_spec_ids)),
        specs_pending_future_phases=sorted(set(pending_future_ids)),
        requirement_coverage_ratio=coverage_ratio,
        total_test_cases=len(test_cases),
        valid_test_cases=len(valid_cases),
        invalid_test_cases=len(invalid_cases),
        stale_specification_references=stale_refs,
        is_stale=is_stale,
        stale_reason=stale_reason,
        baseline_readiness=readiness_status,
        execution_readiness_status="blocked_future_phases_required",
        required_future_infrastructure=required_future,
        blocking_reasons=blocking_reasons,
        can_approve=can_approve,
    )
    return report, review_status, readiness_status
