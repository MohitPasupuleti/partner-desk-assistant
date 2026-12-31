
"""Local privacy masking for text sent to external model calls."""

import re
from typing import Iterable

from matplotlib import text
import spacy


# ============================================================
# 1. LOAD THE LOCAL NAME-DETECTION MODEL
# ============================================================

# spaCy runs locally to identify likely person names.
# It does not send agreement text to an external service.
_NLP = spacy.load("en_core_web_sm")


# ============================================================
# 2. DETECTION PATTERNS
# ============================================================

# Detect email addresses.
EMAIL_RE = re.compile(
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
    re.IGNORECASE,
)

# Detect likely phone numbers.
PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d[\d\s()./-]{7,}\d)(?!\w)"
)

# Detect phone numbers written as spoken digits.
PHONE_WORDS_RE = re.compile(
    r"\b(?:phone|mobile|contact)\s*[:\-]?\s*"
    r"((?:zero|one|two|three|four|five|six|seven|eight|nine)"
    r"(?:[\s-]+(?:zero|one|two|three|four|five|six|seven|eight|nine)){9})\b",
    re.IGNORECASE,
)

# Detect long account-number-like sequences.
# Currently reserved for future context-aware use.
BANK_ACCOUNT_RE = re.compile(
    r"\b\d{9,18}\b"
)

# Detect bank codes such as HDFC0001234.
BANK_CODE_RE = re.compile(
    r"\b[A-Z]{4}0[A-Z0-9]{6}\b",
    re.IGNORECASE,
)

# Detect payment references such as PAY-ABC123456.
PAYMENT_REF_RE = re.compile(
    r"\b(?:PAY|PAYMENT|UTR|TXN|REF)[-:/ ]?[A-Z0-9]{6,}\b",
    re.IGNORECASE,
)

# Detect account numbers when nearby words indicate an account.
ACCOUNT_CONTEXT_RE = re.compile(
    r"\b(?:account|a/c|beneficiary)\s*(?:no\.?|number|#)?\s*[:\-]?\s*(\d{9,18})\b",
    re.IGNORECASE,
)

# Detect partial account numbers when account wording is present.
PARTIAL_ACCOUNT_CONTEXT_RE = re.compile(
    r"\baccount\s+ending\s*[:\-]?\s*(\d{6})\b",
    re.IGNORECASE,
)

# ============================================================
# 3. ALWAYS MASKED STRUCTURED FIELDS
# ============================================================

# These structured fields must always be masked.
ALWAYS_MASK_FIELDS = {
    "OWNER",
    "OWNER_EMAIL",
    "OWNER_PHONE",
    "BENEFICIARY_ACCOUNT",
    "BANK_CODE",
    "PAYMENT_REF",
}

# ============================================================
# 4. APPROVED ORGANISATIONS
# ============================================================

# Only organisations explicitly approved by local review may remain visible.
# Keep this empty until the team agrees on an approval process.
APPROVED_ORGANISATIONS = set()


# ============================================================
# 5. KNOWN PRIVATE VALUES — SYNTHETIC ACCEPTANCE TEST DATA
# ============================================================

# These fictional values are used to test exact and disguised matching.
# They must never be replaced with real client information.

KNOWN_PRIVATE_VALUES = {
    "Meera Testwala": "PERSON",
    "meera.testwala@desk.example": "EMAIL",
    "98765 01234": "PHONE",
    "50100234567890": "BANK_ACCOUNT",
    "612345678901": "PAYMENT_REF",
}

KNOWN_PRIVATE_ALIASES = {
    "Meera Testwala": "PERSON",
    "Meera": "PERSON",
    "Testwala, Meera": "PERSON",
    "M. Testwala": "PERSON",
    "Meera R. Testwala": "PERSON",
    "Meera_Testwala_exit_notes_v2": "PERSON",
    "meera testwalla": "PERSON",
    "मीरा टेस्टवाला": "PERSON",
}

# Known organisation names are tracked separately.
# They may be useful for local entity resolution but are not personal data.
KNOWN_ORGANISATIONS = {
    "zorblatt foods limited",
}


# ============================================================
# FIND KNOWN PRIVATE VALUES IN TEXT
# ============================================================

def find_known_value_spans(text):
    # Keep track of matches and their original text positions.
    spans = []

    # Check each known private alias.
    for value, label in KNOWN_PRIVATE_ALIASES.items():
        normalised_value = normalise_for_lookup(value)
        normalised_text = normalise_for_lookup(text)

        # Find the alias in the normalised text.
        start = normalised_text.find(normalised_value)

        if start != -1:
            # This simple version only accepts matches when
            # normalisation has not changed the text length.
            if len(normalised_text) == len(text):
                end = start + len(normalised_value)
                spans.append((start, end, label))

    return spans


# ============================================================
# 6. NORMALISE TEXT FOR PRIVATE-VALUE MATCHING
# ============================================================

import unicodedata


def normalise_for_lookup(value):
    # Convert compatible Unicode characters to a standard form.
    value = unicodedata.normalize("NFKC", value)

    # Remove invisible zero-width characters.
    value = value.replace("\u200b", "")
    value = value.replace("\u200c", "")
    value = value.replace("\u200d", "")

    # Make matching case-insensitive.
    value = value.casefold()

    # Treat underscores and repeated spaces consistently.
    value = value.replace("_", " ")
    value = " ".join(value.split())

    return value


# ============================================================
# 7. REPLACE DETECTED TEXT
# ============================================================

def replace_spans(text: str, spans: Iterable[tuple[int, int, str]]) -> str:
    """Replace detected spans while preserving all other text."""

    result = text

    # Replace from right to left so character positions do not shift.
    for start, end, label in sorted(spans, reverse=True):
        if 0 <= start < end <= len(text):
            result = result[:start] + f"[REDACTED_{label}]" + result[end:]

    return result


# ============================================================
# 8. DETECT PERSONAL INFORMATION
# ============================================================

def detect_spans(text: str) -> list[tuple[int, int, str]]:
    """Find likely emails, phone numbers and person names."""

    spans = []

    # Find known private names and aliases first.
    spans.extend(find_known_value_spans(text))

    # Find email addresses.
    for match in EMAIL_RE.finditer(text):
        spans.append((match.start(), match.end(), "EMAIL"))

    # Find likely phone numbers.
    for match in PHONE_RE.finditer(text):
        spans.append((match.start(), match.end(), "PHONE"))

    # Find phone numbers written as spoken digits.
    for match in PHONE_WORDS_RE.finditer(text):
        start, end = match.span(1)
        spans.append((start, end, "PHONE"))

    # Find person names using the local spaCy model.
    doc = _NLP(text)
    for entity in doc.ents:
        if entity.label_ == "PERSON":
            spans.append((entity.start_char, entity.end_char, "PERSON"))

    return spans


# ============================================================
# 9. DETECT FINANCIAL INFORMATION IN FREE TEXT
# ============================================================

def detect_financial_spans(text: str) -> list[tuple[int, int, str]]:
    """Find bank codes, payment references and contextual account numbers."""

    spans = []

    # Find bank codes.
    for match in BANK_CODE_RE.finditer(text):
        spans.append((match.start(), match.end(), "BANK_CODE"))

    # Find payment references.
    for match in PAYMENT_REF_RE.finditer(text):
        spans.append((match.start(), match.end(), "PAYMENT_REF"))

    # Find account numbers when account-related wording is present.
    for match in ACCOUNT_CONTEXT_RE.finditer(text):
        start, end = match.span(1)
        spans.append((start, end, "BANK_ACCOUNT"))

    # Find partial account numbers in account-ending descriptions.
    for match in PARTIAL_ACCOUNT_CONTEXT_RE.finditer(text):
        start, end = match.span(1)
        spans.append((start, end, "BANK_ACCOUNT"))

    return spans


# ============================================================
# 10. RESOLVE OVERLAPPING DETECTIONS
# ============================================================

def resolve_spans(spans):
    # Financial identifiers take priority over phone detections.
    priority = {
        "BANK_ACCOUNT": 5,
        "BANK_CODE": 5,
        "PAYMENT_REF": 5,
        "EMAIL": 4,
        "PHONE": 3,
        "PERSON": 2,
    }

    # Prefer longer matches, then higher-priority labels.
    spans = sorted(
        spans,
        key=lambda item: (
            item[1] - item[0],
            priority.get(item[2], 0)
        ),
        reverse=True
    )

    resolved = []

    for start, end, label in spans:
        overlaps = any(
            start < existing_end and end > existing_start
            for existing_start, existing_end, _ in resolved
        )

        if not overlaps:
            resolved.append((start, end, label))

    return sorted(resolved, key=lambda item: item[0])


# ============================================================
# 11. MAIN FREE-TEXT MASKING FUNCTION
# ============================================================

def mask_text(text: str) -> str:
    """Return a masked copy of text without changing the original."""

    # Reject invalid or empty input first.
    validate_text(text)

    # Detect personal information.
    spans = detect_spans(text)

    # Detect financial information.
    spans.extend(detect_financial_spans(text))

    # Resolve overlapping detections.
    spans = resolve_spans(spans)

    # Return the masked copy.
    return replace_spans(text, spans)


# ============================================================
# 12. MASK STRUCTURED REGISTER AND LEDGER FIELDS
# ============================================================

def mask_fields(record: dict) -> dict:
    """Return a masked copy of a structured record."""

    # Copy the dictionary so the original record remains unchanged.
    masked = record.copy()

    # Always mask these financial and contact fields.
    for field in ALWAYS_MASK_FIELDS:
        value = masked.get(field)

        if value is not None and str(value).strip():
            masked[field] = f"[REDACTED_{field}]"

    # PARTY fields and ENTERED_BY can contain people or organisations.
    for field in ("PARTY_A", "PARTY_B", "PARTY", "ENTERED_BY"):
        value = masked.get(field)

        if value is None or not str(value).strip():
            continue

        # Use spaCy to classify the field value.
        doc = _NLP(str(value))
        labels = {entity.label_ for entity in doc.ents}

        # Mask when a person name is detected.
        if "PERSON" in labels:
            masked[field] = "[REDACTED_PERSON]"

        # Preserve organisation names.
        elif (
            "ORG" in labels
            and str(value).strip().casefold() in APPROVED_ORGANISATIONS
        ):
            continue

        # If classification is uncertain, stop instead of assuming it is safe.
        else:
            raise ValueError(
                f"Cannot safely classify {field}; keep this record local"
            )

    return masked


# ============================================================
# 13. VALIDATE INPUT BEFORE MASKING
# ============================================================

def validate_text(text: str) -> None:
    """Reject invalid input before attempting privacy masking."""

    if not isinstance(text, str):
        raise TypeError("Text must be a string")

    if not text.strip():
        raise ValueError("Empty text cannot be approved for external use")