"""Numeric comparison extraction and deterministic unit normalization."""

import re
from dataclasses import dataclass

from app.schemas.compiler import ComparisonOperator, RequirementCategory

_NUMBER_PATTERN = r"(\d+(?:\.\d+)?)"

_UNIT_PATTERNS: list[tuple[re.Pattern[str], str, float]] = [
    (re.compile(r"\b(?:ms|msec|millisecond|milliseconds)\b", re.IGNORECASE), "milliseconds", 1.0),
    (re.compile(r"\b(?:s|sec|secs|second|seconds)\b", re.IGNORECASE), "milliseconds", 1000.0),
    (re.compile(r"\b(?:min|mins|minute|minutes)\b", re.IGNORECASE), "milliseconds", 60000.0),
    (re.compile(r"(?:%|\bpercent\b|\bpercentage\b)", re.IGNORECASE), "percentage", 1.0),
    (re.compile(r"\b(?:tokens?|tok)\b", re.IGNORECASE), "tokens", 1.0),
    (re.compile(r"(?:\$|\busd\b|\bdollars?\b)", re.IGNORECASE), "usd", 1.0),
    (re.compile(r"\bcents?\b", re.IGNORECASE), "usd", 0.01),
]


@dataclass(frozen=True)
class NumericConstraint:
    """Normalized numerical bound extracted from requirement text."""

    operator: ComparisonOperator
    target_value: float
    target_max_value: float | None
    unit: str | None
    negated: bool = False


def normalize_value_and_unit(
    raw_value: float, unit_text: str | None, category: RequirementCategory
) -> tuple[float, str | None]:
    """Convert raw numeric values and unit strings into canonical compiler units."""
    if unit_text:
        for pattern, canonical_unit, multiplier in _UNIT_PATTERNS:
            if pattern.search(unit_text):
                normalized = round(raw_value * multiplier, 4)
                if normalized.is_integer():
                    normalized = float(int(normalized))
                return normalized, canonical_unit

    # Percentage ratio normalization (e.g., 0.90 accuracy -> 90 percentage)
    if category in ("correctness", "consistency", "robustness") and 0.0 < raw_value <= 1.0:
        pct = round(raw_value * 100.0, 4)
        if pct.is_integer():
            pct = float(int(pct))
        return pct, "percentage"

    if category == "latency" and not unit_text:
        return raw_value, None

    return raw_value, unit_text.lower() if unit_text else None


def _detect_unit_after(text_slice: str) -> str | None:
    match = re.match(
        r"^\s*(%|percent(?:age)?|milliseconds?|msec|ms|seconds?|secs?|sec|s|minutes?|mins?|min|tokens?|tok|usd|dollars?|cents?)\b",
        text_slice,
        re.IGNORECASE,
    )
    if match:
        return match.group(1)
    # Check leading currency symbol handled separately or immediate '%'
    if text_slice.lstrip().startswith("%"):
        return "%"
    return None


def extract_numeric_constraint(
    text: str, category: RequirementCategory
) -> NumericConstraint | None:
    """Extract comparison operator, numeric value(s), and canonical unit."""
    # 1. Range: between X [unit] and Y [unit] | from X to Y [unit]
    range_match = re.search(
        rf"(?:\bbetween\s+{_NUMBER_PATTERN}\s*([a-z%$]*)\s+and\s+{_NUMBER_PATTERN}\s*([a-z%$]*)|"
        rf"\bfrom\s+{_NUMBER_PATTERN}\s*([a-z%$]*)\s+to\s+{_NUMBER_PATTERN}\s*([a-z%$]*))",
        text,
        re.IGNORECASE,
    )
    if range_match:
        groups = range_match.groups()
        if groups[0] is not None:
            v1, u1, v2, u2 = float(groups[0]), groups[1], float(groups[2]), groups[3]
        else:
            v1, u1, v2, u2 = float(groups[4]), groups[5], float(groups[6]), groups[7]
        unit_hint = u2 or u1 or None
        norm1, canon_unit = normalize_value_and_unit(v1, unit_hint, category)
        norm2, _ = normalize_value_and_unit(v2, unit_hint, category)
        low, high = min(norm1, norm2), max(norm1, norm2)
        return NumericConstraint(
            operator="between",
            target_value=low,
            target_max_value=high,
            unit=canon_unit,
        )

    # 2. Negated upper / lower bounds
    neg_upper = re.search(
        rf"\b(?:must\s+not|should\s+not|cannot|can't|never|do\s+not|don't)\s+(?:exceed|go\s+above|be\s+(?:more|greater|higher|slower)\s+than|take\s+(?:more|longer)\s+than)\s+{_NUMBER_PATTERN}(.*)$",
        text,
        re.IGNORECASE,
    )
    if neg_upper:
        val = float(neg_upper.group(1))
        unit_hint = _detect_unit_after(neg_upper.group(2))
        norm, canon_unit = normalize_value_and_unit(val, unit_hint, category)
        return NumericConstraint(
            operator="lte", target_value=norm, target_max_value=None, unit=canon_unit, negated=True
        )

    neg_lower = re.search(
        rf"\b(?:must\s+not|should\s+not|cannot|can't|never)\s+(?:drop|fall|be\s+(?:less|lower|fewer))\s+(?:below|than)\s+{_NUMBER_PATTERN}(.*)$",
        text,
        re.IGNORECASE,
    )
    if neg_lower:
        val = float(neg_lower.group(1))
        unit_hint = _detect_unit_after(neg_lower.group(2))
        norm, canon_unit = normalize_value_and_unit(val, unit_hint, category)
        return NumericConstraint(
            operator="gte", target_value=norm, target_max_value=None, unit=canon_unit, negated=True
        )

    # 3. Standard comparison phrases (order matters: specific multi-word phrases first)
    operator_patterns: list[tuple[re.Pattern[str], ComparisonOperator]] = [
        (
            re.compile(
                rf"(?:<=|\bat\s+most\b|\bno\s+more\s+than\b|\bwithin\b|\bup\s+to\b|\bmaximum(?:\s+(?:[a-z]+\s+){{0,4}}?(?:of\s+)?)?|\bmax(?:\s+(?:[a-z]+\s+){{0,3}}?(?:of\s+)?)?)\s*\$?{_NUMBER_PATTERN}(.*)$",
                re.IGNORECASE,
            ),
            "lte",
        ),
        (
            re.compile(
                rf"(?:\bstrictly\s+less\s+than\b|\bless\s+than\b|\bfewer\s+than\b|\bunder\b|\bbelow\b|<)\s*\$?{_NUMBER_PATTERN}(.*)$",
                re.IGNORECASE,
            ),
            "lt",
        ),
        (
            re.compile(
                rf"(?:>=|\bat\s+least\b|\bno\s+less\s+than\b|\bno\s+fewer\s+than\b|\bminimum(?:\s+(?:[a-z]+\s+){{0,4}}?(?:of\s+)?)?|\bmin(?:\s+(?:[a-z]+\s+){{0,3}}?(?:of\s+)?)?)\s*\$?{_NUMBER_PATTERN}(.*)$",
                re.IGNORECASE,
            ),
            "gte",
        ),
        (
            re.compile(
                rf"(?:\bgreater\s+than\b|\bmore\s+than\b|\bhigher\s+than\b|\babove\b|\bover\b|>)\s*\$?{_NUMBER_PATTERN}(.*)$",
                re.IGNORECASE,
            ),
            "gt",
        ),
        (
            re.compile(
                rf"(?:\bexactly\b|\bequal\s+to\b|=)\s*\$?{_NUMBER_PATTERN}(.*)$",
                re.IGNORECASE,
            ),
            "eq",
        ),
    ]

    for pattern, operator in operator_patterns:
        match = pattern.search(text)
        if match:
            val = float(match.group(1))
            tail = match.group(2)
            # Check currency '$' immediately before number
            currency_prefix = "$" if "$" in match.group(0).split(match.group(1))[0] else None
            unit_hint = _detect_unit_after(tail) or currency_prefix
            norm, canon_unit = normalize_value_and_unit(val, unit_hint, category)
            return NumericConstraint(
                operator=operator,
                target_value=norm,
                target_max_value=None,
                unit=canon_unit,
            )

    return None


def extract_explicit_weight(text: str) -> float | None:
    """Return an explicit evaluation weight only if stated in the text."""
    match = re.search(
        r"\bweight\s*(?:of|=|:)?\s*(\d+(?:\.\d+)?)\s*(%)?",
        text,
        re.IGNORECASE,
    )
    if not match:
        return None
    raw = float(match.group(1))
    is_pct = bool(match.group(2))
    if is_pct or raw > 1.0:
        if 0.0 < raw <= 100.0:
            return round(raw / 100.0, 4)
        return None
    if 0.0 < raw <= 1.0:
        return round(raw, 4)
    return None
