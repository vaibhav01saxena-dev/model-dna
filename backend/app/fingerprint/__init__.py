"""Behavioral DNA fingerprinting and failure analysis engine (Prompt 08)."""

from app.fingerprint.analyzer import METHODOLOGY_VERSION, analyze_evaluation_records
from app.fingerprint.consistency import compute_repeat_consistency
from app.fingerprint.failures import build_failure_analysis, classify_failure_category
from app.fingerprint.metrics import (
    compute_latency_stats,
    compute_matched_pair_breakdown,
    compute_token_stats,
    is_confounded_mutation,
)

__all__ = [
    "METHODOLOGY_VERSION",
    "analyze_evaluation_records",
    "build_failure_analysis",
    "classify_failure_category",
    "compute_latency_stats",
    "compute_matched_pair_breakdown",
    "compute_repeat_consistency",
    "compute_token_stats",
    "is_confounded_mutation",
]
