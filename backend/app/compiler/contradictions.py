"""Deterministic contradiction detection across compatible evaluation scopes."""

from dataclasses import dataclass
from itertools import combinations
from uuid import uuid4

from app.schemas.compiler import CompiledSpecification, ConflictItem


@dataclass(frozen=True)
class _BoundInterval:
    low: float
    low_inclusive: bool
    high: float
    high_inclusive: bool


def _to_interval(spec: CompiledSpecification) -> _BoundInterval | None:
    if not isinstance(spec.target_value, (int, float)) or spec.operator is None:
        return None
    val = float(spec.target_value)
    op = spec.operator
    if op == "gte":
        return _BoundInterval(val, True, float("inf"), False)
    if op == "gt":
        return _BoundInterval(val, False, float("inf"), False)
    if op == "lte":
        return _BoundInterval(float("-inf"), False, val, True)
    if op == "lt":
        return _BoundInterval(float("-inf"), False, val, False)
    if op == "eq":
        return _BoundInterval(val, True, val, True)
    if op == "between" and spec.target_max_value is not None:
        return _BoundInterval(val, True, float(spec.target_max_value), True)
    return None


def _intervals_overlap(a: _BoundInterval, b: _BoundInterval) -> bool:
    if a.low > b.low:
        low, low_inc = a.low, a.low_inclusive
    elif b.low > a.low:
        low, low_inc = b.low, b.low_inclusive
    else:
        low = a.low
        low_inc = a.low_inclusive and b.low_inclusive

    if a.high < b.high:
        high, high_inc = a.high, a.high_inclusive
    elif b.high < a.high:
        high, high_inc = b.high, b.high_inclusive
    else:
        high = a.high
        high_inc = a.high_inclusive and b.high_inclusive

    if low < high:
        return True
    if low == high:
        return low_inc and high_inc
    return False


def _same_scope(a: CompiledSpecification, b: CompiledSpecification) -> bool:
    """Return True if constraints apply to the same explicit scope or both are global."""
    scope_a = a.scope_hint.lower() if a.scope_hint else None
    scope_b = b.scope_hint.lower() if b.scope_hint else None
    if scope_a is not None and scope_b is not None:
        return scope_a == scope_b
    if scope_a is None and scope_b is None:
        return True
    # Only compare a global rule against a sub-scope rule if the global rule itself is exclusive/negated
    global_spec = a if scope_a is None else b
    return bool(global_spec.exclusivity or global_spec.negated)


def detect_conflicts(specifications: list[CompiledSpecification]) -> list[ConflictItem]:
    """Detect deterministic contradictions between pairs of compiled specifications."""
    conflicts: list[ConflictItem] = []

    for spec_a, spec_b in combinations(specifications, 2):
        if not _same_scope(spec_a, spec_b):
            continue

        # 1. Numeric bound conflicts on same category + compatible unit
        if (
            spec_a.category == spec_b.category
            and spec_a.unit == spec_b.unit
            and spec_a.unit is not None
        ):
            int_a = _to_interval(spec_a)
            int_b = _to_interval(spec_b)
            if int_a is not None and int_b is not None and not _intervals_overlap(int_a, int_b):
                conflicts.append(
                    ConflictItem(
                        id=f"conf_{uuid4().hex[:12]}",
                        specification_ids=[spec_a.id, spec_b.id],
                        metric_or_scope=f"{spec_a.category} ({spec_a.unit})",
                        explanation=(
                            f"Incompatible {spec_a.category} bounds: "
                            f"'{spec_a.normalized_description}' ({spec_a.operator} {spec_a.target_value} {spec_a.unit}) "
                            f"conflicts with '{spec_b.normalized_description}' ({spec_b.operator} {spec_b.target_value} {spec_b.unit})."
                        ),
                        severity="hard",
                        suggested_resolution=(
                            f"Adjust or remove one of the conflicting {spec_a.category} thresholds so a non-empty valid range exists."
                        ),
                    )
                )
                continue

        # 2. Structured output format conflicts
        if (
            spec_a.category == "structured_output"
            and spec_b.category == "structured_output"
            and spec_a.required_format
            and spec_b.required_format
        ):
            fmt_a = spec_a.required_format.lower()
            fmt_b = spec_b.required_format.lower()
            if fmt_a == fmt_b and spec_a.negated != spec_b.negated:
                conflicts.append(
                    ConflictItem(
                        id=f"conf_{uuid4().hex[:12]}",
                        specification_ids=[spec_a.id, spec_b.id],
                        metric_or_scope=f"structured_output ({spec_a.required_format})",
                        explanation=(
                            f"One requirement requires {spec_a.required_format} while another prohibits {spec_b.required_format}."
                        ),
                        severity="hard",
                        suggested_resolution="Remove the contradictory format rule or clarify distinct scopes.",
                    )
                )
                continue
            if (
                fmt_a != fmt_b
                and not spec_a.negated
                and not spec_b.negated
                and spec_a.exclusivity
                and spec_b.exclusivity
            ):
                conflicts.append(
                    ConflictItem(
                        id=f"conf_{uuid4().hex[:12]}",
                        specification_ids=[spec_a.id, spec_b.id],
                        metric_or_scope="structured_output (exclusive format)",
                        explanation=(
                            f"Output cannot be exclusively {spec_a.required_format} and exclusively {spec_b.required_format} simultaneously."
                        ),
                        severity="hard",
                        suggested_resolution="Choose one exclusive output format or relax exclusivity on one requirement.",
                    )
                )
                continue

        # 3. Multilingual exclusivity conflicts
        if (
            spec_a.category == "multilingual"
            and spec_b.category == "multilingual"
            and spec_a.required_languages
            and spec_b.required_languages
        ):
            langs_a = {lang.lower() for lang in spec_a.required_languages}
            langs_b = {lang.lower() for lang in spec_b.required_languages}
            if (spec_a.exclusivity or spec_b.exclusivity) and not (langs_a == langs_b):
                if (spec_a.exclusivity and spec_b.exclusivity and langs_a.isdisjoint(langs_b)) or (
                    spec_a.exclusivity and not langs_b.issubset(langs_a)
                ) or (
                    spec_b.exclusivity and not langs_a.issubset(langs_b)
                ):
                    conflicts.append(
                        ConflictItem(
                            id=f"conf_{uuid4().hex[:12]}",
                            specification_ids=[spec_a.id, spec_b.id],
                            metric_or_scope="multilingual (exclusive language)",
                            explanation=(
                                f"Exclusive language constraint ({', '.join(spec_a.required_languages)}) "
                                f"conflicts with ({', '.join(spec_b.required_languages)}) for the same scope."
                            ),
                            severity="hard",
                            suggested_resolution="Remove exclusivity ('only') to support multiple languages, or assign distinct task scopes.",
                        )
                    )

    return conflicts
