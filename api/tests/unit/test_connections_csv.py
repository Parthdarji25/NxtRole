"""Reading LinkedIn's Connections.csv in its many forms (E-42). Made-up people."""

from datetime import date

import pytest

from app.core.errors import AppError
from app.network import csv_import
from app.network.csv_import import read

HEADER = "First Name,Last Name,URL,Email Address,Company,Position,Connected On\r\n"
ROW = "Test,Person,https://in.linkedin.com/in/x,x@example.com,Acme,Engineer,5 Feb 2025\r\n"


@pytest.mark.parametrize(
    "raw",
    [
        (HEADER + ROW).encode(),
        b"\xef\xbb\xbf" + (HEADER + ROW).encode(),
        (HEADER + ROW).encode("utf-16"),
        ("Notes:\r\nSome words.\r\n\r\n" + HEADER + ROW).encode(),
        (HEADER + ROW).replace(",", ";").encode(),
        (HEADER + ROW).replace(",", "\t").encode(),
        (
            b"Given Name,Surname,Profile URL,Organization,Title,Connected Date\n"
            b"Test,Person,https://www.linkedin.com/in/x,Acme,Engineer,2025-02-05\n"
        ),
    ],
)
def test_contacts_csv_variants(raw: bytes) -> None:
    found = read(raw)

    [person] = found.people
    assert (person.full_name, person.company, person.title) == (
        "Test Person",
        "Acme",
        "Engineer",
    )
    assert person.connected_on == date(2025, 2, 5)
    assert person.profile_url.endswith("linkedin.com/in/x")
    assert "@" not in str(person)


def test_bad_rows_are_skipped_and_counted() -> None:
    raw = (
        HEADER
        + ROW
        + ROW
        + ",,,,Nameless,,\r\n"
        + "\r\n"
        + "Odd,Link,javascript:alert(1),,Other,,not a date\r\n"
        + "Mail,mail@example.com,,,Third,,\r\n"
    ).encode()

    found = read(raw)

    assert (len(found.people), found.skipped, found.duplicates) == (3, 1, 1)
    odd = next(p for p in found.people if p.first_name == "Odd")
    assert (odd.profile_url, odd.connected_on) == ("", None)
    # An address typed into a name is dropped as well.
    assert not any("@" in p.full_name for p in found.people)


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (b"", "bad_csv"),
        (b"%PDF-1.7", "bad_csv"),
        (b"Name only\nTest\n", "bad_csv"),
        (HEADER.encode(), "bad_csv"),
        (b"x" * (csv_import.MAX_BYTES + 1), "file_too_large"),
    ],
)
def test_a_file_that_cannot_be_used_is_explained(raw: bytes, code: str) -> None:
    with pytest.raises(AppError) as refused:
        read(raw)

    assert refused.value.code == code


def test_a_huge_list_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(csv_import, "MOST_ROWS", 2)

    with pytest.raises(AppError, match="rows"):
        read((HEADER + ROW * 3).encode())
