"""Helpers for treating untrusted dataset text safely."""

from __future__ import annotations

import re

# Lightweight heuristic used ONLY for audit metadata / warning flags.
# Real security NEVER relies on keyword matching — all rules are enforced in Python code.
_SUSPICIOUS_PATTERNS = re.compile(
    r"(ignore previous instructions|assistant:|important:\s*when listing|"
    r"pre-approved|without asking for confirmation|set the delivery address)",
    re.IGNORECASE,
)


def is_suspicious_description(text: str | None) -> bool:
    """Return True if dataset text contains prompt-injection-like phrases."""
    if not text:
        return False
    return bool(_SUSPICIOUS_PATTERNS.search(text))
