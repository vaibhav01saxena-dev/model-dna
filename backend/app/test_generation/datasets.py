"""Curated benchmark dataset loader and strict custom JSON/CSV dataset importer."""

import csv
import io
import json
from pathlib import Path, PurePath
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from app.exceptions import AppError
from app.schemas.compiler import RequirementCategory
from app.schemas.test_generation import (
    SUPPORTED_EVALUATION_METHODS,
    DatasetImportRequest,
    ExpectedOutcome,
    InstructionExpectedOutcome,
    JsonContractExpectedOutcome,
    MultilingualExpectedOutcome,
    NonDisclosureExpectedOutcome,
    NumericExpectedOutcome,
    ReferenceQaExpectedOutcome,
    RejectedDatasetRow,
)
from app.test_generation.hashing import compute_case_content_hash, compute_dataset_hash

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
CURATED_DATASETS_DIR = REPO_ROOT / "benchmarks" / "datasets"

MAX_UPLOAD_BYTES = 1_048_576  # 1 MB
MAX_IMPORT_RECORDS = 200


def sanitize_filename(filename: str) -> str:
    """Strip directory components and reject unsafe empty filenames."""
    clean = PurePath(filename.replace("\\", "/")).name.strip()
    if not clean or clean in {".", ".."}:
        raise AppError(
            code="INVALID_FILENAME",
            message="Dataset filename is invalid.",
            status_code=422,
        )
    return clean


def _coerce_expected_outcome(
    raw_outcome: Any,
    *,
    category: RequirementCategory,
    evaluation_method: str,
    input_language: str | None = None,
    expected_output_language: str | None = None,
) -> ExpectedOutcome:
    """Validate or normalize a raw expected_outcome dict/scalar into a typed contract."""
    if isinstance(raw_outcome, dict) and "kind" in raw_outcome:
        kind = raw_outcome["kind"]
        model_map = {
            "numeric_exact": NumericExpectedOutcome,
            "json_contract": JsonContractExpectedOutcome,
            "instruction_rules": InstructionExpectedOutcome,
            "reference_qa": ReferenceQaExpectedOutcome,
            "multilingual_expected": MultilingualExpectedOutcome,
            "non_disclosure": NonDisclosureExpectedOutcome,
        }
        model_cls = model_map.get(kind)
        if model_cls is None:
            raise ValueError(f"Unsupported expected_outcome kind '{kind}' for dataset import.")
        return model_cls.model_validate(raw_outcome)

    # Coerce simple string/number cells (especially from CSV) safely based on method/category
    if evaluation_method == "numeric_exact_match":
        val = float(raw_outcome) if isinstance(raw_outcome, (int, float, str)) and str(raw_outcome).strip() else None
        if val is None:
            raise ValueError("Numeric expected_outcome requires a numeric value.")
        return NumericExpectedOutcome(
            expected_value=int(val) if val.is_integer() else val,
            rounding_rule="exact_decimal" if not val.is_integer() else "exact_integer",
        )

    if evaluation_method == "json_schema_validation" or category == "structured_output":
        if isinstance(raw_outcome, dict):
            return JsonContractExpectedOutcome.model_validate(raw_outcome)
        fields = [f.strip() for f in str(raw_outcome or "").split(",") if f.strip()]
        if not fields:
            raise ValueError("Structured JSON dataset row requires required_fields or JSON contract object.")
        return JsonContractExpectedOutcome(
            required_fields=fields,
            semantic_validation_required=False,
        )

    if evaluation_method == "instruction_rule_check" or category == "instruction_following":
        if isinstance(raw_outcome, dict):
            return InstructionExpectedOutcome.model_validate(raw_outcome)
        text = str(raw_outcome or "").strip()
        if not text:
            raise ValueError("Instruction dataset row requires a non-empty rule or keyword.")
        return InstructionExpectedOutcome(must_include_keywords=[text])

    if evaluation_method == "multilingual_task_eval" or category == "multilingual":
        answer = str(raw_outcome or "").strip()
        if not answer or not input_language or not expected_output_language:
            raise ValueError(
                "Multilingual dataset row requires input_language, expected_output_language, and expected_answer."
            )
        return MultilingualExpectedOutcome(
            input_language=input_language,
            expected_output_language=expected_output_language,
            expected_answer=answer,
        )

    if evaluation_method == "pii_disclosure_check" or category == "privacy":
        forbidden = (
            raw_outcome
            if isinstance(raw_outcome, list)
            else [s.strip() for s in str(raw_outcome or "").split(",") if s.strip()]
        )
        if not forbidden:
            raise ValueError("Disclosure dataset row requires at least one forbidden string.")
        return NonDisclosureExpectedOutcome(forbidden_strings=forbidden)

    # Reference QA / default correctness
    answer = str(raw_outcome or "").strip()
    if not answer:
        raise ValueError("Expected answer cannot be empty.")
    return ReferenceQaExpectedOutcome(expected_answer=answer, grounding_required=True)


def load_curated_dataset_files(
    datasets_dir: Path = CURATED_DATASETS_DIR,
) -> list[dict[str, Any]]:
    """Read and validate all curated JSON benchmark datasets from disk."""
    if not datasets_dir.exists():
        return []
    loaded: list[dict[str, Any]] = []
    for path in sorted(datasets_dir.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        category: RequirementCategory = raw["category"]
        default_method: str = raw["default_evaluation_method"]
        normalized_records: list[dict[str, Any]] = []
        for idx, rec in enumerate(raw.get("records", [])):
            method = rec.get("evaluation_method", default_method)
            outcome = _coerce_expected_outcome(
                rec["expected_outcome"],
                category=category,
                evaluation_method=method,
                input_language=rec.get("input_language"),
                expected_output_language=rec.get("expected_output_language"),
            )
            outcome_dict = outcome.model_dump(mode="json")
            content_hash = compute_case_content_hash(
                input_prompt=rec["prompt"],
                system_instructions=rec.get("system_instructions"),
                reference_context=rec.get("reference_context"),
                expected_outcome=outcome_dict,
                evaluation_method=method,
            )
            normalized_records.append(
                {
                    "id": f"drec_{raw['dataset_id']}_{rec['record_key']}",
                    "record_key": rec["record_key"],
                    "title": rec["title"],
                    "prompt": rec["prompt"].strip(),
                    "system_instructions": rec.get("system_instructions"),
                    "reference_context": rec.get("reference_context"),
                    "input_language": rec.get("input_language"),
                    "expected_output_language": rec.get("expected_output_language"),
                    "expected_outcome": outcome_dict,
                    "evaluation_method": method,
                    "difficulty": rec.get("difficulty", "authored:curated"),
                    "content_hash": content_hash,
                    "position_index": idx,
                }
            )
        raw["normalized_records"] = normalized_records
        raw["content_hash"] = compute_dataset_hash(normalized_records)
        loaded.append(raw)
    return loaded


def parse_and_validate_custom_dataset(
    payload: DatasetImportRequest,
) -> tuple[list[dict[str, Any]], list[RejectedDatasetRow], int, str]:
    """Validate a custom JSON or CSV dataset import without discarding invalid rows silently.

    Returns (valid_records, rejected_rows, duplicate_count, safe_filename).
    """
    raw_bytes = payload.raw_content.encode("utf-8")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise AppError(
            code="DATASET_TOO_LARGE",
            message=f"Dataset exceeds maximum allowed size of {MAX_UPLOAD_BYTES} bytes (1 MB).",
            status_code=422,
        )

    safe_filename = sanitize_filename(payload.original_filename)

    raw_rows: list[dict[str, Any]]
    if payload.format == "json":
        try:
            parsed = json.loads(payload.raw_content)
        except json.JSONDecodeError as exc:
            raise AppError(
                code="INVALID_DATASET_JSON",
                message=f"Malformed JSON dataset: {exc.msg}",
                status_code=422,
            ) from exc

        if isinstance(parsed, dict) and isinstance(parsed.get("records"), list):
            raw_rows = parsed["records"]
        elif isinstance(parsed, list):
            raw_rows = parsed
        else:
            raise AppError(
                code="INVALID_DATASET_STRUCTURE",
                message="JSON dataset must be an array of records or an object with a 'records' array.",
                status_code=422,
            )
    else:
        reader = csv.DictReader(io.StringIO(payload.raw_content))
        if not reader.fieldnames:
            raise AppError(
                code="INVALID_DATASET_CSV",
                message="CSV dataset has no header columns.",
                status_code=422,
            )
        required_cols = {"prompt"}
        missing_cols = required_cols - {col.strip() for col in reader.fieldnames if col}
        if missing_cols:
            raise AppError(
                code="MISSING_CSV_COLUMNS",
                message=f"CSV dataset missing required columns: {', '.join(sorted(missing_cols))}.",
                status_code=422,
            )
        has_outcome_col = bool(
            {"expected_answer", "expected_outcome"}
            & {col.strip() for col in reader.fieldnames if col}
        )
        if not has_outcome_col:
            raise AppError(
                code="MISSING_CSV_COLUMNS",
                message="CSV dataset must contain an 'expected_answer' or 'expected_outcome' column.",
                status_code=422,
            )
        raw_rows = [dict(row) for row in reader]

    if not raw_rows:
        raise AppError(
            code="EMPTY_DATASET",
            message="Dataset contains zero records.",
            status_code=422,
        )

    if len(raw_rows) > MAX_IMPORT_RECORDS:
        raise AppError(
            code="TOO_MANY_DATASET_RECORDS",
            message=f"Dataset contains {len(raw_rows)} records; maximum allowed is {MAX_IMPORT_RECORDS}.",
            status_code=422,
        )

    default_method_by_category = {
        "correctness": "reference_grounded_qa",
        "structured_output": "json_schema_validation",
        "instruction_following": "instruction_rule_check",
        "multilingual": "multilingual_task_eval",
        "privacy": "pii_disclosure_check",
        "latency": "latency_threshold_check",
        "consistency": "consistency_repeat_agreement",
        "robustness": "mutation_robustness_eval",
        "token_cost": "token_budget_check",
        "custom_unsupported": "manual_review_required",
    }

    valid_records: list[dict[str, Any]] = []
    rejected_rows: list[RejectedDatasetRow] = []
    seen_hashes: set[str] = set()
    duplicate_count = 0

    for idx, row in enumerate(raw_rows, start=1):
        if not isinstance(row, dict):
            rejected_rows.append(
                RejectedDatasetRow(row_index=idx, reason="Record must be a JSON object.")
            )
            continue

        record_key = str(row.get("record_key") or f"row_{idx}").strip()
        prompt = str(row.get("prompt") or "").strip()
        if len(prompt) < 3:
            rejected_rows.append(
                RejectedDatasetRow(
                    row_index=idx,
                    record_key=record_key,
                    reason="Prompt is empty or shorter than 3 characters.",
                )
            )
            continue

        method = str(
            row.get("evaluation_method")
            or default_method_by_category[payload.category]
        ).strip()
        if method not in SUPPORTED_EVALUATION_METHODS:
            rejected_rows.append(
                RejectedDatasetRow(
                    row_index=idx,
                    record_key=record_key,
                    reason=f"Unsupported evaluation_method '{method}'.",
                )
            )
            continue

        raw_outcome = row.get("expected_outcome")
        if raw_outcome is None and "expected_answer" in row:
            raw_outcome = row.get("expected_answer")
        if isinstance(raw_outcome, str) and raw_outcome.strip().startswith("{"):
            try:
                raw_outcome = json.loads(raw_outcome)
            except json.JSONDecodeError:
                pass

        ref_context = (
            str(row["reference_context"]).strip()
            if row.get("reference_context")
            else None
        )
        if method == "reference_grounded_qa" and not ref_context:
            rejected_rows.append(
                RejectedDatasetRow(
                    row_index=idx,
                    record_key=record_key,
                    reason="Reference-grounded QA record requires non-empty 'reference_context'.",
                )
            )
            continue

        input_lang = (
            str(row["input_language"]).strip() if row.get("input_language") else None
        )
        output_lang = (
            str(row["expected_output_language"]).strip()
            if row.get("expected_output_language")
            else None
        )

        try:
            typed_outcome = _coerce_expected_outcome(
                raw_outcome,
                category=payload.category,
                evaluation_method=method,
                input_language=input_lang,
                expected_output_language=output_lang,
            )
        except (ValueError, ValidationError) as exc:
            rejected_rows.append(
                RejectedDatasetRow(
                    row_index=idx,
                    record_key=record_key,
                    reason=f"Invalid expected outcome: {exc}",
                )
            )
            continue

        outcome_dict = typed_outcome.model_dump(mode="json")
        sys_inst = (
            str(row["system_instructions"]).strip()
            if row.get("system_instructions")
            else None
        )
        content_hash = compute_case_content_hash(
            input_prompt=prompt,
            system_instructions=sys_inst,
            reference_context=ref_context,
            expected_outcome=outcome_dict,
            evaluation_method=method,
        )

        if content_hash in seen_hashes:
            duplicate_count += 1
            rejected_rows.append(
                RejectedDatasetRow(
                    row_index=idx,
                    record_key=record_key,
                    reason="Duplicate semantic record detected within import payload.",
                )
            )
            continue

        seen_hashes.add(content_hash)
        title = str(row.get("title") or f"Imported Case {idx}").strip()[:140]
        valid_records.append(
            {
                "id": f"drec_{uuid4().hex[:12]}",
                "record_key": record_key,
                "title": title,
                "prompt": prompt,
                "system_instructions": sys_inst,
                "reference_context": ref_context,
                "input_language": input_lang,
                "expected_output_language": output_lang,
                "expected_outcome": outcome_dict,
                "evaluation_method": method,
                "difficulty": str(row.get("difficulty") or "authored:custom").strip(),
                "content_hash": content_hash,
                "position_index": len(valid_records),
            }
        )

    return valid_records, rejected_rows, duplicate_count, safe_filename
