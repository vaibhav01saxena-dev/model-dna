"""Deterministic controlled mutation orchestrator with deduplication and integrity checks."""

import hashlib
import json
from datetime import datetime, timezone
from random import Random
from uuid import uuid4

from app.exceptions import AppError
from app.mutations.operators import OPERATOR_VERSION, OperatorSkip, apply_mutation_operator
from app.mutations.protection import validate_mutation_integrity
from app.schemas.mutations import (
    MAX_VARIANTS_PER_REQUEST,
    MutatedTestCaseSchema,
    MutationGenerateRequest,
    MutationRejectionSchema,
)
from app.schemas.test_generation import TestCaseSchema, TestSuiteDetail
from app.test_generation.hashing import compute_case_content_hash


def compute_mutation_config_hash(
    *,
    suite_id: str,
    suite_revision: int,
    families: list[str],
    severity: int,
    max_variants_per_case: int,
    seed: int,
    parent_case_ids: list[str],
) -> str:
    """Compute a deterministic hash identifying an exact mutation generation config."""
    canonical = json.dumps(
        {
            "suite_id": suite_id,
            "suite_revision": suite_revision,
            "families": sorted(set(families)),
            "severity": severity,
            "max_variants_per_case": max_variants_per_case,
            "seed": seed,
            "parent_case_ids": sorted(parent_case_ids),
            "operator_version": OPERATOR_VERSION,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def generate_mutations_for_suite(
    *,
    suite: TestSuiteDetail,
    request: MutationGenerateRequest,
    run_id: str,
    existing_hashes: set[str] | None = None,
) -> tuple[list[MutatedTestCaseSchema], list[MutationRejectionSchema], list[TestCaseSchema], str]:
    """Generate single-family controlled mutations for an approved, non-stale suite."""
    if suite.is_stale or suite.review_status != "approved":
        raise AppError(
            code="SUITE_NOT_ELIGIBLE_FOR_MUTATION",
            message=(
                "Mutations can only be generated from an approved, non-stale baseline test suite "
                f"(current review_status='{suite.review_status}', is_stale={suite.is_stale})."
            ),
            status_code=409,
        )

    valid_cases = [c for c in suite.test_cases if c.validation_status == "valid"]
    if request.parent_case_ids:
        selected_set = set(request.parent_case_ids)
        target_cases = [c for c in valid_cases if c.id in selected_set]
        if not target_cases:
            raise AppError(
                code="NO_VALID_PARENT_CASES",
                message="None of the requested parent_case_ids belong to valid baseline cases in this suite.",
                status_code=422,
            )
    else:
        target_cases = valid_cases

    if not target_cases:
        raise AppError(
            code="NO_VALID_PARENT_CASES",
            message="Suite contains zero valid baseline cases eligible for mutation.",
            status_code=422,
        )

    # Deduplicate families while preserving order
    unique_families = list(dict.fromkeys(request.families))
    config_hash = compute_mutation_config_hash(
        suite_id=suite.id,
        suite_revision=suite.specification_revision,
        families=unique_families,
        severity=request.severity,
        max_variants_per_case=request.max_variants_per_case,
        seed=request.seed,
        parent_case_ids=[c.id for c in target_cases],
    )

    seen_hashes: set[str] = set(existing_hashes or set())
    generated: list[MutatedTestCaseSchema] = []
    rejections: list[MutationRejectionSchema] = []
    now = datetime.now(timezone.utc)

    for case in target_cases:
        # Rotate families deterministically per case so each case receives bounded coverage
        families_for_case = unique_families[: request.max_variants_per_case]
        for family in families_for_case:
            if len(generated) >= MAX_VARIANTS_PER_REQUEST:
                rejections.append(
                    MutationRejectionSchema(
                        id=f"mrej_{uuid4().hex[:12]}",
                        run_id=run_id,
                        suite_id=suite.id,
                        parent_case_id=case.id,
                        mutation_family=family,
                        severity=request.severity,
                        reason_code="request_variant_limit_reached",
                        reason_detail=f"Stopped generation at hard limit of {MAX_VARIANTS_PER_REQUEST} variants per request.",
                    )
                )
                break

            seed_digest = hashlib.sha256(
                f"{request.seed}:{case.content_hash}:{family}:{request.severity}".encode("utf-8")
            ).digest()
            case_seed = int.from_bytes(seed_digest[:8], "big")
            local_rng = Random(case_seed)
            try:
                op_res = apply_mutation_operator(
                    case=case,
                    family=family,
                    severity=request.severity,
                    rng=local_rng,
                )
            except OperatorSkip as skip:
                rejections.append(
                    MutationRejectionSchema(
                        id=f"mrej_{uuid4().hex[:12]}",
                        run_id=run_id,
                        suite_id=suite.id,
                        parent_case_id=case.id,
                        mutation_family=family,
                        severity=request.severity,
                        reason_code=skip.reason_code,
                        reason_detail=skip.reason_detail,
                    )
                )
                continue

            is_valid, val_errors = validate_mutation_integrity(
                baseline_case=case,
                mutated_prompt=op_res.mutated_prompt,
                mutation_family=family,
            )
            if not is_valid:
                rejections.append(
                    MutationRejectionSchema(
                        id=f"mrej_{uuid4().hex[:12]}",
                        run_id=run_id,
                        suite_id=suite.id,
                        parent_case_id=case.id,
                        mutation_family=family,
                        severity=request.severity,
                        reason_code="integrity_validation_failed",
                        reason_detail="; ".join(val_errors),
                        candidate_prompt=op_res.mutated_prompt,
                    )
                )
                continue

            outcome_dict = case.expected_outcome.model_dump(mode="json")
            mut_hash = compute_case_content_hash(
                input_prompt=op_res.mutated_prompt,
                system_instructions=case.system_instructions,
                reference_context=case.reference_context,
                expected_outcome=outcome_dict,
                evaluation_method=case.evaluation_method,
                evaluation_parameters={
                    **case.evaluation_parameters,
                    "mutation_family": family,
                    "severity": request.severity,
                },
            )

            if mut_hash in seen_hashes or mut_hash == case.content_hash:
                rejections.append(
                    MutationRejectionSchema(
                        id=f"mrej_{uuid4().hex[:12]}",
                        run_id=run_id,
                        suite_id=suite.id,
                        parent_case_id=case.id,
                        mutation_family=family,
                        severity=request.severity,
                        reason_code="duplicate_mutation",
                        reason_detail="Candidate mutation duplicates an existing variant or baseline hash.",
                        candidate_prompt=op_res.mutated_prompt,
                    )
                )
                continue

            seen_hashes.add(mut_hash)
            generated.append(
                MutatedTestCaseSchema(
                    id=f"mut_{uuid4().hex[:12]}",
                    run_id=run_id,
                    suite_id=suite.id,
                    experiment_id=suite.experiment_id,
                    parent_case_id=case.id,
                    baseline_content_hash=case.content_hash,
                    suite_revision=suite.specification_revision,
                    mutation_family=family,
                    severity=request.severity,
                    operator_version=OPERATOR_VERSION,
                    seed=request.seed,
                    original_prompt=case.input_prompt,
                    mutated_prompt=op_res.mutated_prompt,
                    reference_context=case.reference_context,
                    system_instructions=case.system_instructions,
                    expected_outcome=case.expected_outcome,
                    evaluation_method=case.evaluation_method,
                    transformation_details=op_res.transformation_details,
                    equivalence_assurance=op_res.equivalence_assurance,
                    validation_status="valid",
                    validation_errors=[],
                    review_status="pending_review",
                    reviewer_note=None,
                    is_stale=False,
                    stale_reason=None,
                    content_hash=mut_hash,
                    created_at=now,
                    updated_at=now,
                )
            )

        if len(generated) >= MAX_VARIANTS_PER_REQUEST:
            break

    return generated, rejections, target_cases, config_hash
