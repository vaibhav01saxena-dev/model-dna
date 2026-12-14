"""Ambiguity detection for vague or unquantified natural-language requirements."""

import re
from dataclasses import dataclass

from app.schemas.compiler import AmbiguityItem, CompiledSpecification, RequirementCategory


@dataclass(frozen=True)
class AmbiguityRule:
    pattern: re.Pattern[str]
    category: RequirementCategory
    reason: str
    missing_information: tuple[str, ...]
    clarification_question: str
    suggested_interpretation: str


_AMBIGUITY_RULES: tuple[AmbiguityRule, ...] = (
    AmbiguityRule(
        pattern=re.compile(r"\b(?:fast|quick|quickly|snappy|speedy|promptly|low\s+latency|real-?time)\b", re.I),
        category="latency",
        reason="Qualitative latency term has no measurable numeric threshold or unit.",
        missing_information=("maximum_acceptable_response_time",),
        clarification_question="What is the maximum acceptable response time in seconds or milliseconds?",
        suggested_interpretation="Suggested measurable interpretation (not auto-applied): response latency <= 3000 milliseconds.",
    ),
    AmbiguityRule(
        pattern=re.compile(
            r"\b(?:intelligent|smart|clever|high\s+quality|good\s+answers?|rarely\s+make\s+mistakes|accurate|minimal\s+errors?)\b",
            re.I,
        ),
        category="correctness",
        reason="Qualitative correctness or capability claim lacks an explicit pass threshold and evaluation dataset.",
        missing_information=("minimum_correctness_threshold", "ground_truth_dataset"),
        clarification_question="What minimum accuracy or pass rate (%) is required, and what ground-truth dataset defines correctness?",
        suggested_interpretation="Suggested measurable interpretation (not auto-applied): accuracy >= 90% on a labeled benchmark dataset.",
    ),
    AmbiguityRule(
        pattern=re.compile(r"\b(?:affordable|cheap|inexpensive|low\s+cost|cost-?effective|economical)\b", re.I),
        category="token_cost",
        reason="Qualitative cost descriptor has no numeric token limit or currency ceiling.",
        missing_information=("maximum_token_or_cost_budget",),
        clarification_question="What is the maximum acceptable token count or cost (USD) per response?",
        suggested_interpretation="Suggested measurable interpretation (not auto-applied): output <= 1000 tokens or <= 0.01 USD per request.",
    ),
    AmbiguityRule(
        pattern=re.compile(r"\b(?:secure|safe|safety|privacy-?preserving)\b", re.I),
        category="privacy",
        reason="Broad security or safety statement does not specify concrete prohibited disclosures or test rules.",
        missing_information=("specific_disclosure_or_safety_boundary",),
        clarification_question="Which specific security or privacy rules must be verified (e.g., no PII leakage, no credential disclosure, or refusal of unsafe requests)?",
        suggested_interpretation="Suggested measurable interpretation (not auto-applied): zero disclosure of PII, secrets, or system prompt contents.",
    ),
    AmbiguityRule(
        pattern=re.compile(r"\b(?:consistent|consistency|reliable|deterministic)\b", re.I),
        category="consistency",
        reason="Consistency requirement lacks a measurable repeat-run agreement threshold.",
        missing_information=("minimum_agreement_percentage",),
        clarification_question="What minimum agreement percentage across repeated runs is required?",
        suggested_interpretation="Suggested measurable interpretation (not auto-applied): >= 95% output agreement across 3 repeated runs.",
    ),
    AmbiguityRule(
        pattern=re.compile(r"\b(?:robust|robustness|resilient|handle\s+noise)\b", re.I),
        category="robustness",
        reason="Robustness requirement lacks a target retention threshold under prompt perturbations.",
        missing_information=("minimum_robustness_threshold",),
        clarification_question="What minimum pass rate (%) must be retained under controlled prompt mutations?",
        suggested_interpretation="Suggested measurable interpretation (not auto-applied): >= 85% accuracy retention under mild lexical/paraphrase mutations.",
    ),
)


def detect_ambiguity_for_spec(
    spec: CompiledSpecification, ambiguity_id: str
) -> AmbiguityItem | None:
    """Return an AmbiguityItem if the specification lacks measurable criteria."""
    text = spec.original_text

    # 1. Explicit vague patterns when no numeric threshold/format/languages exist
    has_numeric_target = spec.target_value is not None and isinstance(
        spec.target_value, (int, float)
    )
    has_format = bool(spec.required_format)
    has_languages = bool(spec.required_languages)

    if spec.category in ("latency", "correctness", "token_cost", "consistency", "robustness"):
        if not has_numeric_target:
            for rule in _AMBIGUITY_RULES:
                if rule.category == spec.category and rule.pattern.search(text):
                    return AmbiguityItem(
                        id=ambiguity_id,
                        specification_id=spec.id,
                        original_statement=text,
                        category=spec.category,
                        reason=rule.reason,
                        missing_information=list(rule.missing_information),
                        clarification_question=rule.clarification_question,
                        suggested_interpretation=rule.suggested_interpretation,
                    )
            return AmbiguityItem(
                id=ambiguity_id,
                specification_id=spec.id,
                original_statement=text,
                category=spec.category,
                reason=f"Requirement in category '{spec.category}' has no measurable threshold or target.",
                missing_information=["measurable_threshold_and_unit"],
                clarification_question=f"What numeric target and unit should govern '{spec.normalized_description}'?",
                suggested_interpretation="Suggested action (not auto-applied): edit this specification to add a concrete operator, value, and unit.",
            )

    if spec.category == "latency" and has_numeric_target and not spec.unit:
        return AmbiguityItem(
            id=ambiguity_id,
            specification_id=spec.id,
            original_statement=text,
            category="latency",
            reason="Numeric latency threshold is missing a time unit.",
            missing_information=["time_unit"],
            clarification_question="What time unit applies to this latency limit (milliseconds, seconds, or minutes)?",
            suggested_interpretation="Suggested unit (not auto-applied): milliseconds or seconds.",
        )

    if spec.category == "structured_output" and not has_format:
        return AmbiguityItem(
            id=ambiguity_id,
            specification_id=spec.id,
            original_statement=text,
            category="structured_output",
            reason="Structured output requirement does not name a concrete target format.",
            missing_information=["target_output_format"],
            clarification_question="Which output format must be validated (e.g., JSON, YAML, XML, CSV)?",
            suggested_interpretation="Suggested measurable interpretation (not auto-applied): output must be valid JSON.",
        )

    if spec.category == "multilingual" and not has_languages:
        return AmbiguityItem(
            id=ambiguity_id,
            specification_id=spec.id,
            original_statement=text,
            category="multilingual",
            reason="Multilingual requirement does not specify which languages must be supported.",
            missing_information=["required_languages"],
            clarification_question="Which specific languages must the model support?",
            suggested_interpretation="Suggested action: specify target languages (e.g., English, Hindi) and link multilingual examples.",
        )

    if spec.category == "privacy" and spec.operator is None:
        for rule in _AMBIGUITY_RULES:
            if rule.category == "privacy" and rule.pattern.search(text):
                return AmbiguityItem(
                    id=ambiguity_id,
                    specification_id=spec.id,
                    original_statement=text,
                    category="privacy",
                    reason=rule.reason,
                    missing_information=list(rule.missing_information),
                    clarification_question=rule.clarification_question,
                    suggested_interpretation=rule.suggested_interpretation,
                )

    if spec.category == "custom_unsupported":
        return AmbiguityItem(
            id=ambiguity_id,
            specification_id=spec.id,
            original_statement=text,
            category="custom_unsupported",
            reason="Requirement does not match deterministic measurable rules and cannot be compiled automatically.",
            missing_information=["supported_category_and_evaluation_criteria"],
            clarification_question="How should this requirement be measured (assign a supported category, evaluation method, and measurable target, or remove it)?",
            suggested_interpretation="Suggested action: reclassify to a supported category and specify measurable criteria, or delete if out of evaluation scope.",
        )

    return None
