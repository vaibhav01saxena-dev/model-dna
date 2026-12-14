"""Extensible generator protocol and registry for baseline test generation."""

from dataclasses import dataclass
from random import Random
from typing import Any, Protocol

from app.schemas.compiler import CompiledSpecification
from app.schemas.test_generation import (
    CaseReviewStatus,
    ExpectedOutcome,
    GroundTruthProvenance,
)


@dataclass
class GeneratedCaseCandidate:
    """In-memory candidate produced by a category generator before hashing/validation."""

    specification_ids: list[str]
    category: str
    title: str
    description: str
    input_prompt: str
    system_instructions: str | None
    reference_context: str | None
    expected_outcome: ExpectedOutcome
    evaluation_method: str
    evaluation_parameters: dict[str, Any]
    comparison_rules: dict[str, Any]
    required_supporting_data: list[str]
    difficulty: str
    ground_truth_provenance: GroundTruthProvenance
    dataset_provenance: str
    dataset_id: str | None
    generation_method: str
    review_status: CaseReviewStatus = "generated"


@dataclass
class GenerationContext:
    """Deterministic inputs passed to category generators."""

    experiment_id: str
    suite_id: str
    max_cases_per_spec: int
    rng: Random
    datasets_by_id: dict[str, dict[str, Any]]
    selected_dataset_ids: list[str]


class CategoryGenerator(Protocol):
    """Interface allowing new baseline test category generators to plug in cleanly."""

    def generate(
        self, spec: CompiledSpecification, ctx: GenerationContext
    ) -> tuple[list[GeneratedCaseCandidate], list[str]]:
        """Return (generated_candidates, missing_data_reasons)."""
        ...
