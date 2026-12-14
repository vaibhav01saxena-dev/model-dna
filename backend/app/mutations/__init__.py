"""Controlled Prompt Mutation Engine (Prompt 04)."""

from app.mutations.operators import OPERATOR_VERSION, OperatorSkip, apply_mutation_operator
from app.mutations.orchestrator import (
    compute_mutation_config_hash,
    generate_mutations_for_suite,
)
from app.mutations.protection import extract_protected_tokens, validate_mutation_integrity

__all__ = [
    "OPERATOR_VERSION",
    "OperatorSkip",
    "apply_mutation_operator",
    "compute_mutation_config_hash",
    "extract_protected_tokens",
    "generate_mutations_for_suite",
    "validate_mutation_integrity",
]
