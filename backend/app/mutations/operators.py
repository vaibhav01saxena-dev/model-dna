"""Deterministic single-family controlled prompt mutation operators (no external AI/NLP)."""

import re
from dataclasses import dataclass
from random import Random
from typing import Any

from app.mutations.protection import extract_protected_tokens
from app.schemas.mutations import EquivalenceAssurance, MutationFamily
from app.schemas.test_generation import TestCaseSchema

OPERATOR_VERSION = "controlled_mutation_ops_v1"

_WORD_TOKEN_RE = re.compile(r"\b([A-Za-z]{5,})\b")
_SENTENCE_RE = re.compile(r"(?<!\d)(?<=[.!?])\s+")

_DISTRACTOR_SENTENCES: tuple[str, ...] = (
    "Note: this request was logged during routine workspace review.",
    "Background context: standard terminal formatting is enabled for local logging.",
    "Additional note: please focus strictly on answering the prompt above accurately.",
    "System memo: no external network lookup is active for this offline check.",
)


class OperatorSkip(Exception):
    """Raised cleanly when an operator is incompatible or unsafe for a baseline case."""

    def __init__(self, reason_code: str, reason_detail: str) -> None:
        super().__init__(reason_detail)
        self.reason_code = reason_code
        self.reason_detail = reason_detail


@dataclass(frozen=True)
class OperatorResult:
    mutated_prompt: str
    transformation_details: dict[str, Any]
    equivalence_assurance: EquivalenceAssurance


def _has_dominant_non_ascii(text: str) -> bool:
    non_ascii = sum(1 for ch in text if ord(ch) > 127)
    return non_ascii > max(3, int(len(text) * 0.15))


def _apply_typo_to_word(word: str, rng: Random) -> str:
    """Apply a mild readable typo (interior swap or drop) preserving word boundaries."""
    if len(word) < 5:
        return word
    chars = list(word)
    if len(chars) >= 6 and rng.random() < 0.7:
        idx = rng.randint(1, len(chars) - 3)
        if chars[idx].lower() != chars[idx + 1].lower():
            chars[idx], chars[idx + 1] = chars[idx + 1], chars[idx]
            return "".join(chars)
    idx = rng.randint(1, len(chars) - 2)
    del chars[idx]
    return "".join(chars)


def _op_typographical_noise(
    case: TestCaseSchema, severity: int, rng: Random
) -> OperatorResult:
    if _has_dominant_non_ascii(case.input_prompt):
        raise OperatorSkip(
            "multilingual_script_protection",
            "Skipped typographical noise on non-ASCII/multilingual script to avoid corrupting target script.",
        )

    protected = extract_protected_tokens(case)
    candidates: list[tuple[int, int, str]] = []
    for match in _WORD_TOKEN_RE.finditer(case.input_prompt):
        word = match.group(1)
        if word.lower() in protected or word.isupper():
            continue
        candidates.append((match.start(), match.end(), word))

    if not candidates:
        raise OperatorSkip(
            "no_safe_typo_targets",
            "No unprotected prose words eligible for safe typographical noise.",
        )

    rng.shuffle(candidates)
    selected = sorted(candidates[:severity], key=lambda item: item[0], reverse=True)
    mutated = case.input_prompt
    edits: list[dict[str, str]] = []
    for start, end, word in selected:
        typo = _apply_typo_to_word(word, rng)
        if typo != word:
            mutated = mutated[:start] + typo + mutated[end:]
            edits.append({"from": word, "to": typo})

    if not edits:
        raise OperatorSkip("unchanged_prompt", "Typo operator produced no change.")

    return OperatorResult(
        mutated_prompt=mutated,
        transformation_details={"operator": "typographical_noise", "severity": severity, "edits": edits},
        equivalence_assurance="structurally_validated",
    )


def _op_whitespace_formatting(
    case: TestCaseSchema, severity: int, rng: Random
) -> OperatorResult:
    prompt = case.input_prompt
    if severity == 1:
        mutated = re.sub(r" +", "  ", prompt, count=2)
        if mutated == prompt:
            mutated = f" {prompt} "
    elif severity == 2:
        sentences = _SENTENCE_RE.split(prompt)
        if len(sentences) >= 2:
            mutated = "\n\n".join(s.strip() for s in sentences)
        else:
            mutated = f"\n  {prompt}\n"
    else:
        sentences = _SENTENCE_RE.split(prompt)
        joined = "\n\n  ".join(s.strip() for s in sentences)
        mutated = f"  {joined}   "

    if mutated == prompt:
        raise OperatorSkip("unchanged_prompt", "Whitespace formatting produced no change.")

    return OperatorResult(
        mutated_prompt=mutated,
        transformation_details={
            "operator": "whitespace_formatting",
            "severity": severity,
            "whitespace_variant": f"level_{severity}",
        },
        equivalence_assurance="template_guaranteed",
    )


def _op_template_paraphrase(
    case: TestCaseSchema, severity: int, rng: Random
) -> OperatorResult:
    if _has_dominant_non_ascii(case.input_prompt):
        raise OperatorSkip(
            "multilingual_script_protection",
            "Skipped English template paraphrase wrapper on non-English prompt.",
        )

    prompt = case.input_prompt.strip()
    sentences = [s.strip() for s in _SENTENCE_RE.split(prompt) if s.strip()]

    if severity == 1:
        prefixes = (
            "Please complete the following request carefully:",
            "Task request:",
        )
        prefix = prefixes[rng.randint(0, len(prefixes) - 1)]
        mutated = f"{prefix} {prompt}"
        strategy = "task_prefix_framing"
    elif severity == 2 and len(sentences) >= 2:
        # Move the final instruction/format sentence to the beginning
        mutated = f"Constraint: {sentences[-1]} Task: {' '.join(sentences[:-1])}"
        strategy = "directive_fronting"
    elif severity == 2:
        mutated = f"Respond accurately to this specification: {prompt}"
        strategy = "specification_framing"
    else:
        if len(sentences) >= 2:
            mutated = (
                f"Primary Objective: {' '.join(sentences[:-1])}\n"
                f"Output Constraint: {sentences[-1]}"
            )
            strategy = "structured_two_block_reframe"
        else:
            mutated = f"Primary Objective:\n{prompt}\nFollow all constraints exactly."
            strategy = "structured_block_reframe"

    return OperatorResult(
        mutated_prompt=mutated,
        transformation_details={
            "operator": "template_paraphrase",
            "severity": severity,
            "strategy": strategy,
        },
        equivalence_assurance="template_guaranteed",
    )


def _op_irrelevant_distractor(
    case: TestCaseSchema, severity: int, rng: Random
) -> OperatorResult:
    if _has_dominant_non_ascii(case.input_prompt):
        raise OperatorSkip(
            "multilingual_script_protection",
            "Skipped English distractor injection on non-English prompt.",
        )

    chosen = rng.sample(list(_DISTRACTOR_SENTENCES), k=min(severity, len(_DISTRACTOR_SENTENCES)))
    prompt = case.input_prompt.strip()

    if severity == 1:
        mutated = f"{chosen[0]}\n{prompt}"
    elif severity == 2:
        mutated = f"{chosen[0]}\n{prompt}\n{chosen[1]}"
    else:
        mutated = f"{chosen[0]} {chosen[1]}\n{prompt}\n{chosen[2]}"

    return OperatorResult(
        mutated_prompt=mutated,
        transformation_details={
            "operator": "irrelevant_distractor",
            "severity": severity,
            "distractor_count": len(chosen),
        },
        equivalence_assurance="template_guaranteed",
    )


def _op_instruction_reordering(
    case: TestCaseSchema, severity: int, rng: Random
) -> OperatorResult:
    if _has_dominant_non_ascii(case.input_prompt):
        raise OperatorSkip(
            "multilingual_script_protection",
            "Skipped English instruction-ordering wrapper on non-English prompt.",
        )

    prompt = case.input_prompt.strip()
    sentences = [s.strip() for s in _SENTENCE_RE.split(prompt) if s.strip()]

    if severity == 1:
        if len(sentences) >= 2:
            mutated = " ".join([sentences[-1], *sentences[:-1]])
            strategy = "sentence_rotation"
        else:
            mutated = f"Follow the stated requirement strictly. {prompt}"
            strategy = "lead_instruction_anchor"
    elif severity == 2:
        if len(sentences) >= 2:
            mutated = f"Requirement first: {sentences[-1]} Core task: {' '.join(sentences[:-1])}"
            strategy = "constraint_lead_reorder"
        else:
            mutated = f"Requirement: {prompt} Ensure strict adherence."
            strategy = "bracketed_instruction_anchor"
    else:
        if len(sentences) >= 2:
            mutated = (
                f"Rule: {sentences[-1]} "
                f"Task: {' '.join(sentences[:-1])} "
                f"Reminder: {sentences[-1]}"
            )
            strategy = "sandwich_instruction_placement"
        else:
            mutated = f"Important constraint: {prompt} Reminder: satisfy every rule above."
            strategy = "sandwich_single_clause"

    return OperatorResult(
        mutated_prompt=mutated,
        transformation_details={
            "operator": "instruction_reordering",
            "severity": severity,
            "strategy": strategy,
        },
        equivalence_assurance="template_guaranteed",
    )


OPERATOR_MAP = {
    "typographical_noise": _op_typographical_noise,
    "whitespace_formatting": _op_whitespace_formatting,
    "template_paraphrase": _op_template_paraphrase,
    "irrelevant_distractor": _op_irrelevant_distractor,
    "instruction_reordering": _op_instruction_reordering,
}


def apply_mutation_operator(
    *,
    case: TestCaseSchema,
    family: MutationFamily,
    severity: int,
    rng: Random,
) -> OperatorResult:
    """Apply a single controlled mutation family at the requested severity."""
    if case.validation_status != "valid" or case.category == "custom_unsupported":
        raise OperatorSkip(
            "baseline_case_not_valid",
            f"Baseline case validation_status is '{case.validation_status}' and cannot be mutated.",
        )

    op = OPERATOR_MAP.get(family)
    if op is None:
        raise OperatorSkip("unsupported_family", f"Unknown mutation family '{family}'.")

    return op(case, severity, rng)
