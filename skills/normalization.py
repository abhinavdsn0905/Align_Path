"""Normalize surface phrases and resolve exact vocabulary aliases."""

import re
import unicodedata


def normalize_alias_key(value):
    """Create a comparison key while preserving meaningful skill punctuation."""
    value = unicodedata.normalize("NFKC", value).casefold().strip()
    value = re.sub(r"\s+", " ", value)
    # Treat spacing around common technical punctuation as equivalent:
    # for example, "C #" and "C#" share one vocabulary key.
    return re.sub(r"\s*([+#./])\s*", r"\1", value)


def resolve_skill(surface_text, vocabulary):
    """Return the unique vocabulary alias for an exact surface phrase, if any."""
    key = normalize_alias_key(surface_text)
    for alias in vocabulary.aliases:
        if alias.normalized == key:
            return alias
    return None
