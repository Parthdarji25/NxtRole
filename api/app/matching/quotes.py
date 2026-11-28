"""Checks that a quote the AI gives really is in the job posting (FR-065, E-09).

Only differences that do not change the words are ignored: capitals, spacing, kinds of dash
and quotation mark.
"""

import re

from app.profile.extract import normalise

# A quote shorter than this proves nothing.
SHORTEST_QUOTE = 8
# The names we give the posting's fields when sending it; they are not words of the post.
OUR_LABEL = re.compile(r"^\s*(?:title|company|place|pay|posted)\s*:\s*", re.IGNORECASE)


def without_label(quote: str) -> str:
    return OUR_LABEL.sub("", quote).strip()


def in_posting(quote: str, posting: str) -> bool:
    """`posting` is the job's words already normalised (see `posting_words`)."""
    found = normalise(quote).strip(" \"'.,;:")
    return len(found) >= SHORTEST_QUOTE and found in posting


def posting_words(*parts: str | None) -> str:
    return normalise("\n".join(part for part in parts if part))
