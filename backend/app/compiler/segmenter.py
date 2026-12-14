"""Requirement segmentation with source span tracking and compound-clause splitting."""

import re
from dataclasses import dataclass

MAX_REQUIREMENT_SEGMENTS = 50

_BULLET_PREFIX_RE = re.compile(r"^(?:[-*\u2022]+|\d+[.)])\s+")
_SENTENCE_SPLIT_RE = re.compile(
    r"(?<!\be\.g)(?<!\bi\.e)(?<!\betc)(?<!\bvs)(?<!\bdr)(?<!\d)[.!?]+(?=\s+|$)"
)
_CLAUSE_SUBJECT_SPLIT_RE = re.compile(
    r"\s*(?:;\s*|,\s*(?:and|but)\s+(?=(?:the\s+)?(?:model|system|assistant|ai|llm|output|outputs|response|responses|answer|answers|accuracy|latency|cost|token|tokens|it|privacy|data)\b)|"
    r"\s+\b(?:and|but)\b\s+(?=(?:the\s+)?(?:model|system|assistant|ai|llm|output|outputs|response|responses|answer|answers|accuracy|latency|cost|token|tokens)\s+(?:must|should|shall|will|needs|cannot|can't|may|is|are)\b))",
    re.IGNORECASE,
)
_BETWEEN_RANGE_RE = re.compile(r"\bbetween\s+[^,.;]+\s+and\s+", re.IGNORECASE)
_DUAL_BOUND_SPLIT_RE = re.compile(
    r"\s+\b(?:and|but)\b\s+(?=(?:at\s+least|at\s+most|no\s+more\s+than|no\s+less\s+than|less\s+than|greater\s+than|more\s+than|minimum|maximum|min\b|max\b|under|below|above|within|<=|>=|<|>))",
    re.IGNORECASE,
)
_DUAL_EXCLUSIVITY_SPLIT_RE = re.compile(
    r"\s+\b(?:and|but)\b\s+(?=(?:exclusively|only|solely|strictly)\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RequirementSegment:
    """Segmented requirement text paired with character offsets in raw input."""

    text: str
    start_char: int
    end_char: int


def _strip_bullet(line: str) -> tuple[str, int]:
    match = _BULLET_PREFIX_RE.match(line)
    if match:
        return line[match.end() :].strip(), match.end()
    return line.strip(), 0


def _split_compound_clauses(sentence: str) -> list[str]:
    """Split compound requirement clauses while preserving ranges like 'between X and Y'."""
    if not sentence:
        return []

    clauses = [
        part.strip(" ,;")
        for part in _CLAUSE_SUBJECT_SPLIT_RE.split(sentence)
        if part and part.strip(" ,;")
    ]

    refined: list[str] = []
    for clause in clauses:
        if _BETWEEN_RANGE_RE.search(clause):
            refined.append(clause)
            continue

        # Split dual bounds on the same subject (e.g., "Accuracy must be at least 95% and at most 80%")
        bound_parts = _DUAL_BOUND_SPLIT_RE.split(clause)
        if len(bound_parts) > 1:
            subject_prefix = _extract_subject_prefix(bound_parts[0])
            refined.append(bound_parts[0].strip())
            for tail in bound_parts[1:]:
                tail_clean = tail.strip()
                if subject_prefix and not _starts_with_subject(tail_clean):
                    refined.append(f"{subject_prefix} {tail_clean}")
                else:
                    refined.append(tail_clean)
            continue

        # Split dual exclusivity clauses (e.g., "Output must exclusively be JSON and exclusively be plain text")
        excl_parts = _DUAL_EXCLUSIVITY_SPLIT_RE.split(clause)
        if len(excl_parts) > 1:
            subject_prefix = _extract_subject_prefix(excl_parts[0])
            refined.append(excl_parts[0].strip())
            for tail in excl_parts[1:]:
                tail_clean = tail.strip()
                if subject_prefix and not _starts_with_subject(tail_clean):
                    refined.append(f"{subject_prefix} {tail_clean}")
                else:
                    refined.append(tail_clean)
            continue

        refined.append(clause)

    return [item for item in refined if item]


def _extract_subject_prefix(first_clause: str) -> str:
    match = re.match(
        r"^(.+?\b(?:must|should|shall|needs\s+to|has\s+to))\b",
        first_clause,
        re.IGNORECASE,
    )
    if match:
        return match.group(1).strip()
    # Handle noun-phrase lead-ins like "Maximum response time of 2s" -> ""
    return ""


def _starts_with_subject(text: str) -> bool:
    return bool(
        re.match(
            r"^(?:the\s+)?(?:model|system|assistant|output|response|answer|accuracy|latency|it)\b",
            text,
            re.IGNORECASE,
        )
    )


def segment_requirements(raw_text: str) -> list[RequirementSegment]:
    """Segment raw multi-line requirements into traceable requirement segments."""
    segments: list[RequirementSegment] = []
    cursor = 0

    for line in raw_text.splitlines(keepends=True):
        line_start = cursor
        cursor += len(line)
        stripped_line = line.strip()
        if not stripped_line:
            continue

        leading_ws = len(line) - len(line.lstrip())
        body_no_bullet, bullet_offset = _strip_bullet(stripped_line)
        body_start_in_raw = line_start + leading_ws + bullet_offset

        # Split sentences inside this line
        raw_sentences = [
            s.strip() for s in _SENTENCE_SPLIT_RE.split(body_no_bullet) if s.strip()
        ]
        for sentence in raw_sentences:
            sent_idx = raw_text.find(sentence, body_start_in_raw)
            if sent_idx == -1:
                sent_idx = line_start + leading_ws
            clauses = _split_compound_clauses(sentence)
            if len(clauses) == 1:
                segments.append(
                    RequirementSegment(
                        text=clauses[0],
                        start_char=sent_idx,
                        end_char=min(len(raw_text), sent_idx + len(sentence)),
                    )
                )
            else:
                for clause in clauses:
                    clause_idx = raw_text.find(clause, sent_idx)
                    if clause_idx == -1:
                        segments.append(
                            RequirementSegment(
                                text=clause,
                                start_char=sent_idx,
                                end_char=min(len(raw_text), sent_idx + len(sentence)),
                            )
                        )
                    else:
                        segments.append(
                            RequirementSegment(
                                text=clause,
                                start_char=clause_idx,
                                end_char=min(len(raw_text), clause_idx + len(clause)),
                            )
                        )

    return segments
