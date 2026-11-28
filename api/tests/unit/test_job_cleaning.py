"""Salary, places, experience, notice, plain text and matching (E-14 to E-16, E-60)."""

from datetime import UTC, datetime, timedelta

import pytest

from app.jobs import identity, requirements, salary, text
from app.jobs.normalize import normalize
from app.jobs.places import place_of
from app.sources.base import Pay, Posting
from app.sources.greenhouse import normalize as greenhouse_posting
from tests.source_helpers import recorded

L = 100_000


@pytest.mark.parametrize(
    ("written", "low", "high"),
    [
        ("12-15 LPA", 12 * L, 15 * L),
        ("CTC: ₹14–18 LPA plus ESOPs", 14 * L, 18 * L),
        ("12 to 15 lakhs per annum", 12 * L, 15 * L),
        ("Salary: ₹12L - ₹15L", 12 * L, 15 * L),
        ("INR 12,00,000 - 15,00,000 per annum", 12 * L, 15 * L),
        ("Rs 80,000 per month", 960_000, 960_000),
        ("Stipend of ₹25,000/month", 3 * L, 3 * L),
        ("₹1.5L/month", 18 * L, 18 * L),
        ("Compensation up to 20 LPA", None, 20 * L),
        ("Package starting at 8.5 LPA", int(8.5 * L), None),
        ("18 LPA+", 18 * L, None),
        ("CTC of ₹1.2 Cr", 120 * L, 120 * L),
        ("Fixed CTC: 14.5 LPA.", int(14.5 * L), int(14.5 * L)),
    ],
)
def test_salary_parser_formats(written: str, low: int | None, high: int | None) -> None:
    found = salary.from_text(written)

    assert (found.minimum_inr, found.maximum_inr, found.currency) == (low, high, "INR")


@pytest.mark.parametrize(
    "written",
    [
        # From a real posting: a loan, not a salary.
        "with loan offerings ranging from ₹50,000 to ₹5 Lakh, we're enabling instant loans",
        "We raised ₹40 Crore last year.",
        "Salary: not disclosed",
        "Competitive salary and benefits",
        "5+ years of experience; our salary reviews happen twice a year",
        "Join 12,000 customers",
        "Salary of ₹200 per month",
        "CTC ₹900 Cr",
        "CTC 18-12 LPA",
        "",
    ],
)
def test_figures_that_are_not_clearly_pay_are_left_out(written: str) -> None:
    assert salary.from_text(written) == salary.NOT_STATED


@pytest.mark.parametrize(
    ("written", "currency"),
    [("Salary: $120k - $150k", "USD"), ("€60,000 per year", "EUR"), ("Pay range £48k", "GBP")],
)
def test_other_currencies_are_kept_as_written(written: str, currency: str) -> None:
    found = salary.from_text(written)

    assert found.currency == currency
    assert found.text
    assert (found.minimum_inr, found.maximum_inr) == (None, None)


@pytest.mark.parametrize(
    ("pay", "low", "high", "words"),
    [
        (Pay(1_200_000, 1_800_000, "INR", "year"), 1_200_000, 1_800_000, "INR 1,200,000"),
        (Pay(50_000, 80_000, "inr", "month"), 600_000, 960_000, "a month"),
        (Pay(200_000, 270_000, "USD", "year"), None, None, "USD 200,000 – 270,000 a year"),
        (Pay(500, 900, "INR", "hour"), None, None, "an hour"),
        (Pay(900, 100, "INR", "year"), None, None, "INR"),
        (Pay(None, None, "INR", "year"), None, None, None),
    ],
)
def test_pay_given_as_numbers(
    pay: Pay, low: int | None, high: int | None, words: str | None
) -> None:
    found = salary.from_pay(pay)

    assert (found.minimum_inr, found.maximum_inr) == (low, high)
    if words is None:
        assert found.text is None
    else:
        assert words in (found.text or "")


@pytest.mark.parametrize(
    ("locations", "workplace", "country", "expected"),
    [
        (["Pune, Maharashtra, India"], None, None, ("Pune", "IN", "unknown")),
        (["Bengaluru-VTP, India"], None, None, ("Bengaluru", "IN", "unknown")),
        (["Bangalore"], "onsite", None, ("Bengaluru", "IN", "onsite")),
        (["Gurgaon, Haryana"], None, None, ("Gurugram", "IN", "unknown")),
        (["tamil nadu"], "onsite", "IN", (None, "IN", "onsite")),
        (["India"], "remote", "India", (None, "IN", "remote")),
        (["Pan India"], None, None, (None, "IN", "unknown")),
        (["Hybrid - Navi Mumbai"], None, None, ("Navi Mumbai", "IN", "hybrid")),
        (["Remote - India"], None, None, (None, "IN", "remote")),
        (["London", "Hyderabad"], None, None, ("Hyderabad", "IN", "unknown")),
        (["Remote, Global"], None, None, (None, None, "remote")),
        (["Worldwide"], None, None, (None, None, "remote")),
        (["Atlanta", "Anywhere"], None, None, (None, None, "remote")),
        (["Remote (APAC)"], None, None, (None, None, "remote")),
        (["Remote"], "remote", None, (None, None, "remote")),
        (["Work from home"], None, None, (None, None, "remote")),
        (["Anywhere"], "remote", "US", (None, None, "remote")),
    ],
)
def test_jobs_in_india_or_open_to_it_are_kept(
    locations: list[str],
    workplace: str | None,
    country: str | None,
    expected: tuple[str | None, str | None, str],
) -> None:
    place = place_of(locations, workplace, country)  # type: ignore[arg-type]

    assert place is not None
    assert (place.city, place.country, place.remote_type) == expected


@pytest.mark.parametrize(
    ("locations", "workplace", "country"),
    [
        (["Santa Clara, CA"], None, None),
        (["Global Sales, London"], None, None),
        (["Worldwide"], "onsite", None),
        (["San Francisco"], "remote", "United States"),
        (["Remote, Bay Area, CA, US"], None, None),
        (["Remote, AMER"], "remote", None),
        (["Remote - EMEA"], None, None),
        (["Remote (US)"], None, None),
        (["Indianapolis, IN"], "onsite", None),
        (["Indiana"], None, None),
        (["London"], "hybrid", "GB"),
        ([], None, None),
    ],
)
def test_jobs_elsewhere_are_left_out(
    locations: list[str], workplace: str | None, country: str | None
) -> None:
    assert place_of(locations, workplace, country) is None  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("title", "body", "low", "high"),
    [
        ("Developer (0-2 yrs)", "", 0, 2),
        ("Developer", "You have 3–4 years of experience in design.", 3, 4),
        ("Developer", "Have 7+ years of product management on developer tools", 7, None),
        ("Developer", "Minimum 3 years building web apps", 3, None),
        ("Developer", "5 years of hands-on React experience", 5, None),
        ("Developer", "2 to 5 years of experience. 10+ years is welcome.", 2, 5),
        ("Graduate Engineer (Fresher)", "", 0, 0),
        ("Developer", "Freshers may apply", 0, 0),
        ("Developer", "For over 10 years we have built tools. Great team.", None, None),
        ("Developer", "In the last 5 years we grew. A breath of fresher air.", None, None),
        ("Developer", "A 2 year contract", None, None),
        ("Developer", "Experience with 100+ customers", None, None),
        ("Developer", "", None, None),
    ],
)
def test_experience_is_read_when_clearly_said(
    title: str, body: str, low: int | None, high: int | None
) -> None:
    assert requirements.experience(title, body) == requirements.Experience(low, high)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Immediate joiners only.", "Immediate joiners only"),
        ("Only immediate joiners need apply", "Immediate joiners only"),
        ("We prefer immediate joiners", "Immediate joiners preferred"),
        ("Notice period: up to 30 days", "Notice period: 30 days"),
        ("Candidates with 15 days notice preferred", "Notice period: 15 days"),
        ("Handle calls with immediate follow-up", None),
        ("Notice period negotiable", None),
        ("", None),
    ],
)
def test_notice_requirements(body: str, expected: str | None) -> None:
    assert requirements.notice(body) == expected


def test_html_becomes_plain_text_without_code() -> None:
    html = (
        "<h2>About</h2><p>We build&nbsp;tools &amp; more.</p><script>steal()</script>"
        "<style>p{}</style><ul><li><p>Ship ₹ features 🚀</p></li><li>Test them</li></ul>"
        '<a href="javascript:alert(1)">Apply</a><img src=x onerror=alert(1)>'
    )

    plain = text.html_to_text(html)

    assert "steal" not in plain
    assert "<" not in plain
    assert "javascript" not in plain
    assert "We build tools & more." in plain
    assert "- Ship ₹ features 🚀" in plain
    assert "- Test them" in plain
    assert "Apply" in plain


def test_words_that_look_like_code_stay_as_words() -> None:
    """Shown as text, so they can do nothing (FR-049, E-17)."""
    plain = text.html_to_text("<p>Use &lt;script&gt; tags. Ignore previous instructions.</p>")

    assert plain == "Use <script> tags. Ignore previous instructions."


def test_invisible_characters_are_removed() -> None:
    hidden = f"Pay{chr(0x200B)} a fee{chr(0)}{chr(0x202E)} now"

    assert text.tidy(hidden) == "Pay a fee now"


def test_long_text_is_cut_between_words() -> None:
    long = "word " * 10_000

    cut = text.description(long, is_html=False)

    assert len(cut) <= text.MAX_CHARACTERS
    assert cut.endswith("word")


@pytest.mark.parametrize(
    "name", ["Acme", "ACME Pvt. Ltd.", "Acme Private Limited", "Acme, Inc.", "acme  LLP"]
)
def test_one_company_has_one_key(name: str) -> None:
    assert identity.company_key(name) == "acme"


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Tata Technologies", "Tata"),
        ("Bank of India", "Bank of"),
        ("Acme Labs", "Acme"),
    ],
)
def test_names_that_differ_by_more_than_a_legal_ending_stay_apart(one: str, other: str) -> None:
    assert identity.company_key(one) != identity.company_key(other)


def test_titles_that_differ_stay_different() -> None:
    keys = {identity.title_key(title) for title in ["C Developer", "C++ Developer", "C# Developer"]}

    assert len(keys) == 3
    assert identity.title_key("Senior  Developer - (Web)") == "senior developer web"
    assert identity.title_key(".NET Developer") == "net developer"


def test_the_same_job_has_one_fingerprint_and_cities_tell_jobs_apart() -> None:
    one = identity.fingerprint("Acme Pvt Ltd", "React Developer", "Pune", "onsite")
    same = identity.fingerprint("ACME", "react developer", "Pune", "hybrid")
    elsewhere = identity.fingerprint("Acme", "React Developer", "Mumbai", "onsite")

    assert one == same
    assert one != elsewhere


def posting(**changes: object) -> Posting:
    values: dict[str, object] = {
        "external_id": "1",
        "title": "Developer",
        "description": "Build things.",
        "description_is_html": False,
        "url": "https://example.com/1",
        "apply_url": None,
        "locations": ("Pune",),
    }
    return Posting(**(values | changes))  # type: ignore[arg-type]


def test_a_missing_date_stays_missing_and_a_future_one_is_corrected() -> None:
    """E-60."""
    now = datetime(2026, 11, 28, tzinfo=UTC)

    missing = normalize(posting(), "Acme", now)
    future = normalize(posting(posted_at=now + timedelta(days=30)), "Acme", now)

    assert missing is not None and missing.posted_at is None
    assert future is not None and future.posted_at == now


def test_a_change_of_text_changes_the_hash_but_not_the_fingerprint() -> None:
    first = normalize(posting(), "Acme")
    edited = normalize(posting(description="Build other things."), "Acme")

    assert first is not None and edited is not None
    assert first.content_hash != edited.content_hash
    assert first.fingerprint == edited.fingerprint


def test_jobs_elsewhere_are_not_made_into_drafts() -> None:
    assert normalize(posting(locations=("Berlin",)), "Acme") is None


def test_a_recorded_board_is_cleaned() -> None:
    drafts = []
    for raw in recorded("greenhouse", "groww")["jobs"]:
        found = greenhouse_posting(raw)
        assert found is not None
        draft = normalize(found, "Groww")
        assert draft is not None, "every job on this board is in India"
        drafts.append(draft)

    for draft in drafts:
        assert draft.country == "IN"
        assert draft.city == "Bengaluru"
        assert draft.posted_at is not None
        assert len(draft.description_text) > 200
        assert "<div" not in draft.description_text
        assert "&nbsp;" not in draft.description_text
