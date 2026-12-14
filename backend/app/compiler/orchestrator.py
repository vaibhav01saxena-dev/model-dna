"""Deterministic rule-based MindCompiler orchestrator."""

from app.compiler.base import CompilationOutput, CompilerContext
from app.compiler.extractor import extract_specification
from app.compiler.normalizer import normalize_text
from app.compiler.segmenter import MAX_REQUIREMENT_SEGMENTS, segment_requirements
from app.compiler.validator import validate_specification_set
from app.exceptions import AppError
from app.schemas.compiler import CompiledSpecification


class DeterministicRuleCompiler:
    """Rule-based MindCompiler translating natural-language text into measurable specs."""

    engine_name = "deterministic_rule_compiler_v1"

    def compile(self, raw_text: str, context: CompilerContext) -> CompilationOutput:
        normalized = normalize_text(raw_text)
        if not normalized:
            raise AppError(
                code="EMPTY_REQUIREMENTS",
                message="Requirements text cannot be empty after normalization.",
                status_code=422,
            )

        segments = segment_requirements(normalized)
        if not segments:
            raise AppError(
                code="EMPTY_REQUIREMENTS",
                message="No requirement statements could be segmented from input.",
                status_code=422,
            )

        if len(segments) > MAX_REQUIREMENT_SEGMENTS:
            raise AppError(
                code="TOO_MANY_REQUIREMENTS",
                message=(
                    f"Input contains {len(segments)} requirement statements; "
                    f"maximum allowed per compilation is {MAX_REQUIREMENT_SEGMENTS}."
                ),
                status_code=422,
            )

        extracted: list[CompiledSpecification] = []
        for segment in segments:
            spec, _ = extract_specification(segment, context)
            extracted.append(spec)

        (
            validated_specs,
            ambiguities,
            conflicts,
            summary,
            blocking_reasons,
            _,
        ) = validate_specification_set(
            extracted,
            preserve_approved=False,
            has_ground_truth_dataset=context.has_ground_truth_dataset,
            has_multilingual_dataset=context.has_multilingual_dataset,
        )

        return CompilationOutput(
            compiler_engine=self.engine_name,
            normalized_input=normalized,
            specifications=validated_specs,
            ambiguities=ambiguities,
            conflicts=conflicts,
            summary=summary,
            blocking_reasons=blocking_reasons,
        )
