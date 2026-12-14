"""API endpoints for Controlled Mutation Engine (Prompt 04)."""

from fastapi import APIRouter, Depends, Response, status

from app.config import Settings, get_settings
from app.schemas.mutations import (
    MutationBulkReviewRequest,
    MutationGenerateRequest,
    MutationReviewRequest,
    SuiteMutationsResponse,
)
from app.storage.mutations_db import (
    bulk_review_mutations,
    generate_and_save_mutations,
    get_suite_mutations,
    review_mutation,
)

router = APIRouter(prefix="/api", tags=["mutations"])


@router.post(
    "/test-suites/{suite_id}/mutations/generate",
    response_model=SuiteMutationsResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate controlled prompt mutations",
    description="Generates deterministic single-family prompt mutations for an approved, non-stale baseline suite.",
)
def generate_suite_mutations(
    suite_id: str,
    payload: MutationGenerateRequest,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> SuiteMutationsResponse:
    result = generate_and_save_mutations(
        settings.resolved_database_path, suite_id, payload
    )
    if result.reused_existing:
        response.status_code = status.HTTP_200_OK
    return result


@router.get(
    "/test-suites/{suite_id}/mutations",
    response_model=SuiteMutationsResponse,
    summary="List suite mutations",
    description="Retrieves generated mutations, rejection reasons, staleness status, and coverage counts.",
)
def list_suite_mutations(
    suite_id: str, settings: Settings = Depends(get_settings)
) -> SuiteMutationsResponse:
    return get_suite_mutations(settings.resolved_database_path, suite_id)


@router.patch(
    "/mutations/{mutation_id}/review",
    response_model=SuiteMutationsResponse,
    summary="Approve or reject a mutation",
    description="Records human review approval or rejection for a single mutation variant.",
)
def patch_mutation_review(
    mutation_id: str,
    payload: MutationReviewRequest,
    settings: Settings = Depends(get_settings),
) -> SuiteMutationsResponse:
    return review_mutation(settings.resolved_database_path, mutation_id, payload)


@router.post(
    "/test-suites/{suite_id}/mutations/review-bulk",
    response_model=SuiteMutationsResponse,
    summary="Batch approve or reject mutations",
    description="Records human review decisions for a batch of non-stale valid mutations.",
)
def post_bulk_mutation_review(
    suite_id: str,
    payload: MutationBulkReviewRequest,
    settings: Settings = Depends(get_settings),
) -> SuiteMutationsResponse:
    return bulk_review_mutations(settings.resolved_database_path, suite_id, payload)
