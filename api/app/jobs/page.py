"""Reads the details of a job from a careers page: the `JobPosting` data most such pages
carry for search engines (schema.org), or failing that the page's title and description.
The page is untrusted: only text comes out."""

import html
import json
from html.parser import HTMLParser
from typing import Any

from app.jobs import text

MOST_BLOCKS = 20


class _Parts(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.data: list[str] = []
        self.title = ""
        self.meta: dict[str, str] = {}
        self._inside: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag == "script" and values.get("type", "").lower() == "application/ld+json":
            if len(self.data) < MOST_BLOCKS:
                self.data.append("")
                self._inside = "data"
        elif tag == "title":
            self._inside = "title"
        elif tag == "meta":
            name = (values.get("property") or values.get("name") or "").lower()
            if name:
                self.meta.setdefault(name, values.get("content", ""))

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "title"):
            self._inside = None

    def handle_data(self, data: str) -> None:
        if self._inside == "data":
            self.data[-1] += data
        elif self._inside == "title":
            self.title += data


def _find_posting(node: Any, depth: int = 0) -> dict[str, Any] | None:
    if depth > 6:
        return None
    if isinstance(node, list):
        return next((found for item in node if (found := _find_posting(item, depth + 1))), None)
    if not isinstance(node, dict):
        return None
    kind = node.get("@type")
    if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
        return node
    return _find_posting(node.get("@graph"), depth + 1)


def _words(value: Any) -> str:
    return " ".join(text.tidy(html.unescape(value)).split()) if isinstance(value, str) else ""


def _named(value: Any) -> str:
    if isinstance(value, list):
        value = value[0] if value else None
    return _words(value.get("name") if isinstance(value, dict) else value)


def _places(posting: dict[str, Any]) -> str:
    found = posting.get("jobLocation")
    places = found if isinstance(found, list) else [found]
    names = []
    for place in places:
        address = place.get("address") if isinstance(place, dict) else None
        if isinstance(address, dict):
            parts = [_named(address.get(key)) for key in ("addressLocality", "addressCountry")]
            names.append(", ".join(part for part in parts if part))
    if str(posting.get("jobLocationType", "")).upper() == "TELECOMMUTE":
        names.append("Remote")
    return "; ".join(dict.fromkeys(name for name in names if name))


def _pay(posting: dict[str, Any]) -> str:
    salary = posting.get("baseSalary")
    if not isinstance(salary, dict):
        return ""
    value = salary.get("value")
    if not isinstance(value, dict):
        return ""
    amounts = [
        amount
        for amount in (value.get("minValue"), value.get("maxValue"), value.get("value"))
        if isinstance(amount, int | float)
    ]
    currency = _words(salary.get("currency"))
    if not amounts or not currency:
        return ""
    shown = " - ".join(f"{amount:,.0f}" for amount in dict.fromkeys(amounts))
    unit = _words(value.get("unitText")).lower()
    per = {"year": " per year", "month": " per month"}.get(unit, f" ({unit})" if unit else "")
    return f"{currency} {shown}{per}"


def read(page: str) -> dict[str, str]:
    """The fields of the "add a job" form that the page states. Missing ones are empty."""
    parts = _Parts()
    parts.feed(page)
    parts.close()
    posting = None
    for block in parts.data:
        try:
            posting = _find_posting(json.loads(block))
        except (ValueError, RecursionError):
            continue
        if posting:
            break
    posting = posting or {}
    description = posting.get("description")
    return {
        "title": _words(posting.get("title")) or _words(parts.meta.get("og:title") or parts.title),
        "company": _named(posting.get("hiringOrganization"))
        or _words(parts.meta.get("og:site_name")),
        "location": _places(posting),
        "pay": _pay(posting),
        "experience": "",
        "description": text.description(html.unescape(description), is_html=True)
        if isinstance(description, str)
        else text.capped(
            text.tidy(parts.meta.get("og:description") or parts.meta.get("description") or "")
        ),
    }
