
"""Quote verification for Decision 8.

Checks that every quotation is present in its cited agreement.
Comparison ignores case, punctuation and whitespace differences.
"""

import re
from typing import Any


MIN_QUOTE_WORDS = 5
MAX_QUOTE_WORDS = 120


def normalize_words(text: str) -> list[str]:
    """Normalize text into comparable words."""
    if not isinstance(text, str):
        return []

    return re.findall(r"\b\w+\b", text.casefold())


def verify_quote(
    quote: str,
    source_text: str,
    cited_file: str,
    expected_file: str,
) -> dict[str, Any]:
    """Verify quote length, file reference and exact source wording."""

    if not all(
        isinstance(value, str) and value.strip()
        for value in (quote, source_text, cited_file, expected_file)
    ):
        return {
            "valid": False,
            "reason": "missing_verification_data",
        }

    quote_words = normalize_words(quote)
    source_words = normalize_words(source_text)

    if not MIN_QUOTE_WORDS <= len(quote_words) <= MAX_QUOTE_WORDS:
        return {
            "valid": False,
            "reason": "invalid_quote_length",
        }

    if cited_file != expected_file:
        return {
            "valid": False,
            "reason": "wrong_cited_file",
        }

    quote_length = len(quote_words)

    found = any(
        source_words[i:i + quote_length] == quote_words
        for i in range(len(source_words) - quote_length + 1)
    )

    if not found:
        return {
            "valid": False,
            "reason": "quote_not_found",
        }

    return {
        "valid": True,
        "reason": "quote_verified",
    }
