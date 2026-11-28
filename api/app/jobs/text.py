"""Turns a job description into safe plain text. No HTML is kept or ever shown (FR-049)."""

import re
import unicodedata
from html.parser import HTMLParser

MAX_CHARACTERS = 20_000

# Their contents are code or decoration, not words of the posting.
SKIPPED = frozenset(
    {"script", "style", "noscript", "template", "iframe", "object", "svg", "head", "select"}
)
# Each of these starts a new line.
BLOCKS = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    }
)


class _Words(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in SKIPPED:
            self.skipping += 1
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIPPED:
            self.skipping = max(0, self.skipping - 1)
        elif tag in BLOCKS and tag not in ("li", "br"):
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            self.parts.append(data)


def tidy(text: str) -> str:
    """One kind of space and line end, no control characters, at most one blank line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    kept = "".join(
        character
        if character == "\n"
        else " "
        if character == "\t" or unicodedata.category(character) == "Zs"
        else ""
        # Control and invisible formatting characters.
        if unicodedata.category(character) in ("Cc", "Cf", "Cs", "Co")
        else character
        for character in text
    )
    lines = [" ".join(line.split()) for line in kept.split("\n")]
    # A list mark left alone on its line belongs to the next line.
    joined = re.sub(r"(?m)^-\n+(?=\S)", "- ", "\n".join(lines))
    return re.sub(r"\n{3,}", "\n\n", joined).strip()


def html_to_text(html: str) -> str:
    parser = _Words()
    parser.feed(html)
    parser.close()
    return tidy("".join(parser.parts))


def capped(text: str, limit: int = MAX_CHARACTERS) -> str:
    """Cut between lines or words, so no word or character is broken (E-16)."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind("\n"), cut.rfind(" "))
    return cut[: end if end > limit // 2 else limit].rstrip()


def description(raw: str, *, is_html: bool) -> str:
    return capped(html_to_text(raw) if is_html else tidy(raw))
