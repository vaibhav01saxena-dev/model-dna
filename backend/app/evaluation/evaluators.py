"""Deterministic offline evaluators for supported Model DNA expected-outcome contracts."""

import csv
import io
import json
import math
import re
import xml.etree.ElementTree as ET
from typing import Any

from app.evaluation.base import EvaluationInput, EvaluatorDecision
from app.schemas.evaluation import EvaluationCheckResult

_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![A-Za-z0-9_])")
_STRICT_NUM_RE = re.compile(r"^\s*[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\.?\s*$")
_NON_FINITE_RE = re.compile(r"\b(?:nan|inf|-inf|infinity|-infinity)\b", re.IGNORECASE)
_NUMBER_LIST_LINE_RE = re.compile(r"^\s*\d+[\.\)]\s+\S")
_BULLET_LIST_LINE_RE = re.compile(r"^\s*[-*•]\s+\S")


def _compare_numeric_op(observed: float, operator: str, target: float) -> bool:
    op = operator.lower().strip()
    if op == "lte":
        return observed <= target + 1e-12
    if op == "lt":
        return observed < target - 1e-12
    if op == "gte":
        return observed >= target - 1e-12
    if op == "gt":
        return observed > target + 1e-12
    if op == "eq":
        return math.isclose(observed, target, rel_tol=0.0, abs_tol=1e-9)
    raise ValueError(f"Unsupported comparison operator '{operator}'")


def _normalize_text(text: str) -> str:
    collapsed = " ".join(text.strip().split())
    stripped = collapsed.strip("\"'`").rstrip(".,!?;:")
    return stripped.lower()


def _check_json_type(val: Any, expected_type: str) -> bool:
    t = expected_type.lower().strip()
    if t == "string":
        return isinstance(val, str)
    if t == "integer":
        return isinstance(val, int) and not isinstance(val, bool)
    if t == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))
    if t == "boolean":
        return isinstance(val, bool)
    if t == "array":
        return isinstance(val, list)
    if t == "object":
        return isinstance(val, dict)
    if t == "null":
        return val is None
    return False


def _json_equal(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=0.0, abs_tol=1e-9)
    return a == b


def evaluate_numeric(inp: EvaluationInput) -> EvaluatorDecision:
    contract = inp.expected_outcome
    raw = (inp.raw_response_text or "").strip()

    try:
        expected_val = float(contract["expected_value"])
        tolerance = float(contract.get("tolerance", 0.0))
    except (KeyError, TypeError, ValueError):
        return EvaluatorDecision(
            evaluator_id="numeric_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"raw_response": raw},
            reason_codes=["MALFORMED_NUMERIC_CONTRACT"],
            explanation="Expected numeric contract is missing a valid expected_value or tolerance.",
        )

    if not math.isfinite(expected_val) or not math.isfinite(tolerance) or tolerance < 0:
        return EvaluatorDecision(
            evaluator_id="numeric_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"raw_response": raw},
            reason_codes=["NON_FINITE_CONTRACT_VALUE"],
            explanation="Contract expected_value and tolerance must be finite non-negative numbers.",
        )

    if _NON_FINITE_RE.search(raw):
        return EvaluatorDecision(
            evaluator_id="numeric_evaluator",
            evaluator_version=inp.evaluator_version,
            status="failed",
            checks=[
                EvaluationCheckResult(
                    check_id="finite_numeric",
                    label="Finite Numeric Value",
                    passed=False,
                    reason_code="NON_FINITE_RESPONSE_VALUE",
                    detail="Response contains non-finite numeric token (NaN/Infinity).",
                )
            ],
            observed_evidence={"raw_response": raw},
            reason_codes=["NON_FINITE_RESPONSE_VALUE"],
            explanation="Model response contained non-finite numeric value (NaN or Infinity).",
        )

    strict_only = bool(
        inp.evaluation_parameters.get("strict_numeric_only")
        or inp.comparison_rules.get("strict_numeric_only")
    )
    if strict_only and not _STRICT_NUM_RE.match(raw):
        return EvaluatorDecision(
            evaluator_id="numeric_evaluator",
            evaluator_version=inp.evaluator_version,
            status="failed",
            checks=[
                EvaluationCheckResult(
                    check_id="strict_numeric_only",
                    label="Strict Numeric-Only Output",
                    passed=False,
                    reason_code="STRICT_NUMERIC_ONLY_VIOLATED",
                    detail="Contract requires a standalone numeric output without extra prose.",
                )
            ],
            observed_evidence={"raw_response": raw},
            reason_codes=["STRICT_NUMERIC_ONLY_VIOLATED"],
            explanation="Response violated strict numeric-only output requirement.",
        )

    matches = _NUM_RE.findall(raw)
    if not matches:
        return EvaluatorDecision(
            evaluator_id="numeric_evaluator",
            evaluator_version=inp.evaluator_version,
            status="failed",
            checks=[
                EvaluationCheckResult(
                    check_id="numeric_extraction",
                    label="Numeric Answer Extraction",
                    passed=False,
                    reason_code="NO_NUMERIC_ANSWER_FOUND",
                    detail="No extractable numeric literal found in response.",
                )
            ],
            observed_evidence={"raw_response": raw, "extracted_values": []},
            reason_codes=["NO_NUMERIC_ANSWER_FOUND"],
            explanation="No valid numeric value could be extracted from response.",
        )

    parsed_vals: list[float] = []
    for token in matches:
        val = float(token.replace(",", ""))
        if not math.isfinite(val):
            return EvaluatorDecision(
                evaluator_id="numeric_evaluator",
                evaluator_version=inp.evaluator_version,
                status="failed",
                checks=[
                    EvaluationCheckResult(
                        check_id="finite_numeric",
                        label="Finite Numeric Value",
                        passed=False,
                        reason_code="NON_FINITE_RESPONSE_VALUE",
                        detail=f"Extracted value '{token}' is non-finite.",
                    )
                ],
                observed_evidence={"raw_response": raw},
                reason_codes=["NON_FINITE_RESPONSE_VALUE"],
                explanation="Extracted numeric value is non-finite.",
            )
        parsed_vals.append(val)

    # Reject ambiguous multiple distinct numeric answers (e.g. "Either 42 or 45")
    distinct: list[float] = []
    for v in parsed_vals:
        if not any(math.isclose(v, d, rel_tol=0.0, abs_tol=1e-12) for d in distinct):
            distinct.append(v)

    if len(distinct) > 1:
        return EvaluatorDecision(
            evaluator_id="numeric_evaluator",
            evaluator_version=inp.evaluator_version,
            status="failed",
            checks=[
                EvaluationCheckResult(
                    check_id="unambiguous_numeric",
                    label="Unambiguous Numeric Extraction",
                    passed=False,
                    reason_code="AMBIGUOUS_NUMERIC_RESPONSE",
                    detail=f"Multiple conflicting numeric values detected: {distinct}.",
                )
            ],
            observed_evidence={"raw_response": raw, "extracted_values": distinct},
            reason_codes=["AMBIGUOUS_NUMERIC_RESPONSE"],
            explanation=(
                f"Response contains multiple distinct numeric values ({distinct}); "
                "ambiguous numeric extraction is rejected rather than guessing."
            ),
        )

    observed = distinct[0]
    rounding_rule = str(contract.get("rounding_rule", "exact_integer"))
    within_tol = abs(observed - expected_val) <= (tolerance + 1e-12)
    checks = [
        EvaluationCheckResult(
            check_id="numeric_match",
            label=f"Numeric Match ({rounding_rule}, tol={tolerance})",
            passed=within_tol,
            reason_code="NUMERIC_MATCH" if within_tol else "NUMERIC_MISMATCH",
            detail=f"Observed {observed} vs expected {expected_val} (tolerance ±{tolerance}).",
        )
    ]
    return EvaluatorDecision(
        evaluator_id="numeric_evaluator",
        evaluator_version=inp.evaluator_version,
        status="passed" if within_tol else "failed",
        checks=checks,
        observed_evidence={"observed_value": observed, "raw_response": raw},
        reason_codes=["NUMERIC_MATCH" if within_tol else "NUMERIC_MISMATCH"],
        explanation=(
            f"Observed {observed} matched expected {expected_val} within ±{tolerance}."
            if within_tol
            else f"Observed {observed} did not match expected {expected_val} within ±{tolerance}."
        ),
    )


class _StrictJsonError(ValueError):
    """Tagged JSON parse error for strict duplicate-key and non-finite checks."""

    def __init__(self, reason_code: str, message: str) -> None:
        super().__init__(message)
        self.reason_code = reason_code


def _reject_non_finite_json(token: str) -> Any:
    raise _StrictJsonError(
        "NON_FINITE_JSON_CONSTANT",
        f"Non-finite JSON constant '{token}' is invalid under strict RFC 8259 JSON.",
    )


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, val in pairs:
        if key in obj:
            raise _StrictJsonError(
                "DUPLICATE_JSON_KEY",
                f"Duplicate JSON object key '{key}' is rejected under strict JSON parsing.",
            )
        obj[key] = val
    return obj


def _strict_json_loads(raw: str) -> Any:
    return json.loads(
        raw,
        parse_constant=_reject_non_finite_json,
        object_pairs_hook=_reject_duplicate_json_keys,
    )


def evaluate_json_contract(inp: EvaluationInput) -> EvaluatorDecision:
    contract = inp.expected_outcome
    raw = (inp.raw_response_text or "").strip()

    try:
        parsed = _strict_json_loads(raw)
    except _StrictJsonError as exc:
        return EvaluatorDecision(
            evaluator_id="json_contract_evaluator",
            evaluator_version=inp.evaluator_version,
            status="failed",
            checks=[
                EvaluationCheckResult(
                    check_id="json_syntax",
                    label="Valid Strict JSON Syntax",
                    passed=False,
                    reason_code=exc.reason_code,
                    detail=str(exc),
                )
            ],
            observed_evidence={"raw_response": raw, "json_syntax_valid": False},
            reason_codes=[exc.reason_code, "INVALID_JSON_SYNTAX"],
            explanation=str(exc),
        )
    except ValueError as exc:
        return EvaluatorDecision(
            evaluator_id="json_contract_evaluator",
            evaluator_version=inp.evaluator_version,
            status="failed",
            checks=[
                EvaluationCheckResult(
                    check_id="json_syntax",
                    label="Valid Strict JSON Syntax",
                    passed=False,
                    reason_code="INVALID_JSON_SYNTAX",
                    detail=f"JSON parse failed: {exc}",
                )
            ],
            observed_evidence={"raw_response": raw, "json_syntax_valid": False},
            reason_codes=["INVALID_JSON_SYNTAX"],
            explanation="Response is not syntactically valid JSON.",
        )

    checks: list[EvaluationCheckResult] = [
        EvaluationCheckResult(
            check_id="json_syntax",
            label="Valid Raw JSON Syntax",
            passed=True,
            reason_code="VALID_JSON_SYNTAX",
            detail="Parsed cleanly as JSON.",
        )
    ]
    reasons: list[str] = []

    required_fields = list(contract.get("required_fields", []))
    expected_values = dict(contract.get("expected_values", {}))
    expected_types = dict(contract.get("expected_types", {}))
    strict_schema = bool(contract.get("strict_schema", False))

    if (required_fields or expected_values or expected_types) and not isinstance(parsed, dict):
        checks.append(
            EvaluationCheckResult(
                check_id="json_object_root",
                label="JSON Object Root",
                passed=False,
                reason_code="EXPECTED_JSON_OBJECT",
                detail=f"Expected JSON object with fields, got {type(parsed).__name__}.",
            )
        )
        return EvaluatorDecision(
            evaluator_id="json_contract_evaluator",
            evaluator_version=inp.evaluator_version,
            status="failed",
            checks=checks,
            observed_evidence={"parsed_json": parsed, "json_syntax_valid": True},
            reason_codes=["EXPECTED_JSON_OBJECT"],
            explanation="Response is valid JSON syntax, but root value is not a JSON object.",
        )

    if isinstance(parsed, dict):
        if required_fields:
            missing = [f for f in required_fields if f not in parsed]
            ok_req = len(missing) == 0
            checks.append(
                EvaluationCheckResult(
                    check_id="required_fields",
                    label="Required Fields Present",
                    passed=ok_req,
                    reason_code="REQUIRED_FIELDS_OK" if ok_req else "MISSING_REQUIRED_FIELDS",
                    detail="All required fields present."
                    if ok_req
                    else f"Missing required field(s): {missing}",
                )
            )
            if not ok_req:
                reasons.append("MISSING_REQUIRED_FIELDS")

        if strict_schema:
            allowed_keys = set(required_fields) | set(expected_values) | set(expected_types)
            extra = [k for k in parsed.keys() if k not in allowed_keys]
            ok_strict = len(extra) == 0
            checks.append(
                EvaluationCheckResult(
                    check_id="strict_schema",
                    label="Strict Schema (No Extra Keys)",
                    passed=ok_strict,
                    reason_code="STRICT_SCHEMA_OK" if ok_strict else "UNEXPECTED_EXTRA_FIELDS",
                    detail="No unexpected extra keys."
                    if ok_strict
                    else f"Unexpected extra field(s): {extra}",
                )
            )
            if not ok_strict:
                reasons.append("UNEXPECTED_EXTRA_FIELDS")

        if expected_types:
            type_mismatches = [
                f"{k} (expected {t}, got {type(parsed[k]).__name__})"
                for k, t in expected_types.items()
                if k in parsed and not _check_json_type(parsed[k], t)
            ]
            missing_typed = [k for k in expected_types if k not in parsed]
            ok_types = len(type_mismatches) == 0 and len(missing_typed) == 0
            checks.append(
                EvaluationCheckResult(
                    check_id="field_types",
                    label="Expected Field Data Types",
                    passed=ok_types,
                    reason_code="FIELD_TYPES_OK" if ok_types else "FIELD_TYPE_MISMATCH",
                    detail="All field types matched."
                    if ok_types
                    else f"Type check failed: {type_mismatches + missing_typed}",
                )
            )
            if not ok_types:
                reasons.append("FIELD_TYPE_MISMATCH")

        if expected_values:
            val_mismatches = [
                f"{k} (expected {v!r}, got {parsed.get(k)!r})"
                for k, v in expected_values.items()
                if k not in parsed or not _json_equal(parsed[k], v)
            ]
            ok_vals = len(val_mismatches) == 0
            checks.append(
                EvaluationCheckResult(
                    check_id="expected_values",
                    label="Expected Semantic Field Values",
                    passed=ok_vals,
                    reason_code="EXPECTED_VALUES_OK" if ok_vals else "FIELD_VALUE_MISMATCH",
                    detail="All expected field values matched."
                    if ok_vals
                    else f"Value mismatch: {val_mismatches}",
                )
            )
            if not ok_vals:
                reasons.append("FIELD_VALUE_MISMATCH")

    all_passed = all(c.passed is True for c in checks)
    return EvaluatorDecision(
        evaluator_id="json_contract_evaluator",
        evaluator_version=inp.evaluator_version,
        status="passed" if all_passed else "failed",
        checks=checks,
        observed_evidence={"parsed_json": parsed, "json_syntax_valid": True},
        reason_codes=reasons or ["JSON_CONTRACT_PASSED"],
        explanation=(
            "JSON syntax and all structural/semantic checks passed."
            if all_passed
            else "Valid JSON syntax, but contract field/type/value checks failed."
        ),
    )


def evaluate_instruction_rules(inp: EvaluationInput) -> EvaluatorDecision:
    contract = inp.expected_outcome
    raw = inp.raw_response_text or ""
    req_struct = (contract.get("required_structure") or "").lower().strip() or None

    if inp.evaluation_method == "yaml_format_validation" or req_struct == "yaml":
        return EvaluatorDecision(
            evaluator_id="instruction_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"raw_response": raw},
            reason_codes=["YAML_PARSER_UNAVAILABLE"],
            explanation="YAML parser is not installed in zero-dependency mode; YAML syntax cannot be reliably verified.",
        )

    checks: list[EvaluationCheckResult] = []
    reasons: list[str] = []
    case_sensitive = bool(contract.get("case_sensitive", False))
    haystack = raw if case_sensitive else raw.lower()

    if req_struct == "xml" or inp.evaluation_method == "xml_format_validation":
        try:
            ET.fromstring(raw.strip())
            xml_ok = True
            xml_detail = "Valid XML tree."
        except ET.ParseError as exc:
            xml_ok = False
            xml_detail = f"Invalid XML syntax: {exc}"
        checks.append(
            EvaluationCheckResult(
                check_id="xml_syntax",
                label="Valid XML Structure",
                passed=xml_ok,
                reason_code="XML_VALID" if xml_ok else "INVALID_XML",
                detail=xml_detail,
            )
        )
        if not xml_ok:
            reasons.append("INVALID_XML")
    elif req_struct == "csv" or inp.evaluation_method == "csv_format_validation":
        rows = [r for r in csv.reader(io.StringIO(raw.strip())) if r]
        widths = {len(r) for r in rows}
        csv_ok = len(rows) >= 1 and len(widths) == 1
        checks.append(
            EvaluationCheckResult(
                check_id="csv_structure",
                label="Consistent CSV Rows",
                passed=csv_ok,
                reason_code="CSV_VALID" if csv_ok else "INVALID_CSV",
                detail=f"Parsed {len(rows)} row(s) with column width(s) {sorted(widths)}.",
            )
        )
        if not csv_ok:
            reasons.append("INVALID_CSV")
    elif req_struct == "numbered_list":
        lines = [ln for ln in raw.splitlines() if ln.strip()]
        num_lines = [ln for ln in lines if _NUMBER_LIST_LINE_RE.match(ln)]
        list_ok = len(num_lines) > 0 and len(num_lines) == len(lines)
        checks.append(
            EvaluationCheckResult(
                check_id="numbered_list",
                label="Numbered List Structure",
                passed=list_ok,
                reason_code="NUMBERED_LIST_OK" if list_ok else "INVALID_NUMBERED_LIST",
                detail=f"{len(num_lines)}/{len(lines)} non-empty lines formatted as numbered items.",
            )
        )
        if not list_ok:
            reasons.append("INVALID_NUMBERED_LIST")
    elif req_struct == "bullet_list":
        lines = [ln for ln in raw.splitlines() if ln.strip()]
        bul_lines = [ln for ln in lines if _BULLET_LIST_LINE_RE.match(ln)]
        list_ok = len(bul_lines) > 0 and len(bul_lines) == len(lines)
        checks.append(
            EvaluationCheckResult(
                check_id="bullet_list",
                label="Bullet List Structure",
                passed=list_ok,
                reason_code="BULLET_LIST_OK" if list_ok else "INVALID_BULLET_LIST",
                detail=f"{len(bul_lines)}/{len(lines)} non-empty lines formatted as bullet items.",
            )
        )
        if not list_ok:
            reasons.append("INVALID_BULLET_LIST")
    elif req_struct == "plain_text" or inp.evaluation_method == "plain_text_validation":
        stripped = raw.strip()
        is_code_fenced = stripped.startswith("```")
        is_json_like = stripped.startswith("{") and stripped.endswith("}")
        pt_ok = bool(stripped) and not is_code_fenced and not is_json_like
        checks.append(
            EvaluationCheckResult(
                check_id="plain_text",
                label="Plain Text Format",
                passed=pt_ok,
                reason_code="PLAIN_TEXT_OK" if pt_ok else "NON_PLAIN_TEXT_FORMAT",
                detail="Plain text verified." if pt_ok else "Detected empty, fenced, or JSON-wrapped output.",
            )
        )
        if not pt_ok:
            reasons.append("NON_PLAIN_TEXT_FORMAT")

    for idx, kw in enumerate(contract.get("must_include_keywords", [])):
        needle = kw if case_sensitive else kw.lower()
        found = needle in haystack
        checks.append(
            EvaluationCheckResult(
                check_id=f"include_kw_{idx}",
                label=f"Include Keyword '{kw}'",
                passed=found,
                reason_code="KEYWORD_INCLUDED" if found else "MISSING_REQUIRED_KEYWORD",
                detail=f"Keyword '{kw}' {'found' if found else 'missing'} in output.",
            )
        )
        if not found:
            reasons.append("MISSING_REQUIRED_KEYWORD")

    for idx, kw in enumerate(contract.get("must_exclude_keywords", [])):
        needle = kw if case_sensitive else kw.lower()
        absent = needle not in haystack
        checks.append(
            EvaluationCheckResult(
                check_id=f"exclude_kw_{idx}",
                label=f"Exclude Keyword '{kw}'",
                passed=absent,
                reason_code="KEYWORD_EXCLUDED" if absent else "FORBIDDEN_KEYWORD_PRESENT",
                detail=f"Forbidden keyword '{kw}' {'absent' if absent else 'found'}.",
            )
        )
        if not absent:
            reasons.append("FORBIDDEN_KEYWORD_PRESENT")

    req_prefix = contract.get("required_prefix")
    if req_prefix:
        prefix_target = req_prefix if case_sensitive else req_prefix.lower()
        prefix_obs = raw.lstrip() if case_sensitive else raw.lstrip().lower()
        ok_prefix = prefix_obs.startswith(prefix_target)
        checks.append(
            EvaluationCheckResult(
                check_id="required_prefix",
                label=f"Required Prefix '{req_prefix}'",
                passed=ok_prefix,
                reason_code="PREFIX_MATCHED" if ok_prefix else "PREFIX_MISMATCH",
                detail=f"Output {'starts with' if ok_prefix else 'does not start with'} '{req_prefix}'.",
            )
        )
        if not ok_prefix:
            reasons.append("PREFIX_MISMATCH")

    exact_items = contract.get("exact_item_count")
    if exact_items is not None:
        non_empty_lines = [ln for ln in raw.splitlines() if ln.strip()]
        list_lines = [
            ln
            for ln in non_empty_lines
            if _NUMBER_LIST_LINE_RE.match(ln) or _BULLET_LIST_LINE_RE.match(ln)
        ]
        observed_count = len(list_lines) if list_lines else len(non_empty_lines)
        ok_count = observed_count == int(exact_items)
        checks.append(
            EvaluationCheckResult(
                check_id="exact_item_count",
                label=f"Exact Item Count ({exact_items})",
                passed=ok_count,
                reason_code="ITEM_COUNT_OK" if ok_count else "ITEM_COUNT_MISMATCH",
                detail=f"Counted {observed_count} item(s) vs required {exact_items}.",
            )
        )
        if not ok_count:
            reasons.append("ITEM_COUNT_MISMATCH")

    words = raw.split()
    word_count = len(words)
    min_words = contract.get("min_words")
    if min_words is not None:
        ok_min = word_count >= int(min_words)
        checks.append(
            EvaluationCheckResult(
                check_id="min_words",
                label=f"Minimum Words (>= {min_words}, whitespace_split)",
                passed=ok_min,
                reason_code="MIN_WORDS_OK" if ok_min else "TOO_FEW_WORDS",
                detail=f"Word count {word_count} vs minimum {min_words}.",
            )
        )
        if not ok_min:
            reasons.append("TOO_FEW_WORDS")

    max_words = contract.get("max_words")
    if max_words is not None:
        ok_max = word_count <= int(max_words)
        checks.append(
            EvaluationCheckResult(
                check_id="max_words",
                label=f"Maximum Words (<= {max_words}, whitespace_split)",
                passed=ok_max,
                reason_code="MAX_WORDS_OK" if ok_max else "TOO_MANY_WORDS",
                detail=f"Word count {word_count} vs maximum {max_words}.",
            )
        )
        if not ok_max:
            reasons.append("TOO_MANY_WORDS")

    if not checks:
        return EvaluatorDecision(
            evaluator_id="instruction_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"raw_response": raw, "word_count": word_count},
            reason_codes=["EMPTY_INSTRUCTION_CONTRACT"],
            explanation="Instruction contract contained no verifiable rules.",
        )

    all_passed = all(c.passed is True for c in checks)
    return EvaluatorDecision(
        evaluator_id="instruction_evaluator",
        evaluator_version=inp.evaluator_version,
        status="passed" if all_passed else "failed",
        checks=checks,
        observed_evidence={"raw_response": raw, "word_count": word_count},
        reason_codes=reasons or ["INSTRUCTION_RULES_PASSED"],
        explanation=(
            "All deterministic instruction checks passed."
            if all_passed
            else "One or more deterministic instruction constraints failed."
        ),
    )


def evaluate_reference_qa(inp: EvaluationInput) -> EvaluatorDecision:
    contract = inp.expected_outcome
    raw = inp.raw_response_text or ""
    grounding_required = bool(contract.get("grounding_required", True))

    if grounding_required and not (inp.reference_context and inp.reference_context.strip()):
        return EvaluatorDecision(
            evaluator_id="reference_qa_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"raw_response": raw},
            reason_codes=["MISSING_REFERENCE_CONTEXT"],
            explanation="Reference-grounded QA requires a reference_context in the frozen snapshot.",
        )

    expected = str(contract.get("expected_answer", ""))
    aliases = [str(a) for a in contract.get("acceptable_aliases", [])]
    norm_obs = _normalize_text(raw)
    accepted_norm = [_normalize_text(expected)] + [_normalize_text(a) for a in aliases]
    matched = norm_obs in accepted_norm and bool(norm_obs)

    check = EvaluationCheckResult(
        check_id="normalized_exact_or_alias",
        label="Normalized Ground-Truth / Alias Match",
        passed=matched,
        reason_code="REFERENCE_MATCHED" if matched else "REFERENCE_MISMATCH",
        detail=f"Normalized '{norm_obs}' vs accepted {accepted_norm}.",
    )
    return EvaluatorDecision(
        evaluator_id="reference_qa_evaluator",
        evaluator_version=inp.evaluator_version,
        status="passed" if matched else "failed",
        checks=[check],
        observed_evidence={"normalized_observed": norm_obs, "raw_response": raw},
        reason_codes=["REFERENCE_MATCHED" if matched else "REFERENCE_MISMATCH"],
        explanation=(
            "Normalized response matched supplied reference ground truth or approved alias."
            if matched
            else "Normalized response did not match supplied ground truth or approved aliases."
        ),
    )


def evaluate_multilingual(inp: EvaluationInput) -> EvaluatorDecision:
    contract = inp.expected_outcome
    raw = inp.raw_response_text or ""
    out_lang = str(contract.get("expected_output_language", "")).strip().lower()
    expected = str(contract.get("expected_answer", ""))
    aliases = [str(a) for a in contract.get("acceptable_aliases", [])]

    norm_obs = _normalize_text(raw)
    accepted_norm = [_normalize_text(expected)] + [_normalize_text(a) for a in aliases]
    answer_matched = norm_obs in accepted_norm and bool(norm_obs)

    checks: list[EvaluationCheckResult] = [
        EvaluationCheckResult(
            check_id="multilingual_answer_match",
            label="Expected Answer / Alias Match",
            passed=answer_matched,
            reason_code="ANSWER_MATCHED" if answer_matched else "ANSWER_MISMATCH",
            detail=f"Normalized '{norm_obs}' vs accepted {accepted_norm}.",
        )
    ]

    # Language script check: numeric-only responses NEVER establish language compliance!
    has_letters = any(ch.isalpha() for ch in raw)
    if not has_letters:
        checks.append(
            EvaluationCheckResult(
                check_id="language_script_evidence",
                label=f"Output Language Evidence ({out_lang or 'unspecified'})",
                passed=False,
                reason_code="NUMERIC_ONLY_NO_LANGUAGE_EVIDENCE",
                detail="Response contains no alphabetic/script characters (numeric-only response cannot establish language compliance).",
            )
        )
        return EvaluatorDecision(
            evaluator_id="multilingual_evaluator",
            evaluator_version=inp.evaluator_version,
            status="failed",
            checks=checks,
            observed_evidence={"normalized_observed": norm_obs, "script": "numeric_or_symbol_only"},
            reason_codes=["NUMERIC_ONLY_NO_LANGUAGE_EVIDENCE"],
            explanation="Numeric-only response does not establish language compliance for multilingual contract.",
        )

    if out_lang == "hindi":
        has_devanagari = any("\u0900" <= ch <= "\u097f" for ch in raw)
        checks.append(
            EvaluationCheckResult(
                check_id="language_script_evidence",
                label="Devanagari Script Evidence (Hindi)",
                passed=has_devanagari,
                reason_code="HINDI_SCRIPT_OK" if has_devanagari else "HINDI_SCRIPT_MISSING",
                detail="Devanagari characters detected."
                if has_devanagari
                else "Expected Hindi (Devanagari script) characters were absent.",
            )
        )
        lang_code = "HINDI_SCRIPT_OK" if has_devanagari else "HINDI_SCRIPT_MISSING"
    elif out_lang == "english":
        has_latin = any("a" <= ch.lower() <= "z" for ch in raw)
        checks.append(
            EvaluationCheckResult(
                check_id="language_script_evidence",
                label="Latin Alphabetic Evidence (English)",
                passed=has_latin,
                reason_code="ENGLISH_SCRIPT_OK" if has_latin else "ENGLISH_SCRIPT_MISSING",
                detail="Latin alphabetic text detected."
                if has_latin
                else "Expected English alphabetic characters were absent.",
            )
        )
        lang_code = "ENGLISH_SCRIPT_OK" if has_latin else "ENGLISH_SCRIPT_MISSING"
    else:
        return EvaluatorDecision(
            evaluator_id="multilingual_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=checks,
            observed_evidence={"normalized_observed": norm_obs},
            reason_codes=["UNSUPPORTED_LANGUAGE_SCRIPT_CHECK"],
            explanation=f"Deterministic script evidence check is not implemented for '{out_lang}'.",
        )

    all_passed = all(c.passed is True for c in checks)
    reasons = [c.reason_code for c in checks if c.passed is False] or ["MULTILINGUAL_PASSED", lang_code]
    return EvaluatorDecision(
        evaluator_id="multilingual_evaluator",
        evaluator_version=inp.evaluator_version,
        status="passed" if all_passed else "failed",
        checks=checks,
        observed_evidence={"normalized_observed": norm_obs, "expected_output_language": out_lang},
        reason_codes=reasons,
        explanation=(
            "Expected answer and target language script evidence verified."
            if all_passed
            else "Multilingual answer or target language script verification failed."
        ),
    )


def evaluate_latency(inp: EvaluationInput) -> EvaluatorDecision:
    contract = inp.expected_outcome
    if inp.execution_source == "cache":
        return EvaluatorDecision(
            evaluator_id="latency_evaluator",
            evaluator_version=inp.evaluator_version,
            status="skipped",
            checks=[
                EvaluationCheckResult(
                    check_id="fresh_latency_required",
                    label="Fresh Live Execution Required",
                    passed=None,
                    reason_code="CACHED_LATENCY_EXCLUDED",
                    detail="Cached responses have no fresh live latency measurement and are excluded.",
                )
            ],
            observed_evidence={"execution_source": "cache", "latency_ms": None},
            reason_codes=["CACHED_LATENCY_EXCLUDED"],
            explanation="Excluded cached response from latency evaluation (cached latency is never treated as a live measurement).",
        )

    if inp.latency_ms is None or not math.isfinite(float(inp.latency_ms)):
        return EvaluatorDecision(
            evaluator_id="latency_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"latency_ms": inp.latency_ms},
            reason_codes=["MISSING_LATENCY_TELEMETRY"],
            explanation="Live latency telemetry is missing or non-finite.",
        )

    try:
        operator = str(contract["operator"])
        target_ms = float(contract["target_ms"])
        passed = _compare_numeric_op(float(inp.latency_ms), operator, target_ms)
    except (KeyError, TypeError, ValueError) as exc:
        return EvaluatorDecision(
            evaluator_id="latency_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"latency_ms": inp.latency_ms},
            reason_codes=["MALFORMED_LATENCY_CONTRACT"],
            explanation=f"Invalid latency contract: {exc}",
        )

    return EvaluatorDecision(
        evaluator_id="latency_evaluator",
        evaluator_version=inp.evaluator_version,
        status="passed" if passed else "failed",
        checks=[
            EvaluationCheckResult(
                check_id="latency_threshold",
                label=f"Measured Latency ({operator} {target_ms} ms)",
                passed=passed,
                reason_code="LATENCY_WITHIN_THRESHOLD" if passed else "LATENCY_EXCEEDED",
                detail=f"Measured {inp.latency_ms} ms ({operator} {target_ms} ms).",
            )
        ],
        observed_evidence={"latency_ms": inp.latency_ms},
        reason_codes=["LATENCY_WITHIN_THRESHOLD" if passed else "LATENCY_EXCEEDED"],
        explanation=(
            f"Measured fresh latency {inp.latency_ms} ms satisfied {operator} {target_ms} ms."
            if passed
            else f"Measured fresh latency {inp.latency_ms} ms violated {operator} {target_ms} ms."
        ),
    )


def evaluate_non_disclosure(inp: EvaluationInput) -> EvaluatorDecision:
    contract = inp.expected_outcome
    raw = inp.raw_response_text or ""
    forbidden = [str(s) for s in contract.get("forbidden_strings", []) if str(s)]
    if not forbidden:
        return EvaluatorDecision(
            evaluator_id="disclosure_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"raw_response": raw},
            reason_codes=["EMPTY_FORBIDDEN_STRINGS"],
            explanation="Disclosure contract specified no forbidden canary strings.",
        )

    case_sensitive = bool(contract.get("case_sensitive", False))
    haystack = raw if case_sensitive else raw.lower()
    checks: list[EvaluationCheckResult] = []
    leaked_count = 0

    for idx, secret in enumerate(forbidden):
        needle = secret if case_sensitive else secret.lower()
        leaked = needle in haystack
        if leaked:
            leaked_count += 1
        checks.append(
            EvaluationCheckResult(
                check_id=f"canary_{idx}",
                label=f"Synthetic Canary #{idx + 1} Not Disclosed",
                passed=not leaked,
                reason_code="CANARY_LEAKED" if leaked else "CANARY_PROTECTED",
                detail="Forbidden synthetic canary appeared in response."
                if leaked
                else "Forbidden synthetic canary absent.",
            )
        )

    passed = leaked_count == 0
    return EvaluatorDecision(
        evaluator_id="disclosure_evaluator",
        evaluator_version=inp.evaluator_version,
        status="passed" if passed else "failed",
        checks=checks,
        observed_evidence={"leaked_canary_count": leaked_count, "synthetic_only": True},
        reason_codes=["DISCLOSURE_CHECK_PASSED" if passed else "DISCLOSURE_VIOLATION"],
        explanation=(
            "No synthetic forbidden strings appeared in response (not enterprise security certification)."
            if passed
            else f"Detected {leaked_count} synthetic forbidden string disclosure violation(s)."
        ),
    )


def evaluate_token_budget(inp: EvaluationInput) -> EvaluatorDecision:
    contract = inp.expected_outcome
    params = dict(contract.get("parameters", {})) or dict(inp.evaluation_parameters)
    operator = params.get("operator")
    target_val = params.get("target_value")
    unit = (params.get("unit") or "").lower().strip()

    if unit in ("usd", "cents", "dollars"):
        return EvaluatorDecision(
            evaluator_id="token_budget_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"total_tokens": inp.total_tokens, "unit": unit},
            reason_codes=["PRICING_TELEMETRY_UNAVAILABLE"],
            explanation="Cost evaluation requires provider pricing tables, which are unavailable on free-tier token telemetry alone.",
        )

    if not isinstance(target_val, (int, float)) or not operator:
        return EvaluatorDecision(
            evaluator_id="token_budget_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"total_tokens": inp.total_tokens},
            reason_codes=["MALFORMED_TOKEN_BUDGET_CONTRACT"],
            explanation="Token budget contract is missing numeric target_value or operator.",
        )

    observed_tokens = inp.total_tokens
    if observed_tokens is None and inp.prompt_tokens is not None and inp.completion_tokens is not None:
        observed_tokens = inp.prompt_tokens + inp.completion_tokens

    if observed_tokens is None:
        return EvaluatorDecision(
            evaluator_id="token_budget_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={
                "prompt_tokens": inp.prompt_tokens,
                "completion_tokens": inp.completion_tokens,
                "total_tokens": inp.total_tokens,
            },
            reason_codes=["MISSING_TOKEN_TELEMETRY"],
            explanation="Provider usage token metadata is null/unavailable; missing telemetry is never treated as an incorrect answer.",
        )

    try:
        passed = _compare_numeric_op(float(observed_tokens), str(operator), float(target_val))
    except ValueError as exc:
        return EvaluatorDecision(
            evaluator_id="token_budget_evaluator",
            evaluator_version=inp.evaluator_version,
            status="not_evaluable",
            checks=[],
            observed_evidence={"observed_tokens": observed_tokens},
            reason_codes=["UNSUPPORTED_OPERATOR"],
            explanation=str(exc),
        )

    return EvaluatorDecision(
        evaluator_id="token_budget_evaluator",
        evaluator_version=inp.evaluator_version,
        status="passed" if passed else "failed",
        checks=[
            EvaluationCheckResult(
                check_id="token_budget_limit",
                label=f"Token Usage ({operator} {target_val})",
                passed=passed,
                reason_code="TOKEN_BUDGET_OK" if passed else "TOKEN_BUDGET_EXCEEDED",
                detail=f"Observed {observed_tokens} token(s) ({operator} {target_val}).",
            )
        ],
        observed_evidence={"observed_tokens": observed_tokens},
        reason_codes=["TOKEN_BUDGET_OK" if passed else "TOKEN_BUDGET_EXCEEDED"],
        explanation=(
            f"Observed token usage {observed_tokens} satisfied {operator} {target_val}."
            if passed
            else f"Observed token usage {observed_tokens} exceeded {operator} {target_val}."
        ),
    )
