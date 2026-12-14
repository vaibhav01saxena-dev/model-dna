"""Deterministic text normalization helpers."""

import re

SMART_CHAR_MAP = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2264": "<=",
        "\u2265": ">=",
        "\u00a0": " ",
    }
)


def normalize_text(raw_text: str) -> str:
    """Normalize line endings, smart punctuation, and redundant horizontal spaces."""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.translate(SMART_CHAR_MAP)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(lines).strip()


def normalize_for_matching(segment: str) -> str:
    """Lowercase and normalize spacing for deterministic pattern matching."""
    cleaned = segment.translate(SMART_CHAR_MAP)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()
    return cleaned
