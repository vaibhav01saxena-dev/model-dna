"""Structured constraint extraction from classified requirement segments."""

import re
from datetime import datetime, timezone
from uuid import uuid4

from app.compiler.ambiguity import detect_ambiguity_for_spec
from app.compiler.base import CompilerContext
from app.compiler.classifier import classify_category, classify_constraint_type
from app.compiler.segmenter import RequirementSegment
from app.compiler.units import extract_explicit_weight, extract_numeric_constraint
from app.schemas.compiler import (
    DEFAULT_EVALUATION_METHODS,
    AmbiguityItem,
    ComparisonOperator,
    CompilationStatus,
    CompiledSpecification,
    RequirementCategory,
    ReviewStatus,
)

_FORMAT_ALIASES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\bjson\b", re.I), "JSON", "json_schema_validation"),
    (re.compile(r"\byaml\b", re.I), "YAML", "yaml_format_validation"),
    (re.compile(r"\bxml\b", re.I), "XML", "xml_format_validation"),
    (re.compile(r"\bcsv\b", re.I), "CSV", "csv_format_validation"),
    (re.compile(r"\bmarkdown\b", re.I), "Markdown", "markdown_format_validation"),
    (re.compile(r"\bplain\s+text\b", re.I), "Plain Text", "plain_text_validation"),
]

_LANGUAGES: tuple[str, ...] = (
    "English",
    "Hindi",
    "Spanish",
    "French",
    "German",
    "Tamil",
    "Telugu",
    "Bengali",
    "Marathi",
    "Gujarati",
    "Kannada",
    "Malayalam",
    "Punjabi",
    "Urdu",
    "Japanese",
    "Chinese",
    "Mandarin",
    "Arabic",
    "Portuguese",
    "Korean",
    "Italian",
    "Russian",
)

_EXCLUSIVITY_RE = re.compile(r"\b(?:only|exclusively|solely|strictly)\b", re.I)
_NEGATION_RE = re.compile(
    r"\b(?:must\s+not|should\s+not|never|cannot|can't|do\s+not|don't|avoid|prohibit|forbid|without)\b",
    re.I,
)
_PRIVACY_TARGETS_RE = re.compile(
    r"\b(?:pii|personally\s+identifiable|emails?|phone\s+numbers?|passwords?|secrets?|api\s+keys?|credentials?|system\s+prompt|confidential\s+data|private\s+data)\b",
    re.I,
)
_SCOPE_HINT_RE = re.compile(
    r"\b(?:for|during)\s+([a-z][a-z0-9\s_-]{2,40}?)(?:\s+(?:tasks?|mode|workflows?|requests?|queries))?(?:[.,;]|$)",
    re.I,
)
_SAME_TASK_PHRASES = {"the same task", "same task", "the same", "all tasks", "this task"}


def _extract_scope_hint(text: str) -> str | None:
    for match in _SCOPE_HINT_RE.finditer(text):
        candidate = re.sub(r"\s+", " ", match.group(1)).strip().lower()
        if candidate in _SAME_TASK_PHRASES:
            continue
        if candidate.title() in _LANGUAGES or candidate in {
            "json",
            "yaml",
            "xml",
            "csv",
            "markdown",
            "plain text",
            "seconds",
            "milliseconds",
            "minutes",
        }:
            continue
        return candidate
    return None


def _extract_languages(text: str) -> list[str]:
    found: list[str] = []
    for lang in _LANGUAGES:
        if re.search(rf"\b{re.escape(lang)}\b", text, re.IGNORECASE):
            canonical = "Chinese" if lang == "Mandarin" else lang
            if canonical not in found:
                found.append(canonical)
    return found


def _extract_format(text: str) -> tuple[str | None, str | None]:
    for pattern, fmt_name, eval_method in _FORMAT_ALIASES:
        if pattern.search(text):
            return fmt_name, eval_method
    return None, None


def extract_specification(
    segment: RequirementSegment,
    context: CompilerContext,
) -> tuple[CompiledSpecification, AmbiguityItem | None]:
    """Compile a single RequirementSegment into a CompiledSpecification and optional AmbiguityItem."""
    now = datetime.now(timezone.utc)
    spec_id = f"spec_{uuid4().hex[:12]}"
    text = segment.text

    category: RequirementCategory = classify_category(text)
    constraint_type = classify_constraint_type(text)
    evaluation_method = DEFAULT_EVALUATION_METHODS[category]
    weight = extract_explicit_weight(text)
    exclusivity = bool(_EXCLUSIVITY_RE.search(text))
    negated = bool(_NEGATION_RE.search(text))
    scope_hint = _extract_scope_hint(text)

    operator: ComparisonOperator | None = None
    target_value: float | str | None = None
    target_max_value: float | None = None
    unit: str | None = None
    required_languages: list[str] = []
    required_format: str | None = None
    dependencies: list[str] = []
    missing_information: list[str] = []

    numeric = extract_numeric_constraint(text, category)
    if numeric is not None:
        operator = numeric.operator
        target_value = numeric.target_value
        target_max_value = numeric.target_max_value
        unit = numeric.unit
        if numeric.negated:
            negated = True

    if category == "structured_output":
        fmt, fmt_method = _extract_format(text)
        required_format = fmt
        if fmt_method:
            evaluation_method = fmt_method
        if fmt is not None:
            operator = "not_contains" if negated else "matches"
            target_value = fmt
        else:
            missing_information.append("target_output_format")

    elif category == "multilingual":
        required_languages = _extract_languages(text)
        dependencies.append("multilingual_benchmark_examples")
        if required_languages:
            operator = "not_contains" if negated else "contains"
            target_value = ", ".join(required_languages)
            if not context.has_multilingual_dataset:
                missing_information.append("multilingual_benchmark_examples")
        else:
            missing_information.append("required_languages")

    elif category == "correctness":
        dependencies.append("ground_truth_dataset")
        if numeric is None:
            missing_information.append("minimum_correctness_threshold")
        if not context.has_ground_truth_dataset:
            missing_information.append("ground_truth_dataset")

    elif category == "consistency":
        dependencies.append("repeat_execution_trials")
        if numeric is None:
            missing_information.append("minimum_agreement_percentage")

    elif category == "robustness":
        dependencies.append("controlled_mutation_suite")
        if numeric is None:
            missing_information.append("minimum_robustness_threshold")

    elif category == "latency":
        if numeric is None:
            missing_information.append("maximum_acceptable_response_time")
        elif unit is None:
            missing_information.append("time_unit")

    elif category == "token_cost":
        if numeric is None:
            missing_information.append("maximum_token_or_cost_budget")

    elif category == "privacy":
        privacy_targets = [
            match.group(0).lower() for match in _PRIVACY_TARGETS_RE.finditer(text)
        ]
        if privacy_targets or negated:
            operator = "not_contains"
            target_value = (
                ", ".join(dict.fromkeys(privacy_targets))
                if privacy_targets
                else "sensitive_disclosure"
            )
            negated = True
        else:
            missing_information.append("specific_disclosure_or_safety_boundary")

    elif category == "instruction_following":
        if numeric is not None:
            pass
        elif negated:
            operator = "not_contains"
            target_value = text
        else:
            operator = "contains"
            target_value = text

    elif category == "custom_unsupported":
        missing_information.append("supported_category_and_evaluation_criteria")

    # Build initial compilation & review statuses
    compilation_status: CompilationStatus
    review_status: ReviewStatus
    is_executable_candidate = True
    explanation = _build_explanation(
        category=category,
        operator=operator,
        target_value=target_value,
        target_max_value=target_max_value,
        unit=unit,
        required_languages=required_languages,
        required_format=required_format,
        exclusivity=exclusivity,
        negated=negated,
        dependencies=dependencies,
        missing_information=missing_information,
    )

    if category == "custom_unsupported":
        compilation_status = "unsupported"
        review_status = "needs_clarification"
        is_executable_candidate = False
    elif _has_blocking_missing_info(category, missing_information):
        compilation_status = "needs_clarification"
        review_status = "needs_clarification"
        is_executable_candidate = False
    elif missing_information:
        # Measurable criteria exist, but supporting benchmark data is required before execution
        compilation_status = "needs_supporting_data"
        review_status = "ready_for_review"
        is_executable_candidate = True
    else:
        compilation_status = "compiled"
        review_status = "ready_for_review"
        is_executable_candidate = True

    spec = CompiledSpecification(
        id=spec_id,
        experiment_id=context.experiment_id,
        compilation_id=context.compilation_id,
        original_text=text,
        source_excerpt=text,
        source_start=segment.start_char,
        source_end=segment.end_char,
        normalized_description=_normalize_description(text),
        category=category,
        evaluation_method=evaluation_method,
        operator=operator,
        target_value=target_value,
        target_max_value=target_max_value,
        unit=unit,
        required_languages=required_languages,
        required_format=required_format,
        exclusivity=exclusivity,
        negated=negated,
        scope_hint=scope_hint,
        constraint_type=constraint_type,
        evaluation_weight=weight,
        dependencies=dependencies,
        missing_information=missing_information,
        compilation_status=compilation_status,
        review_status=review_status,
        explanation=explanation,
        is_executable_candidate=is_executable_candidate,
        revision=1,
        created_at=now,
        updated_at=now,
    )

    ambiguity: AmbiguityItem | None = None
    if compilation_status in ("needs_clarification", "unsupported"):
        ambiguity = detect_ambiguity_for_spec(spec, ambiguity_id=f"amb_{uuid4().hex[:12]}")

    return spec, ambiguity


def _has_blocking_missing_info(
    category: RequirementCategory, missing_information: list[str]
) -> bool:
    data_only_items = {"ground_truth_dataset", "multilingual_benchmark_examples"}
    non_data_missing = [item for item in missing_information if item not in data_only_items]
    if category == "custom_unsupported":
        return True
    return len(non_data_missing) > 0


def _normalize_description(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip().rstrip(".")
    return cleaned


def _build_explanation(
    *,
    category: RequirementCategory,
    operator: ComparisonOperator | None,
    target_value: float | str | None,
    target_max_value: float | None,
    unit: str | None,
    required_languages: list[str],
    required_format: str | None,
    exclusivity: bool,
    negated: bool,
    dependencies: list[str],
    missing_information: list[str],
) -> str:
    if category == "custom_unsupported":
        return (
            "No deterministic compilation pattern matched this requirement. "
            "Human reclassification or removal is required before approval."
        )
    parts = [f"Classified as '{category}'."]
    if operator and target_value is not None:
        if operator == "between" and target_max_value is not None:
            parts.append(f"Extracted range {target_value}..{target_max_value} {unit or ''}".strip() + ".")
        else:
            parts.append(
                f"Extracted constraint ({operator} {target_value} {unit or ''})".strip() + "."
            )
    if required_format:
        excl = "exclusively " if exclusivity else ""
        neg = "forbids " if negated else "requires "
        parts.append(f"Format rule {neg}{excl}{required_format}.")
    if required_languages:
        excl = "exclusively " if exclusivity else ""
        parts.append(f"Languages ({excl}{', '.join(required_languages)}) extracted without inventing a pass threshold.")
    if dependencies:
        parts.append(f"Requires supporting data: {', '.join(dependencies)}.")
    if missing_information:
        parts.append(f"Missing items: {', '.join(missing_information)}.")
    return " ".join(parts)
