"""Secret scrubbing utilities ensuring provider credentials never leak."""

import re

_TOKEN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[A-Za-z0-9_-]{12,}"),
    re.compile(r"sk-or-v1-[A-Za-z0-9_-]{12,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._-]{10,}", re.IGNORECASE),
    re.compile(r"(x-goog-api-key['\":=\s]+)[A-Za-z0-9._-]{10,}", re.IGNORECASE),
    re.compile(r"([?&]key=)[^&\s]+", re.IGNORECASE),
)


def redact_secrets(text: str, explicit_secrets: list[str | None] | None = None) -> str:
    """Scrub exact configured API keys and recognizable credential patterns."""
    if not text:
        return text
    sanitized = text
    for secret in explicit_secrets or ():
        if secret and len(secret.strip()) >= 6:
            sanitized = sanitized.replace(secret.strip(), "[REDACTED]")
    for pattern in _TOKEN_PATTERNS:
        if pattern.groups:
            sanitized = pattern.sub(r"\1[REDACTED]", sanitized)
        else:
            sanitized = pattern.sub("[REDACTED]", sanitized)
    return sanitized
