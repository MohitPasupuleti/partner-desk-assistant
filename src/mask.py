"""Local privacy masking for text sent to external model calls."""

import re
import unicodedata
from datetime import datetime
from typing import Iterable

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

# A date can look like a phone number. Keep it only if it is a real calendar
# date and the surrounding label doesn't identify a protected number.
def is_date(match):
    prefix = match.string[:match.start()]
    if re.search(r"\b(?:phone|mobile|tel|fax|contact|account|a/c|utr|ref|reference|txn|bank|payment ref)"
                 r"\s*(?:no\.?|number|#)?\s*[:=-]?\s*$", prefix, re.I):
        return False
    dates = re.split(r"\s+-\s+", match.group())
    return len(dates) <= 2 and all(calendar_date(value) for value in dates)


def calendar_date(value):
    if not re.fullmatch(r"(?:\d{4}([-/])\d{2}\1\d{2}|\d{2}([-/])\d{2}\2\d{4})", value):
        return False
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%m-%d-%Y"):
        try:
            datetime.strptime(value.replace("/", "-"), fmt)
            return True
        except ValueError:
            pass
    return False


# Detect bank codes such as HDFC0001234.
BANK_CODE_RE = re.compile(
    r"\b[A-Z]{4}0[A-Z0-9]{6}\b",
    re.IGNORECASE,
)

# The ledger uses 12-digit references and 14-digit beneficiary accounts.
# A prefixed reference needs a digit so "payment within" stays intact.
PAYMENT_REF_RE = re.compile(
    r"\b(?:\d{12}|(?:PAYMENT|PAY|UTR|TXN|REF)[-:/ ]?\s*(?=[A-Z0-9]*\d)[A-Z0-9]{6,})\b",
    re.IGNORECASE,
)
BANK_ACCOUNT_RE = re.compile(r"\b\d{14}\b")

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
    "ENTERED_BY",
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


# The name model takes these contract words and clause numbers for people.
# The whole match must be on this list, so a name next to one is still masked.
CONTRACT_TERM_RE = re.compile(
    r"(?:\d{1,3}\s+)?\d{1,2}(?:\.\d{1,2})+|"
    r"(?:\d+(?:\.\d+)*\s+)?(?:supplier|manufacturer|distributor|reseller|franchisor|franchisee|licensor|"
    r"licensee|lessor|lessee|contractor|transporter|shipper|charterer|sponsor|customer|seller|buyer|term|party [a-d])"
    r"s?(?:['’]s?)?(?:\.\s*\d{1,2}\.?)?",
    re.IGNORECASE,
)


# ============================================================
# 5. OPTIONAL LOCAL ALIASES
# ============================================================

# The caller can supply reviewed aliases locally. Never put client names in source.
KNOWN_PRIVATE_ALIASES = {}


def normalise_for_lookup(value):
    # Keep the original position of every character we search. Spaces can
    # collapse and a single Unicode character can expand into several.
    chars, positions = [], []
    for i, original in enumerate(value):
        if original in "\u200b\u200c\u200d":
            continue
        for char in unicodedata.normalize("NFKC", original).casefold():
            if char.isspace() or char == "_":
                if not chars or chars[-1] == " ":
                    continue
                char = " "
            chars.append(char)
            positions.append(i)
    return "".join(chars).rstrip(), positions


def find_known_value_spans(text):
    if not KNOWN_PRIVATE_ALIASES:
        return []
    normal, positions = normalise_for_lookup(text)
    spans = []
    for alias, label in KNOWN_PRIVATE_ALIASES.items():
        value, _ = normalise_for_lookup(alias)
        if value:
            for hit in re.finditer(r"(?<!\w)" + re.escape(value) + r"(?!\w)", normal):
                spans.append((positions[hit.start()], positions[hit.end() - 1] + 1, label))
    return spans


# ============================================================
# 6. REPLACE DETECTED TEXT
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
# 7. DETECT PERSONAL INFORMATION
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
        # Page and clause numbers are shorter than any phone number.
        if not is_date(match) and len(re.findall(r"\d", match.group())) >= 7:
            spans.append((match.start(), match.end(), "PHONE"))

    # Find phone numbers written as spoken digits.
    for match in PHONE_WORDS_RE.finditer(text):
        start, end = match.span(1)
        spans.append((start, end, "PHONE"))

    # Find person names using the local spaCy model.
    doc = _NLP(text)
    for entity in doc.ents:
        if entity.label_ == "PERSON" and not CONTRACT_TERM_RE.fullmatch(entity.text):
            spans.append((entity.start_char, entity.end_char, "PERSON"))

    return spans


# ============================================================
# 8. DETECT FINANCIAL INFORMATION IN FREE TEXT
# ============================================================

def detect_financial_spans(text: str) -> list[tuple[int, int, str]]:
    """Find bank codes, payment references and contextual account numbers."""

    spans = []

    for match in BANK_ACCOUNT_RE.finditer(text):
        spans.append((match.start(), match.end(), "BANK_ACCOUNT"))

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
# 9. RESOLVE OVERLAPPING DETECTIONS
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

    # Cover the whole overlap. Dropping a partial match could expose its tail.
    resolved = []
    for start, end, label in sorted(spans):
        if resolved and start < resolved[-1][1]:
            left, right, previous = resolved.pop()
            start, end = left, max(right, end)
            label = max((previous, label), key=lambda kind: priority.get(kind, 0))
        resolved.append((start, end, label))
    return resolved


# ============================================================
# 10. MAIN FREE-TEXT MASKING FUNCTION
# ============================================================

def mask_text(text: str) -> str:
    """Return a masked copy of text without changing the original."""

    # Reject invalid or empty input first.
    validate_text(text)

    # Invisible separators can split an email or number. Only change the working copy.
    text = re.sub(r"[\u200b-\u200d]", "", text)
    if not text.strip():
        raise ValueError("No visible text to mask")
    spans = detect_spans(text)

    # Detect financial information.
    spans.extend(detect_financial_spans(text))

    # Resolve overlapping detections.
    spans = resolve_spans(spans)

    # Return the masked copy.
    return replace_spans(text, spans)


# ============================================================
# 11. MASK STRUCTURED REGISTER AND LEDGER FIELDS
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

    # Notes can repeat a phone number or email from another column.
    for field in ("REMARKS", "NARRATION"):
        value = masked.get(field)
        if value is not None and str(value).strip():
            masked[field] = mask_text(value)

    for field in ("PARTY_A", "PARTY_B", "PARTY"):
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
# 12. VALIDATE INPUT BEFORE MASKING
# ============================================================

def validate_text(text: str) -> None:
    """Reject invalid input before attempting privacy masking."""

    if not isinstance(text, str):
        raise TypeError("Text must be a string")

    if not text.strip():
        raise ValueError("Empty text cannot be approved for external use")