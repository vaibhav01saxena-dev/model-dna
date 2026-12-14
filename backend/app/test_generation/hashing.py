"""Deterministic SHA-256 content and configuration hashing for reproducibility."""

import hashlib
import json
import re
from typing import Any


def _normalize_text_for_hash(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_case_content_hash(
    *,
    input_prompt: str,
    system_instructions: str | None,
    reference_context: str | None,
    expected_outcome: dict[str, Any],
    evaluation_method: str,
    evaluation_parameters: dict[str, Any] | None = None,
) -> str:
    """Compute a stable SHA-256 hash over semantic test-case identity fields.

    Identical prompts with differing reference contexts or expected outcomes
    always produce distinct hashes.
    """
    canonical = _canonical_json(
        {
            "input_prompt": _normalize_text_for_hash(input_prompt),
            "system_instructions": _normalize_text_for_hash(system_instructions),
            "reference_context": _normalize_text_for_hash(reference_context),
            "expected_outcome": expected_outcome,
            "evaluation_method": evaluation_method.strip(),
            "evaluation_parameters": evaluation_parameters or {},
        }
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_dataset_hash(records: list[dict[str, Any]]) -> str:
    """Compute a deterministic digest of normalized dataset records."""
    return hashlib.sha256(_canonical_json(records).encode("utf-8")).hexdigest()


def compute_generation_config_hash(
    *,
    compilation_id: str,
    specification_revision: int,
    specification_ids: list[str],
    dataset_ids: list[str],
    max_cases_per_spec: int,
    seed: int,
    generator_version: str,
) -> str:
    """Compute a deterministic hash identifying an exact generation configuration."""
    canonical = _canonical_json(
        {
            "compilation_id": compilation_id,
            "specification_revision": specification_revision,
            "specification_ids": sorted(specification_ids),
            "dataset_ids": sorted(dataset_ids),
            "max_cases_per_spec": max_cases_per_spec,
            "seed": seed,
            "generator_version": generator_version,
        }
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
