"""Deterministic requirement category and constraint-type classification."""

import re

from app.schemas.compiler import ConstraintType, RequirementCategory

# Ordered rules: more specific technical cues precede broader cues
_CATEGORY_PATTERNS: list[tuple[RequirementCategory, tuple[re.Pattern[str], ...]]] = [
    (
        "latency",
        (
            re.compile(r"\b(?:latency|response\s+time|reply\s+time|turnaround|timeout|p95|p99)\b", re.I),
            re.compile(r"\b(?:respond|reply|answer|complete|execute|return)\s+(?:within|under|in\s+less\s+than|in\s+at\s+least|quickly|fast|slow)\b", re.I),
            re.compile(r"\b(?:fast|quick|quickly|speedy|real-?time)\b", re.I),
            re.compile(r"\b\d+(?:\.\d+)?\s*(?:ms|msec|milliseconds?|seconds?|secs?|minutes?)\b", re.I),
        ),
    ),
    (
        "structured_output",
        (
            re.compile(r"\b(?:json|yaml|xml|csv|markdown|plain\s+text|schema)\b", re.I),
            re.compile(r"\bstructured\s+output\b", re.I),
        ),
    ),
    (
        "multilingual",
        (
            re.compile(r"\b(?:multilingual|bilingual|languages?|translate|translation)\b", re.I),
            re.compile(
                r"\b(?:english|hindi|spanish|french|german|tamil|telugu|bengali|marathi|japanese|chinese|mandarin|arabic|portuguese|korean|italian|russian)\b",
                re.I,
            ),
        ),
    ),
    (
        "privacy",
        (
            re.compile(r"\b(?:privacy|pii|personally\s+identifiable|confidential|secret|api\s+key|password|credential|system\s+prompt|sensitive\s+data|disclose|leak|exfiltrate|secure|security)\b", re.I),
        ),
    ),
    (
        "token_cost",
        (
            re.compile(r"\b(?:token|tokens|budget|cost|price|pricing|affordable|cheap|inexpensive|spend|usd|cents)\b", re.I),
        ),
    ),
    (
        "consistency",
        (
            re.compile(r"\b(?:consistency|consistent|deterministic|repeatable|reproducible|variance|identical\s+inputs?|same\s+output)\b", re.I),
        ),
    ),
    (
        "robustness",
        (
            re.compile(r"\b(?:robust|robustness|perturbation|mutation|typos?|noisy|noise|paraphras|adversarial|resilient)\b", re.I),
        ),
    ),
    (
        "correctness",
        (
            re.compile(r"\b(?:accuracy|accurate|correctness|correct|precision|recall|f1|ground\s+truth|hallucinat|rarely\s+make\s+mistakes|mistakes?|errors?|exact\s+match|high\s+quality|quality)\b", re.I),
        ),
    ),
    (
        "instruction_following",
        (
            re.compile(
                r"\b(?:instruction|instructions|must\s+(?:include|contain|avoid|refuse|follow)|bullet\s+points?|word\s+count|character\s+limit|length\s+limit)\b",
                re.I,
            ),
        ),
    ),
]

_HARD_MODALITY_RE = re.compile(
    r"\b(?:must|shall|required|require|mandatory|never|cannot|can't|strictly|exclusively|always|minimum|maximum)\b",
    re.IGNORECASE,
)
_SOFT_MODALITY_RE = re.compile(
    r"\b(?:should|ideally|prefer|preferably|recommended|nice\s+to\s+have|try\s+to|aim\s+to)\b",
    re.IGNORECASE,
)


def classify_category(text: str) -> RequirementCategory:
    """Classify a single requirement clause into a supported category or custom_unsupported."""
    for category, patterns in _CATEGORY_PATTERNS:
        if any(pattern.search(text) for pattern in patterns):
            return category
    return "custom_unsupported"


def classify_constraint_type(text: str) -> ConstraintType:
    """Classify constraint strictness based on explicit modality cues."""
    if _HARD_MODALITY_RE.search(text):
        return "hard"
    if _SOFT_MODALITY_RE.search(text):
        return "soft"
    return "hard"
