"""How NxtRole recognises the same company, the same title and the same job."""

import hashlib
import re
import unicodedata

# Legal endings, which do not tell companies apart. Words such as "Technologies" or "India"
# are kept: they can be what makes two companies different.
COMPANY_ENDINGS = re.compile(
    r"(?:\s+(?:private|pvt|limited|ltd|llp|llc|inc|incorporated|corporation|gmbh|plc))+$"
)


def _plain(text: str, keep: str = "") -> str:
    folded = unicodedata.normalize("NFKC", text).casefold()
    kept = "".join(
        character if character.isalnum() or character in keep else " " for character in folded
    )
    return " ".join(kept.split())


def company_key(name: str) -> str:
    """ "Acme Pvt. Ltd." and "ACME" are one company."""
    # The first word is never an ending, so the key is never empty.
    return COMPANY_ENDINGS.sub("", _plain(name))


def title_key(title: str) -> str:
    # "C++" and "C#" must stay different from "C"; ".NET" keeps its dot.
    return _plain(title, keep="+#.").replace(" . ", " ").strip(" .")


def _hash(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def fingerprint(company: str, title: str, city: str | None, remote_type: str) -> str:
    """The same company, title and place: the same job, wherever it was found (FR-044)."""
    where = city.casefold() if city else ("remote" if remote_type == "remote" else "")
    return _hash(company_key(company), title_key(title), where)


def content_hash(*parts: str | None) -> str:
    """Changes when anything the owner would see changes."""
    return _hash(*(part or "" for part in parts))
