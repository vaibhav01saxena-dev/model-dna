"""Deterministic Baseline Test Generation Engine for Model DNA (Prompt 03)."""

from app.test_generation.datasets import (
    load_curated_dataset_files,
    parse_and_validate_custom_dataset,
)
from app.test_generation.ground_truth import validate_test_case
from app.test_generation.hashing import compute_case_content_hash
from app.test_generation.orchestrator import GENERATOR_VERSION, build_baseline_suite
from app.test_generation.readiness import compute_suite_readiness

__all__ = [
    "GENERATOR_VERSION",
    "build_baseline_suite",
    "compute_case_content_hash",
    "compute_suite_readiness",
    "load_curated_dataset_files",
    "parse_and_validate_custom_dataset",
    "validate_test_case",
]
