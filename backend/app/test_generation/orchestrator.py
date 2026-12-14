"""Deterministic baseline test suite generation orchestrator."""

from datetime import datetime, timezone
from random import Random
from typing import Any
from uuid import uuid4

from app.exceptions import AppError
from app.schemas.compiler import CompiledSpecification
from app.schemas.test_generation import (
    GenerateSuiteRequest,
    ReadinessReport,
    SuiteReadinessStatus,
    SuiteReviewStatus,
    TestCaseSchema,
)
from app.test_generation.generators import GENERATOR_REGISTRY
from app.test_generation.ground_truth import validate_test_case
from app.test_generation.hashing import (
    compute_case_content_hash,
    compute_generation_config_hash,
)
from app.test_generation.readiness import compute_suite_readiness
from app.test_generation.templates import GenerationContext

GENERATOR_VERSION = "baseline_generator_v1"


def build_baseline_suite(
    *,
    experiment_id: str,
    compilation_id: str,
    specification_revision: int,
    approved_specs: list[CompiledSpecification],
    datasets_by_id: dict[str, dict[str, Any]],
    request: GenerateSuiteRequest,
    suite_id: str,
) -> tuple[
    list[CompiledSpecification],
    list[TestCaseSchema],
    ReadinessReport,
    SuiteReviewStatus,
    SuiteReadinessStatus,
    str,
    list[dict[str, str]],
]:
    """Generate deterministic, deduplicated, validated baseline test cases."""
    if request.specification_ids:
        requested_set = set(request.specification_ids)
        selected_specs = [s for s in approved_specs if s.id in requested_set]
        if not selected_specs:
            raise AppError(
                code="SPECIFICATION_SELECTION_EMPTY",
                message="None of the requested specification_ids belong to the approved compilation.",
                status_code=422,
            )
    else:
        selected_specs = list(approved_specs)

    for ds_id in request.dataset_ids:
        if ds_id not in datasets_by_id:
            raise AppError(
                code="DATASET_NOT_FOUND",
                message=f"Selected dataset '{ds_id}' does not exist.",
                status_code=404,
            )

    config_hash = compute_generation_config_hash(
        compilation_id=compilation_id,
        specification_revision=specification_revision,
        specification_ids=[s.id for s in selected_specs],
        dataset_ids=request.dataset_ids,
        max_cases_per_spec=request.max_cases_per_spec,
        seed=request.seed,
        generator_version=GENERATOR_VERSION,
    )

    rng = Random(request.seed)
    ctx = GenerationContext(
        experiment_id=experiment_id,
        suite_id=suite_id,
        max_cases_per_spec=request.max_cases_per_spec,
        rng=rng,
        datasets_by_id=datasets_by_id,
        selected_dataset_ids=request.dataset_ids,
    )

    specs_by_id = {s.id: s for s in selected_specs}
    missing_data_by_spec: dict[str, list[str]] = {}
    cases_by_hash: dict[str, TestCaseSchema] = {}
    now = datetime.now(timezone.utc)

    for spec in selected_specs:
        generator = GENERATOR_REGISTRY.get(spec.category, GENERATOR_REGISTRY["custom_unsupported"])
        candidates, missing_reasons = generator.generate(spec, ctx)
        if missing_reasons:
            missing_data_by_spec[spec.id] = missing_reasons

        for cand in candidates:
            outcome_dict = cand.expected_outcome.model_dump(mode="json")
            content_hash = compute_case_content_hash(
                input_prompt=cand.input_prompt,
                system_instructions=cand.system_instructions,
                reference_context=cand.reference_context,
                expected_outcome=outcome_dict,
                evaluation_method=cand.evaluation_method,
                evaluation_parameters=cand.evaluation_parameters,
            )
            if content_hash in cases_by_hash:
                existing = cases_by_hash[content_hash]
                merged_specs = list(dict.fromkeys([*existing.specification_ids, *cand.specification_ids]))
                cases_by_hash[content_hash] = existing.model_copy(
                    update={"specification_ids": merged_specs}
                )
                continue

            val_status, val_errors = validate_test_case(
                category=cand.category,
                input_prompt=cand.input_prompt,
                reference_context=cand.reference_context,
                expected_outcome=cand.expected_outcome,
                evaluation_method=cand.evaluation_method,
                specification_ids=cand.specification_ids,
                specs_by_id=specs_by_id,
            )

            cases_by_hash[content_hash] = TestCaseSchema(
                id=f"tc_{uuid4().hex[:12]}",
                suite_id=suite_id,
                experiment_id=experiment_id,
                specification_ids=cand.specification_ids,
                category=cand.category,  # type: ignore[arg-type]
                title=cand.title,
                description=cand.description,
                input_prompt=cand.input_prompt,
                system_instructions=cand.system_instructions,
                reference_context=cand.reference_context,
                expected_outcome=cand.expected_outcome,
                evaluation_method=cand.evaluation_method,
                evaluation_parameters=cand.evaluation_parameters,
                comparison_rules=cand.comparison_rules,
                required_supporting_data=cand.required_supporting_data,
                difficulty=cand.difficulty,
                ground_truth_provenance=cand.ground_truth_provenance,
                dataset_provenance=cand.dataset_provenance,
                dataset_id=cand.dataset_id,
                generation_method=cand.generation_method,
                is_user_modified=False,
                content_hash=content_hash,
                validation_status=val_status,
                validation_errors=val_errors,
                review_status=cand.review_status,
                created_at=now,
                updated_at=now,
            )

    test_cases = list(cases_by_hash.values())
    readiness, review_status, readiness_status = compute_suite_readiness(
        suite_id=suite_id,
        experiment_id=experiment_id,
        snapshot_specs=selected_specs,
        test_cases=test_cases,
        missing_data_reasons_by_spec=missing_data_by_spec,
        is_stale=False,
        preserve_approved=False,
    )

    dataset_refs = [
        {
            "id": ds_id,
            "name": datasets_by_id[ds_id]["name"],
            "version": datasets_by_id[ds_id]["version"],
        }
        for ds_id in request.dataset_ids
    ]

    return (
        selected_specs,
        test_cases,
        readiness,
        review_status,
        readiness_status,
        config_hash,
        dataset_refs,
    )
