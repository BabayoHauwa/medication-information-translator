"""Regular-expression helpers: validate names, clean label text, find warning keywords."""

import re
from typing import Final
from .exceptions import InvalidDrugNameError

# Letters first, then letters/digits/space/hyphen/dot/slash, 2-50 chars in total.
# Quotes and other symbols are rejected, which also keeps the openFDA query safe.
DRUG_NAME_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z][A-Za-z0-9 .\-/]{1,49}$")

# Bare section titles that openFDA leaves at the start of label text,
# e.g. "1 INDICATIONS AND USAGE" or "Warnings". Titles that carry meaning
# ("Do not use", "Stop use and ask a doctor if") are deliberately kept.
HEADING_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*\s+)?"
    + r"(?:BOXED WARNING|INDICATIONS (?:AND|&) USAGE|PURPOSES?|USES?|"
    + r"WARNINGS(?: AND PRECAUTIONS)?|ADVERSE REACTIONS|DOSAGE (?:AND|&) ADMINISTRATION|"
    + r"DIRECTIONS)(?=[\s:.])[:.]?\s*",
    re.IGNORECASE,
)

# Cross-references such as "[see Warnings and Precautions (5.1)]" or "(5.1, 5.2)".
CROSS_REF_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\[\s*see [^\]]*\]|\(\s*see [^)]*\)", re.IGNORECASE
)
SECTION_NUMBER_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\(\s*\d+(?:\.\d+)*(?:\s*,\s*\d+(?:\.\d+)*)*\s*\)"
)
BULLET_PATTERN: Final[re.Pattern[str]] = re.compile(r"\s*[•●▪■]\s*")
WHITESPACE_PATTERN: Final[re.Pattern[str]] = re.compile(r"[ \t\r\f\v]+")

WARNING_KEYWORDS: Final[re.Pattern[str]] = re.compile(
    r"\b(boxed warning|do not use|do not take|stop use|avoid|overdose|"
    + r"allerg\w*|anaphylaxis|pregnan\w*|breast[ -]?feeding|"
    + r"liver|kidney|heart attack|stroke|bleeding|ulcer\w*|"
    + r"alcohol|drowsiness|dizziness|children|suicid\w*|death)\b",
    re.IGNORECASE,
)


def validate_drug_name(name: str | None) -> str:
    """Return a tidied drug name, or raise InvalidDrugNameError."""
    if name is None or not str(name).strip():
        raise InvalidDrugNameError("Please type a medication name.")
    cleaned = WHITESPACE_PATTERN.sub(" ", str(name)).strip()
    if not DRUG_NAME_PATTERN.match(cleaned):
        raise InvalidDrugNameError(
            f"'{cleaned}' doesn't look like a medication name. "
            + "Use letters, numbers, spaces or hyphens only (2-50 characters)."
        )
    return cleaned


def clean_text(text: str | None) -> str:
    """Strip headings, cross-references and messy spacing from FDA label text."""
    if not text:
        return ""
    cleaned = HEADING_PATTERN.sub("", text)
    cleaned = CROSS_REF_PATTERN.sub("", cleaned)
    cleaned = SECTION_NUMBER_PATTERN.sub("", cleaned)
    cleaned = BULLET_PATTERN.sub("\n- ", cleaned)
    cleaned = WHITESPACE_PATTERN.sub(" ", cleaned)
    cleaned = re.sub(r"\s+([.,;:])", r"\1", cleaned)
    cleaned = re.sub(r"\n\s*\n+", "\n", cleaned)
    return cleaned.strip()


def extract_warning_keywords(text: str | None) -> list[str]:
    """Return the distinct warning keywords found in the text, in order of appearance."""
    seen: list[str] = []
    for match in WARNING_KEYWORDS.finditer(text or ""):
        word = match.group(1).lower()
        if word not in seen:
            seen.append(word)
    return seen


def split_sentences(text: str | None) -> list[str]:
    """Split text into sentences (used by the offline simplifier)."""
    parts = re.split(r'(?<=[.!?])\s+(?=[A-Z0-9"(\-])', (text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def slugify(text: str | None) -> str:
    """'Tylenol Extra Strength' -> 'tylenol-extra-strength' (for file names)."""
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-") or "medication"