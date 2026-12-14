"""Deterministic experiment execution planning and immutable snapshot construction."""

from dataclasses import dataclass

from app.execution.cache import compute_execution_cache_key
from app.providers import ADAPTERS
from app.schemas.execution import ExecutionModelSelection, GenerationParams
from app.schemas.mutations import MutatedTestCaseSchema
from app.schemas.test_generation import TestCaseSchema, TestSuiteDetail


@dataclass(frozen=True)
class PlannedItem:
    sequence_index: int
    item_kind: str
    source_case_id: str
    mutation_id: str | None
    provider: str
    model_id: str
    repetition_index: int
    bypass_cache: bool
    cache_key: str
    prompt: str
    system_instructions: str | None
    reference_context: str | None


@dataclass(frozen=True)
class BuiltExecutionPlan:
    items: list[PlannedItem]
    planned_baseline_calls: int
    planned_mutation_calls: int
    planned_repetition_calls: int
    planned_cache_hits: int
    planned_max_external_requests: int
    immutable_snapshot: dict


def build_execution_plan(
    *,
    suite: TestSuiteDetail,
    selected_baseline_cases: list[TestCaseSchema],
    selected_mutations: list[MutatedTestCaseSchema],
    models: list[ExecutionModelSelection],
    repetitions: int,
    generation_params: GenerationParams,
    use_cache: bool,
    existing_cache_keys: set[str],
) -> BuiltExecutionPlan:
    """Expand approved test inputs × models × repetitions and freeze snapshot metadata."""
    items: list[PlannedItem] = []
    seen_new_cache_keys: set[str] = set()
    planned_baseline_calls = 0
    planned_mutation_calls = 0
    planned_repetition_calls = 0
    planned_cache_hits = 0
    seq = 0

    for model_sel in models:
        endpoint = ADAPTERS[model_sel.provider].api_endpoint

        for case in selected_baseline_cases:
            for rep in range(1, repetitions + 1):
                item_kind = "baseline" if rep == 1 else "repetition"
                # Independent repetitions >= 2 MUST bypass cache to remain valid consistency trials.
                bypass_cache = rep > 1
                cache_key = compute_execution_cache_key(
                    provider=model_sel.provider,
                    model_id=model_sel.model_id,
                    prompt=case.input_prompt,
                    system_instructions=case.system_instructions,
                    reference_context=case.reference_context,
                    generation_params=generation_params,
                    api_endpoint=endpoint,
                )
                if rep == 1:
                    planned_baseline_calls += 1
                else:
                    planned_repetition_calls += 1

                if use_cache and not bypass_cache and (
                    cache_key in existing_cache_keys or cache_key in seen_new_cache_keys
                ):
                    planned_cache_hits += 1
                elif use_cache and not bypass_cache:
                    seen_new_cache_keys.add(cache_key)

                items.append(
                    PlannedItem(
                        sequence_index=seq,
                        item_kind=item_kind,
                        source_case_id=case.id,
                        mutation_id=None,
                        provider=model_sel.provider,
                        model_id=model_sel.model_id,
                        repetition_index=rep,
                        bypass_cache=bypass_cache,
                        cache_key=cache_key,
                        prompt=case.input_prompt,
                        system_instructions=case.system_instructions,
                        reference_context=case.reference_context,
                    )
                )
                seq += 1

        for mut in selected_mutations:
            for rep in range(1, repetitions + 1):
                item_kind = "mutation" if rep == 1 else "repetition"
                bypass_cache = rep > 1
                cache_key = compute_execution_cache_key(
                    provider=model_sel.provider,
                    model_id=model_sel.model_id,
                    prompt=mut.mutated_prompt,
                    system_instructions=mut.system_instructions,
                    reference_context=mut.reference_context,
                    generation_params=generation_params,
                    api_endpoint=endpoint,
                )
                if rep == 1:
                    planned_mutation_calls += 1
                else:
                    planned_repetition_calls += 1

                if use_cache and not bypass_cache and (
                    cache_key in existing_cache_keys or cache_key in seen_new_cache_keys
                ):
                    planned_cache_hits += 1
                elif use_cache and not bypass_cache:
                    seen_new_cache_keys.add(cache_key)

                items.append(
                    PlannedItem(
                        sequence_index=seq,
                        item_kind=item_kind,
                        source_case_id=mut.parent_case_id,
                        mutation_id=mut.id,
                        provider=model_sel.provider,
                        model_id=model_sel.model_id,
                        repetition_index=rep,
                        bypass_cache=bypass_cache,
                        cache_key=cache_key,
                        prompt=mut.mutated_prompt,
                        system_instructions=mut.system_instructions,
                        reference_context=mut.reference_context,
                    )
                )
                seq += 1

    total_items = len(items)
    planned_max_external_requests = total_items - planned_cache_hits
    baseline_by_id = {c.id: c for c in suite.test_cases}

    snapshot = {
        "suite_id": suite.id,
        "suite_version": suite.suite_version,
        "compilation_id": suite.compilation_id,
        "specification_revision": suite.specification_revision,
        "models": [m.model_dump() for m in models],
        "repetitions": repetitions,
        "use_cache": use_cache,
        "generation_params": generation_params.model_dump(),
        "baseline_cases": [
            {
                "id": c.id,
                "title": c.title,
                "category": c.category,
                "specification_ids": c.specification_ids,
                "input_prompt": c.input_prompt,
                "system_instructions": c.system_instructions,
                "reference_context": c.reference_context,
                "evaluation_method": c.evaluation_method,
                "evaluation_parameters": c.evaluation_parameters,
                "comparison_rules": c.comparison_rules,
                "ground_truth_provenance": c.ground_truth_provenance,
                "expected_outcome": c.expected_outcome.model_dump(),
                "content_hash": c.content_hash,
            }
            for c in selected_baseline_cases
        ],
        "mutations": [
            {
                "id": m.id,
                "parent_case_id": m.parent_case_id,
                "category": baseline_by_id[m.parent_case_id].category
                if m.parent_case_id in baseline_by_id
                else "custom_unsupported",
                "mutation_family": m.mutation_family,
                "severity": m.severity,
                "original_prompt": m.original_prompt,
                "mutated_prompt": m.mutated_prompt,
                "system_instructions": m.system_instructions,
                "reference_context": m.reference_context,
                "evaluation_method": m.evaluation_method,
                "transformation_details": m.transformation_details,
                "evaluation_parameters": baseline_by_id[m.parent_case_id].evaluation_parameters
                if m.parent_case_id in baseline_by_id
                else {},
                "comparison_rules": baseline_by_id[m.parent_case_id].comparison_rules
                if m.parent_case_id in baseline_by_id
                else {},
                "ground_truth_provenance": baseline_by_id[
                    m.parent_case_id
                ].ground_truth_provenance
                if m.parent_case_id in baseline_by_id
                else "curated_manually_authored",
                "expected_outcome": m.expected_outcome.model_dump(),
                "content_hash": m.content_hash,
            }
            for m in selected_mutations
        ],
    }

    return BuiltExecutionPlan(
        items=items,
        planned_baseline_calls=planned_baseline_calls,
        planned_mutation_calls=planned_mutation_calls,
        planned_repetition_calls=planned_repetition_calls,
        planned_cache_hits=planned_cache_hits,
        planned_max_external_requests=planned_max_external_requests,
        immutable_snapshot=snapshot,
    )
