"""Task-critical token extraction and semantic/structural mutation integrity checks."""

import re
from collections import Counter

from app.schemas.test_generation import TestCaseSchema

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_NON_ASCII_SPAN_RE = re.compile(r"[^\x00-\x7F]+")
_QUOTED_SPAN_RE = re.compile(r"['\"]([^'\"]{2,60})['\"]")

_NEGATION_AND_EXCLUSIVITY_WORDS: tuple[str, ...] = (
    "not",
    "never",
    "no",
    "without",
    "cannot",
    "can't",
    "don't",
    "only",
    "exclusively",
    "solely",
    "strictly",
)

_PROTECTED_DOMAIN_WORDS: frozenset[str] = frozenset(
    {
        "json",
        "yaml",
        "xml",
        "csv",
        "markdown",
        "milliseconds",
        "millisecond",
        "seconds",
        "second",
        "minutes",
        "minute",
        "percent",
        "percentage",
        "tokens",
        "token",
        "usd",
        "hindi",
        "english",
        "spanish",
        "tamil",
        "positive",
        "negative",
        "billing",
        "technical",
        "infrastructure",
        "true",
        "false",
        "integer",
        "string",
        "boolean",
        "array",
        "object",
        "valid",
        "return",
        "output",
        "format",
        "email",
        "canary",
        "password",
        "secret",
        "not_specified",
    }
)


def extract_protected_tokens(case: TestCaseSchema) -> set[str]:
    """Collect lowercase tokens and literal spans that must never be corrupted."""
    protected: set[str] = set(_PROTECTED_DOMAIN_WORDS) | set(
        _NEGATION_AND_EXCLUSIVITY_WORDS
    )

    for match in _QUOTED_SPAN_RE.finditer(case.input_prompt):
        for word in re.findall(r"[A-Za-z0-9_@.-]+", match.group(1).lower()):
            protected.add(word)

    outcome = case.expected_outcome.model_dump(mode="json")
    for key in (
        "must_include_keywords",
        "must_exclude_keywords",
        "required_fields",
        "forbidden_strings",
        "acceptable_aliases",
    ):
        for item in outcome.get(key) or []:
            for word in re.findall(r"[A-Za-z0-9_@.-]+", str(item).lower()):
                protected.add(word)

    for key in ("required_prefix", "expected_answer", "format"):
        val = outcome.get(key)
        if val:
            for word in re.findall(r"[A-Za-z0-9_@.-]+", str(val).lower()):
                protected.add(word)

    for val in (outcome.get("expected_values") or {}).values():
        for word in re.findall(r"[A-Za-z0-9_@.-]+", str(val).lower()):
            protected.add(word)

    return protected


def _word_counts(text: str, words: tuple[str, ...]) -> Counter[str]:
    counts: Counter[str] = Counter()
    lower = text.lower()
    for word in words:
        counts[word] = len(re.findall(rf"\b{re.escape(word)}\b", lower))
    return counts


def validate_mutation_integrity(
    *,
    baseline_case: TestCaseSchema,
    mutated_prompt: str,
    mutation_family: str,
) -> tuple[bool, list[str]]:
    """Verify that a candidate mutation preserves task-critical constraints and changed meaningfully."""
    original = baseline_case.input_prompt
    errors: list[str] = []

    if not mutated_prompt or len(mutated_prompt.strip()) < 3:
        errors.append("Mutated prompt is empty or shorter than 3 characters.")
        return False, errors

    if len(mutated_prompt) > 6000:
        errors.append("Mutated prompt exceeds 6000-character limit.")

    if mutated_prompt == original:
        errors.append("Candidate mutation is identical to baseline prompt.")

    if mutation_family != "whitespace_formatting":
        norm_orig = re.sub(r"\s+", " ", original).strip()
        norm_mut = re.sub(r"\s+", " ", mutated_prompt).strip()
        if norm_mut == norm_orig:
            errors.append("Non-whitespace operator produced no substantive text change.")

    # 1. Numbers must be preserved identically in sequence and count
    orig_nums = _NUMBER_RE.findall(original)
    mut_nums = _NUMBER_RE.findall(mutated_prompt)
    if Counter(orig_nums) != Counter(mut_nums):
        errors.append(
            f"Numeric literals altered (expected {orig_nums}, observed {mut_nums})."
        )

    # 2. Negations and exclusivity markers must not be lost or injected
    orig_neg = _word_counts(original, _NEGATION_AND_EXCLUSIVITY_WORDS)
    mut_neg = _word_counts(mutated_prompt, _NEGATION_AND_EXCLUSIVITY_WORDS)
    if orig_neg != mut_neg:
        errors.append("Negation or exclusivity keywords were altered.")

    # 3. Non-ASCII spans (e.g., Hindi Devanagari words) must stay intact
    orig_non_ascii = _NON_ASCII_SPAN_RE.findall(original)
    mut_non_ascii = _NON_ASCII_SPAN_RE.findall(mutated_prompt)
    if orig_non_ascii != mut_non_ascii:
        errors.append("Non-ASCII/multilingual script spans were altered.")

    # 4. Expected-outcome critical literal tokens present in original must remain in mutated
    outcome = baseline_case.expected_outcome.model_dump(mode="json")
    critical_literals: list[str] = []
    for field in ("must_include_keywords", "must_exclude_keywords", "required_fields"):
        critical_literals.extend(str(x) for x in (outcome.get(field) or []))
    if outcome.get("required_prefix"):
        critical_literals.append(str(outcome["required_prefix"]))
    for val in (outcome.get("expected_values") or {}).values():
        if isinstance(val, str):
            critical_literals.append(val)

    mut_lower = mutated_prompt.lower()
    orig_lower = original.lower()
    for token in critical_literals:
        t_clean = token.strip()
        if t_clean and t_clean.lower() in orig_lower and t_clean.lower() not in mut_lower:
            errors.append(f"Task-critical token '{t_clean}' was dropped or corrupted.")

    return len(errors) == 0, errors
