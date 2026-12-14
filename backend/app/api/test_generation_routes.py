"""API endpoints for benchmark datasets, baseline test generation, review, and approval."""

from fastapi import APIRouter, Depends, Response, status

from app.config import Settings, get_settings
from app.schemas.test_generation import (
    DatasetDetail,
    DatasetImportRequest,
    DatasetImportResponse,
    DatasetListResponse,
    GenerateSuiteRequest,
    ReadinessReport,
    SuiteApproveRequest,
    TestCaseCreate,
    TestCaseUpdate,
    TestSuiteDetail,
    TestSuiteListResponse,
)
from app.storage.test_suites_db import (
    add_custom_test_case,
    approve_test_suite,
    delete_test_case,
    generate_test_suite_for_experiment,
    get_dataset_detail,
    get_test_suite_detail,
    get_test_suite_readiness,
    import_custom_dataset,
    list_datasets,
    list_experiment_test_suites,
    update_test_case,
    validate_test_suite,
)

router = APIRouter(prefix="/api", tags=["test-generation"])


@router.get(
    "/datasets",
    response_model=DatasetListResponse,
    summary="List benchmark datasets",
    description="Lists curated and custom-imported benchmark datasets.",
)
def get_datasets(settings: Settings = Depends(get_settings)) -> DatasetListResponse:
    return list_datasets(settings.resolved_database_path)


@router.get(
    "/datasets/{dataset_id}",
    response_model=DatasetDetail,
    summary="Get dataset details",
    description="Retrieves dataset metadata and normalized records.",
)
def get_dataset(
    dataset_id: str, settings: Settings = Depends(get_settings)
) -> DatasetDetail:
    return get_dataset_detail(settings.resolved_database_path, dataset_id)


@router.post(
    "/datasets/import",
    response_model=DatasetImportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import custom JSON or CSV dataset",
    description="Validates and imports up to 1 MB / 200 records with explicit rejection details.",
)
def import_dataset(
    payload: DatasetImportRequest, settings: Settings = Depends(get_settings)
) -> DatasetImportResponse:
    return import_custom_dataset(settings.resolved_database_path, payload)


@router.post(
    "/experiments/{experiment_id}/test-suites",
    response_model=TestSuiteDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Generate baseline test suite",
    description="Generates a reproducible baseline test suite from approved MindCompiler specifications.",
)
def generate_test_suite(
    experiment_id: str,
    payload: GenerateSuiteRequest,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> TestSuiteDetail:
    detail = generate_test_suite_for_experiment(
        settings.resolved_database_path, experiment_id, payload
    )
    if detail.reused_existing:
        response.status_code = status.HTTP_200_OK
    return detail


@router.get(
    "/experiments/{experiment_id}/test-suites",
    response_model=TestSuiteListResponse,
    summary="List experiment test suites",
    description="Lists historical and current baseline test suites for an experiment.",
)
def list_suites(
    experiment_id: str, settings: Settings = Depends(get_settings)
) -> TestSuiteListResponse:
    return list_experiment_test_suites(settings.resolved_database_path, experiment_id)


@router.get(
    "/test-suites/{suite_id}",
    response_model=TestSuiteDetail,
    summary="Get test suite details",
    description="Retrieves a test suite, its test cases, staleness state, and readiness report.",
)
def get_suite(
    suite_id: str, settings: Settings = Depends(get_settings)
) -> TestSuiteDetail:
    return get_test_suite_detail(settings.resolved_database_path, suite_id)


@router.get(
    "/test-suites/{suite_id}/readiness",
    response_model=ReadinessReport,
    summary="Get test suite readiness report",
    description="Retrieves requirement coverage, missing datasets, staleness, and approval blockers.",
)
def get_suite_readiness(
    suite_id: str, settings: Settings = Depends(get_settings)
) -> ReadinessReport:
    return get_test_suite_readiness(settings.resolved_database_path, suite_id)


@router.post(
    "/test-suites/{suite_id}/cases",
    response_model=TestSuiteDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Add custom test case",
    description="Validates and appends a custom test case to a non-stale suite.",
)
def create_custom_case(
    suite_id: str,
    payload: TestCaseCreate,
    settings: Settings = Depends(get_settings),
) -> TestSuiteDetail:
    return add_custom_test_case(settings.resolved_database_path, suite_id, payload)


@router.patch(
    "/test-cases/{case_id}",
    response_model=TestSuiteDetail,
    summary="Edit test case",
    description="Edits a test case, invalidates suite approval, and triggers revalidation.",
)
def patch_case(
    case_id: str,
    payload: TestCaseUpdate,
    settings: Settings = Depends(get_settings),
) -> TestSuiteDetail:
    return update_test_case(settings.resolved_database_path, case_id, payload)


@router.delete(
    "/test-cases/{case_id}",
    response_model=TestSuiteDetail,
    summary="Remove test case",
    description="Removes a test case, invalidates suite approval, and recomputes readiness.",
)
def remove_case(
    case_id: str, settings: Settings = Depends(get_settings)
) -> TestSuiteDetail:
    return delete_test_case(settings.resolved_database_path, case_id)


@router.post(
    "/test-suites/{suite_id}/validate",
    response_model=TestSuiteDetail,
    summary="Revalidate test suite",
    description="Revalidates test cases and readiness for a test suite.",
)
def revalidate_suite(
    suite_id: str, settings: Settings = Depends(get_settings)
) -> TestSuiteDetail:
    return validate_test_suite(settings.resolved_database_path, suite_id)


@router.post(
    "/test-suites/{suite_id}/approve",
    response_model=TestSuiteDetail,
    summary="Approve baseline test suite",
    description="Approves a reviewed baseline test suite when non-stale and zero blockers remain.",
)
def approve_suite(
    suite_id: str,
    payload: SuiteApproveRequest | None = None,
    settings: Settings = Depends(get_settings),
) -> TestSuiteDetail:
    note = payload.reviewer_note if payload else None
    return approve_test_suite(
        settings.resolved_database_path, suite_id, reviewer_note=note
    )
