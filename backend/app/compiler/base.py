"""Extensible compiler protocol and context types for MindCompiler."""

from dataclasses import dataclass
from typing import Protocol

from app.schemas.compiler import (
    AmbiguityItem,
    CompiledSpecification,
    CompileSummary,
    ConflictItem,
)


@dataclass(frozen=True)
class CompilerContext:
    """Non-secret compilation context supplied alongside requirement text."""

    experiment_id: str
    compilation_id: str
    has_ground_truth_dataset: bool = False
    has_multilingual_dataset: bool = False


@dataclass
class CompilationOutput:
    """Structured result produced by any RequirementCompiler implementation."""

    compiler_engine: str
    normalized_input: str
    specifications: list[CompiledSpecification]
    ambiguities: list[AmbiguityItem]
    conflicts: list[ConflictItem]
    summary: CompileSummary
    blocking_reasons: list[str]


class RequirementCompiler(Protocol):
    """Interface allowing future optional LLM-assisted compilers to plug in safely.

    Implementations must return schema-validated CompiledSpecification records
    for human review without silently fabricating thresholds or executing tests.
    """

    engine_name: str

    def compile(self, raw_text: str, context: CompilerContext) -> CompilationOutput:
        """Compile natural-language requirements into structured specifications."""
        ...
