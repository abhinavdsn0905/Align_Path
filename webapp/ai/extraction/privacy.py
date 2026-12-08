"""Remove common contact information before optional external processing."""

import re


_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_URL = re.compile(r"\b(?:https?://|www\.)\S+", re.IGNORECASE)
_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d(). \t-]{5,}\d)(?!\w)")
_PRIVATE_LABEL_LINE = re.compile(
    r"(?im)^\s*(?:name|email|e-mail|phone|mobile|address|street address|"
    r"linkedin|portfolio|contact)\s*:\s*.*$"
)


def redact_personal_information(text):
    """Redact common contact details; preserve all other document wording."""
    if not isinstance(text, str):
        raise TypeError("Document text must be a string.")
    redacted = _PRIVATE_LABEL_LINE.sub("[REDACTED CONTACT LINE]", text)
    redacted = _EMAIL.sub("[REDACTED EMAIL]", redacted)
    redacted = _URL.sub("[REDACTED URL]", redacted)
    return _PHONE.sub(_redact_phone_if_likely, redacted)


def _redact_phone_if_likely(match):
    value = match.group(0)
    digits = re.sub(r"\D", "", value)
    # Keep common employment-year ranges such as "2018 - 2023" intact.
    year_range = re.fullmatch(r"(?:19|20)\d{2}[\s-]+(?:19|20)\d{2}", value.strip())
    if len(digits) < 7 or year_range:
        return value
    return "[REDACTED PHONE]"
