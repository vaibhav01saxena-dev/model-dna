"""MindCompiler API endpoints for compilation, review, editing, and approval."""

from uuid import uuid4

from fastapi import APIRouter, Depends, status

from app.compiler import CompilerContext, DeterministicRuleCompiler
from app.config import Settings, get_settings
from app.schemas.compiler import (
    ApproveRequest,
    CompileRequest,
    ExperimentSpecificationsResponse,
    SpecificationUpdate,
)
from app.storage.database import (
    approve_experiment_specifications,
    delete_specification,
    get_experiment_specifications,
    revalidate_experiment_specifications,
    save_compilation_result,
    update_specification,
)

router = APIRouter(prefix="/api", tags=["mindcompiler"])


def get_compiler() -> DeterministicRuleCompiler:
    """Provide the configured RequirementCompiler implementation."""
    return DeterministicRuleCompiler()


@router.post(
    "/compile",
    response_model=ExperimentSpecificationsResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Compile natural-language requirements",
    description="Compiles requirements into structured specifications with deterministic ambiguity and conflict detection.",
)
def compile_requirements(
    payload: CompileRequest,
    settings: Settings = Depends(get_settings),
    compiler: DeterministicRuleCompiler = Depends(get_compiler),
) -> ExperimentSpecificationsResponse:
    # Verify experiment exists before running persistence
    get_experiment_specifications(settings.resolved_database_path, payload.experiment_id)

    compilation_id = f"cmp_{uuid4().hex[:12]}"
    context = CompilerContext(
        experiment_id=payload.experiment_id,
        compilation_id=compilation_id,
        has_ground_truth_dataset=payload.has_ground_truth_dataset,
        has_multilingual_dataset=payload.has_multilingual_dataset,
    )
    output = compiler.compile(payload.requirements_text, context)

    return save_compilation_result(
        settings.resolved_database_path,
        experiment_id=payload.experiment_id,
        compilation_id=compilation_id,
        raw_input=payload.requirements_text,
        has_ground_truth_dataset=payload.has_ground_truth_dataset,
        has_multilingual_dataset=payload.has_multilingual_dataset,
        output=output,
    )


@router.get(
    "/experiments/{experiment_id}/specifications",
    response_model=ExperimentSpecificationsResponse,
    summary="Retrieve compiled specifications",
    description="Returns the latest compiled specifications, ambiguities, conflicts, and approval state for an experiment.",
)
def list_experiment_specifications(
    experiment_id: str,
    settings: Settings = Depends(get_settings),
) -> ExperimentSpecificationsResponse:
    return get_experiment_specifications(settings.resolved_database_path, experiment_id)


@router.patch(
    "/specifications/{specification_id}",
    response_model=ExperimentSpecificationsResponse,
    summary="Edit a compiled specification",
    description="Updates specification fields, invalidates any prior approval, and revalidates the specification set.",
)
def patch_specification(
    specification_id: str,
    payload: SpecificationUpdate,
    settings: Settings = Depends(get_settings),
) -> ExperimentSpecificationsResponse:
    return update_specification(
        settings.resolved_database_path, specification_id, payload
    )


@router.delete(
    "/specifications/{specification_id}",
    response_model=ExperimentSpecificationsResponse,
    summary="Delete a compiled specification",
    description="Removes a specification, invalidates any prior approval, and revalidates remaining items.",
)
def remove_specification(
    specification_id: str,
    settings: Settings = Depends(get_settings),
) -> ExperimentSpecificationsResponse:
    return delete_specification(settings.resolved_database_path, specification_id)


@router.post(
    "/experiments/{experiment_id}/specifications/validate",
    response_model=ExperimentSpecificationsResponse,
    summary="Revalidate experiment specifications",
    description="Re-evaluates ambiguities, conflicts, and approval readiness for the current specification set.",
)
def validate_specifications(
    experiment_id: str,
    settings: Settings = Depends(get_settings),
) -> ExperimentSpecificationsResponse:
    return revalidate_experiment_specifications(
        settings.resolved_database_path, experiment_id
    )


@router.post(
    "/experiments/{experiment_id}/specifications/approve",
    response_model=ExperimentSpecificationsResponse,
    summary="Approve reviewed specifications",
    description="Approves the reviewed specification set when zero blocking ambiguities, conflicts, or unsupported items remain.",
)
def approve_specifications(
    experiment_id: str,
    payload: ApproveRequest | None = None,
    settings: Settings = Depends(get_settings),
) -> ExperimentSpecificationsResponse:
    note = payload.reviewer_note if payload else None
    return approve_experiment_specifications(
        settings.resolved_database_path, experiment_id, reviewer_note=note
    )
