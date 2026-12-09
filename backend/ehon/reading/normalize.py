"""Step 1 of reading generation: unify notation before any lookup."""

import re
import unicodedata

# NFKC turns "…" into "...", so runs of three or more dots are matched after it.
_ELLIPSIS = re.compile(r"(?:…|\.{3,}|・{3,})+")
# NFKC turns the full width tilde into "~"; the others survive it unchanged.
_WAVE = re.compile(r"[~〜∼]")


def normalize(text: str) -> str:
    """Apply NFKC, strip surrounding spaces, and unify ellipses and wave dashes."""
    text = unicodedata.normalize("NFKC", text).strip()
    text = _ELLIPSIS.sub("…", text)
    return _WAVE.sub("〜", text)
