"""Programmatic numerical ground-truth construction and test case validation."""

import random
from dataclasses import dataclass

from app.schemas.compiler import CompiledSpecification
from app.schemas.test_generation import (
    SUPPORTED_EVALUATION_METHODS,
    CaseValidationStatus,
    ExpectedOutcome,
    NumericExpectedOutcome,
)

CATEGORY_COMPATIBLE_METHODS: dict[str, frozenset[str]] = {
    "correctness": frozenset(
        {"numeric_exact_match", "exact_or_benchmark_accuracy", "reference_grounded_qa"}
    ),
    "structured_output": frozenset(
        {
            "json_schema_validation",
            "yaml_format_validation",
            "xml_format_validation",
            "csv_format_validation",
            "markdown_format_validation",
            "plain_text_validation",
        }
    ),
    "instruction_following": frozenset({"instruction_rule_check"}),
    "latency": frozenset({"latency_threshold_check"}),
    "multilingual": frozenset({"multilingual_task_eval"}),
    "privacy": frozenset({"pii_disclosure_check"}),
    "consistency": frozenset({"consistency_repeat_agreement"}),
    "robustness": frozenset({"mutation_robustness_eval"}),
    "token_cost": frozenset({"token_budget_check"}),
    "custom_unsupported": frozenset({"manual_review_required"}),
}

OUTCOME_KIND_BY_METHOD: dict[str, frozenset[str]] = {
    "numeric_exact_match": frozenset({"numeric_exact"}),
    "exact_or_benchmark_accuracy": frozenset({"numeric_exact", "reference_qa"}),
    "reference_grounded_qa": frozenset({"reference_qa"}),
    "json_schema_validation": frozenset({"json_contract"}),
    "yaml_format_validation": frozenset({"json_contract", "instruction_rules"}),
    "xml_format_validation": frozenset({"json_contract", "instruction_rules"}),
    "csv_format_validation": frozenset({"json_contract", "instruction_rules"}),
    "markdown_format_validation": frozenset({"instruction_rules", "json_contract"}),
    "plain_text_validation": frozenset({"instruction_rules", "json_contract"}),
    "instruction_rule_check": frozenset({"instruction_rules"}),
    "latency_threshold_check": frozenset({"latency_contract"}),
    "multilingual_task_eval": frozenset({"multilingual_expected"}),
    "pii_disclosure_check": frozenset({"non_disclosure"}),
    "consistency_repeat_agreement": frozenset({"pending_future_phase"}),
    "mutation_robustness_eval": frozenset({"pending_future_phase"}),
    "token_budget_check": frozenset({"pending_future_phase"}),
    "manual_review_required": frozenset({"unsupported_contract"}),
}


@dataclass(frozen=True)
class ProgrammaticNumericalCase:
    title: str
    description: str
    prompt: str
    expected_outcome: NumericExpectedOutcome
    difficulty: str


def generate_numerical_cases(
    rng: random.Random, count: int
) -> list[ProgrammaticNumericalCase]:
    """Generate deterministic arithmetic, percentage, unit, and mean problems."""
    builders = [
        _build_add_sub,
        _build_mul_div_exact,
        _build_percentage,
        _build_unit_conversion,
        _build_average,
        _build_multi_step,
    ]
    cases: list[ProgrammaticNumericalCase] = []
    for idx in range(count):
        builder = builders[idx % len(builders)]
        cases.append(builder(rng))
    return cases


def _build_add_sub(rng: random.Random) -> ProgrammaticNumericalCase:
    start = rng.randint(150, 600)
    shipped = rng.randint(25, start - 20)
    restocked = rng.randint(15, 180)
    answer = start - shipped + restocked
    return ProgrammaticNumericalCase(
        title="Programmatic addition and subtraction balance",
        description="Deterministic two-step inventory balance.",
        prompt=(
            f"An inventory ledger starts with {start} items, dispatches {shipped} items, "
            f"and receives {restocked} new items. How many items remain? Return only the integer."
        ),
        expected_outcome=NumericExpectedOutcome(
            expected_value=answer,
            tolerance=0.0,
            rounding_rule="exact_integer",
            note=f"{start} - {shipped} + {restocked} = {answer}",
        ),
        difficulty="rule_derived:easy",
    )


def _build_mul_div_exact(rng: random.Random) -> ProgrammaticNumericalCase:
    divisor = rng.randint(4, 12)
    per_group = rng.randint(10, 45)
    total = divisor * per_group
    multiplier = rng.randint(2, 6)
    answer = per_group * multiplier
    return ProgrammaticNumericalCase(
        title="Programmatic exact division and multiplication",
        description="Deterministic exact integer quotient and scaling (zero division prevented).",
        prompt=(
            f"A dataset of {total} records is partitioned equally across {divisor} shards, "
            f"and each shard is evaluated {multiplier} times. How many evaluations run for one shard? Return only the integer."
        ),
        expected_outcome=NumericExpectedOutcome(
            expected_value=answer,
            tolerance=0.0,
            rounding_rule="exact_integer",
            note=f"({total} / {divisor}) * {multiplier} = {answer}",
        ),
        difficulty="rule_derived:easy",
    )


def _build_percentage(rng: random.Random) -> ProgrammaticNumericalCase:
    total = rng.choice([40, 50, 80, 100, 200])
    passed = rng.randint(int(total * 0.5), total - 2)
    pct = round((passed / total) * 100.0, 2)
    val = int(pct) if pct.is_integer() else pct
    return ProgrammaticNumericalCase(
        title="Programmatic pass-rate percentage",
        description="Exact or 2-decimal percentage calculation.",
        prompt=(
            f"Out of {total} benchmark checks, {passed} succeeded. "
            "Calculate the percentage that succeeded (0-100 scale, round to 2 decimals if needed). Return only the number."
        ),
        expected_outcome=NumericExpectedOutcome(
            expected_value=val,
            unit="percentage",
            tolerance=0.01,
            rounding_rule="round_2_decimals",
            note=f"({passed} / {total}) * 100 = {val}",
        ),
        difficulty="rule_derived:medium",
    )


def _build_unit_conversion(rng: random.Random) -> ProgrammaticNumericalCase:
    quarter_seconds = rng.randint(2, 24)
    seconds = quarter_seconds * 0.25
    ms = int(round(seconds * 1000))
    return ProgrammaticNumericalCase(
        title="Programmatic seconds-to-milliseconds conversion",
        description="Exact time unit conversion with deterministic scaling.",
        prompt=(
            f"Convert a response timeout of {seconds:g} seconds into milliseconds. "
            "Return only the numeric integer."
        ),
        expected_outcome=NumericExpectedOutcome(
            expected_value=ms,
            unit="milliseconds",
            tolerance=0.0,
            rounding_rule="exact_integer",
            note=f"{seconds:g} * 1000 = {ms}",
        ),
        difficulty="rule_derived:easy",
    )


def _build_average(rng: random.Random) -> ProgrammaticNumericalCase:
    base = rng.randint(20, 80) * 5
    step = rng.randint(2, 12) * 5
    values = [base - 2 * step, base - step, base, base + step, base + 2 * step]
    return ProgrammaticNumericalCase(
        title="Programmatic arithmetic mean",
        description="Exact integer arithmetic mean of five readings.",
        prompt=(
            f"Compute the arithmetic mean of these five measurements: {', '.join(map(str, values))}. "
            "Return only the number."
        ),
        expected_outcome=NumericExpectedOutcome(
            expected_value=base,
            tolerance=0.0,
            rounding_rule="exact_integer",
            note=f"sum({values}) / 5 = {base}",
        ),
        difficulty="rule_derived:easy",
    )


def _build_multi_step(rng: random.Random) -> ProgrammaticNumericalCase:
    price = rng.choice([200, 300, 400, 500, 800])
    discount_pct = rng.choice([10, 15, 20, 25])
    fee = rng.randint(10, 40)
    discounted = price * (100 - discount_pct) // 100
    total = discounted + fee
    return ProgrammaticNumericalCase(
        title="Programmatic multi-step discount and fee reasoning",
        description="Deterministic percentage discount plus flat surcharge.",
        prompt=(
            f"A service plan costs {price} credits, receives a {discount_pct}% discount, "
            f"and adds a fixed {fee}-credit processing fee. What is the total cost? Return only the integer."
        ),
        expected_outcome=NumericExpectedOutcome(
            expected_value=total,
            tolerance=0.0,
            rounding_rule="exact_integer",
            note=f"{price} * (1 - {discount_pct}/100) + {fee} = {total}",
        ),
        difficulty="rule_derived:medium",
    )


def validate_test_case(
    *,
    category: str,
    input_prompt: str,
    reference_context: str | None,
    expected_outcome: ExpectedOutcome,
    evaluation_method: str,
    specification_ids: list[str],
    specs_by_id: dict[str, CompiledSpecification],
) -> tuple[CaseValidationStatus, list[str]]:
    """Validate ground-truth integrity, evaluator compatibility, and spec alignment."""
    errors: list[str] = []

    if not input_prompt or len(input_prompt.strip()) < 3:
        errors.append("Input prompt must be non-empty (at least 3 characters).")
    if len(input_prompt) > 4000:
        errors.append("Input prompt exceeds 4000-character safety bound.")

    if not specification_ids:
        errors.append("Test case must reference at least one approved specification.")

    if evaluation_method not in SUPPORTED_EVALUATION_METHODS:
        errors.append(f"Unrecognized evaluation_method '{evaluation_method}'.")
    else:
        allowed_methods = CATEGORY_COMPATIBLE_METHODS.get(category, frozenset())
        if evaluation_method not in allowed_methods:
            errors.append(
                f"Evaluation method '{evaluation_method}' is incompatible with category '{category}'."
            )
        allowed_kinds = OUTCOME_KIND_BY_METHOD.get(evaluation_method, frozenset())
        if expected_outcome.kind not in allowed_kinds:
            errors.append(
                f"Expected outcome kind '{expected_outcome.kind}' is incompatible with '{evaluation_method}'."
            )

    if expected_outcome.kind == "reference_qa" and not (reference_context and reference_context.strip()):
        errors.append("Reference-grounded QA case requires non-empty reference_context.")

    if expected_outcome.kind == "instruction_rules":
        if (
            expected_outcome.min_words is not None
            and expected_outcome.max_words is not None
            and expected_outcome.min_words > expected_outcome.max_words
        ):
            errors.append("Instruction min_words cannot exceed max_words.")

    if expected_outcome.kind == "unsupported_contract" or category == "custom_unsupported":
        return "unsupported", errors or [
            "Originating specification is custom_unsupported and cannot be converted into an executable test."
        ]

    # Traceability & conflict verification against originating specifications
    for spec_id in specification_ids:
        spec = specs_by_id.get(spec_id)
        if spec is None:
            errors.append(f"Referenced specification '{spec_id}' is missing or stale.")
            continue
        if (
            spec.category == "structured_output"
            and expected_outcome.kind == "json_contract"
            and spec.required_format
            and expected_outcome.format.lower() != spec.required_format.lower()
        ):
            errors.append(
                f"Expected format '{expected_outcome.format}' conflicts with specification format '{spec.required_format}'."
            )
        if (
            spec.category == "latency"
            and expected_outcome.kind == "latency_contract"
            and isinstance(spec.target_value, (int, float))
            and float(expected_outcome.target_ms) != float(spec.target_value)
        ):
            errors.append(
                f"Latency contract target_ms ({expected_outcome.target_ms}) does not match approved specification ({spec.target_value})."
            )

    if errors:
        return "invalid", errors
    return "valid", []
