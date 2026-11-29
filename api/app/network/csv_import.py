"""Reading LinkedIn's "Connections.csv" (FR-171, FR-172).

The export starts with a few lines of notes, may be UTF-8 or UTF-16 with a byte-order
mark, and its column names have changed over time. Email addresses are read past and never
kept. A row that cannot be used is skipped and counted.
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime

from app.core.errors import AppError

MAX_BYTES = 2 * 1024 * 1024
MOST_ROWS = 30_000
# Notes come before the header; the header is never further down than this.
HEADER_WITHIN = 20
SHORT = 200
COLUMNS = {
    "first": ("first name", "firstname", "given name"),
    "last": ("last name", "lastname", "surname", "family name"),
    "full": ("name", "full name"),
    "url": ("url", "profile url", "linkedin url", "public profile url"),
    "company": ("company", "company name", "organization", "organisation"),
    "title": ("position", "title", "job title", "headline"),
    "connected": ("connected on", "connected date", "date connected"),
}
DATES = ("%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%b-%y", "%b %d, %Y")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PROFILE = re.compile(r"https://(?:[a-z]{2,3}\.)?linkedin\.com/[^\s]+", re.IGNORECASE)


@dataclass(frozen=True)
class Person:
    first_name: str
    full_name: str
    company: str
    title: str
    connected_on: date | None
    profile_url: str


@dataclass(frozen=True)
class Read:
    people: list[Person]
    skipped: int
    duplicates: int


def _bad(message: str) -> AppError:
    return AppError("bad_csv", message, 422)


def decode(raw: bytes) -> str:
    if not raw:
        raise _bad("That file is empty.")
    if len(raw) > MAX_BYTES:
        raise AppError("file_too_large", "That file is over 2 MB.", 413)
    if raw.startswith((b"PK\x03\x04", b"%PDF")):
        raise _bad("That is not a CSV file. Unzip LinkedIn's export and choose Connections.csv.")
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        return raw.decode(encoding)
    except UnicodeDecodeError:
        try:
            return raw.decode("cp1252")
        except UnicodeDecodeError:
            raise _bad("The file could not be read. Export it again from LinkedIn.") from None


def _header(rows: list[list[str]]) -> tuple[int, dict[str, int]]:
    for number, row in enumerate(rows[:HEADER_WITHIN]):
        names = [cell.strip().casefold() for cell in row]
        found = {
            field: names.index(alias)
            for field, aliases in COLUMNS.items()
            for alias in aliases
            if alias in names
        }
        if ("first" in found or "full" in found) and "company" in found:
            return number, found
    raise _bad(
        "This does not look like LinkedIn's Connections.csv: it needs name and company columns."
    )


def _clean(value: str) -> str:
    """One line, without any email address someone typed into a name or title."""
    return " ".join(EMAIL.sub(" ", value).split())[:SHORT]


def _date(value: str) -> date | None:
    for pattern in DATES:
        try:
            return datetime.strptime(value.strip(), pattern).date()
        except ValueError:
            continue
    return None


def read(raw: bytes) -> Read:
    text = decode(raw)
    first_line = text.split("\n", 1)[0]
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    if "\t" in first_line:
        delimiter = "\t"
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    except csv.Error:
        raise _bad("The file could not be read as CSV.") from None
    start, columns = _header(rows)
    body = rows[start + 1 :]
    if len(body) > MOST_ROWS:
        raise _bad(f"The file has more than {MOST_ROWS:,} rows.")
    people: dict[tuple[str, str], Person] = {}
    skipped = duplicates = 0

    def cell(row: list[str], field: str) -> str:
        place = columns.get(field)
        return row[place] if place is not None and place < len(row) else ""

    for row in body:
        if not any(value.strip() for value in row):
            continue
        first, last = _clean(cell(row, "first")), _clean(cell(row, "last"))
        full = _clean(f"{first} {last}") or _clean(cell(row, "full"))
        if not full:
            skipped += 1
            continue
        link = PROFILE.fullmatch(cell(row, "url").strip())
        person = Person(
            first_name=first or full.split()[0],
            full_name=full,
            company=_clean(cell(row, "company")),
            title=_clean(cell(row, "title")),
            connected_on=_date(cell(row, "connected")),
            profile_url=link.group(0)[:500] if link else "",
        )
        key = (person.profile_url.casefold() or full.casefold(), person.company.casefold())
        if key in people:
            duplicates += 1
            continue
        people[key] = person
    if not people:
        raise _bad("No person could be read from the file.")
    return Read(list(people.values()), skipped, duplicates)
