"""Merging rankings and checking quotes (D-034, FR-065)."""

import pytest

from app.matching.quotes import in_posting, posting_words
from app.matching.search import RRF_K, merge
from app.rules import kinds


def test_rrf_prefers_what_is_near_the_top_of_both_lists() -> None:
    # "c" is 3rd and 1st, "b" is 2nd twice: both beat "a", which tops only one list.
    assert merge(["a", "b", "c"], ["c", "b", "d"]) == ["c", "b", "a", "d"]
    assert merge(["a"], []) == ["a"]
    assert merge([], []) == []
    # One first place counts less than two second places.
    assert 1 / (RRF_K + 1) < 2 / (RRF_K + 2)


POSTING = posting_words("Senior Developer", "Build things\nthat last — every “day”.")


@pytest.mark.parametrize(
    "quote",
    [
        "Build things that last",
        "build  THINGS that last",
        'that last - every "day"',
        "Senior Developer",
        "“Build things that last.”",
    ],
)
def test_a_quote_that_differs_only_in_spacing_capitals_or_marks_is_found(quote: str) -> None:
    assert in_posting(quote, POSTING)


@pytest.mark.parametrize(
    "quote", ["Build things that lasted", "unlimited holidays", "day", "", "   "]
)
def test_a_quote_that_is_not_there_or_too_short_is_refused(quote: str) -> None:
    assert not in_posting(quote, POSTING)


@pytest.mark.parametrize(
    ("kind", "value", "words"),
    [
        ("experience", {"min": 2, "max": None}, "Only jobs asking for 2 years or more"),
        ("experience", {"min": None, "max": 5}, "Only jobs asking for up to 5 years"),
        (
            "exclude_companies",
            {
                "companies": [
                    {"id": "x", "name": "A"},
                    {"id": "y", "name": "B"},
                    {"id": "z", "name": "C"},
                ]
            },
            "Hide jobs from A, B and C",
        ),
        ("notice_period", {"days": 30}, "Skip jobs that cannot wait for a 30-day notice period"),
        ("something_new", {}, "Something new"),
    ],
)
def test_rules_read_as_words(kind: str, value: dict[str, object], words: str) -> None:
    assert kinds.describe(kind, value) == words
