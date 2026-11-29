"""Reading job emails with code (FR-189, FR-190, FR-191). The emails are made up for these
tests; real alert samples are still wanted (docs/KNOWN_ISSUES.md)."""

from datetime import UTC, date, datetime

import pytest

from app.integrations.gmail import alerts, match, rules

RECEIVED = datetime(2026, 11, 29, 4, 0, tzinfo=UTC)


def read(body: str, subject: str = "Your application") -> rules.Reading:
    return rules.read(subject, body, RECEIVED)


@pytest.mark.parametrize(
    "body",
    [
        "We regret to inform you that the role is filled.",
        "After review, we will not be moving forward with your application.",
        "The team decided to proceed with other candidates.",
        "Unfortunately your application was unsuccessful.",
        "You have not been shortlisted for this role.",
    ],
)
def test_a_clear_rejection_is_read(body: str) -> None:
    found = read(body)

    assert found.kind == "rejection"


@pytest.mark.parametrize(
    "body",
    [
        "If you have not been shortlisted for the role, we will keep your details.",
        "Please schedule a call with your bank.",
        "Thank you for applying. Could you share your notice period?",
    ],
)
def test_general_lines_are_not_news(body: str) -> None:
    assert read(body).kind == "unknown"


@pytest.mark.parametrize(
    "body",
    [
        "Thank you for applying. We will be in touch.",
        "We have received your application and our team will review it.",
        "Your application was submitted successfully.",
    ],
)
def test_a_receipt_is_not_a_reply(body: str) -> None:
    assert read(body).kind == "receipt"


def test_a_clear_invite_gives_date_time_and_zone() -> None:
    found = read(
        "We would like to invite you to a technical interview on 4 December 2026 at 3:00 PM IST."
    )

    assert found.kind == "interview_invite"
    assert found.when == rules.When(date(2026, 12, 4), "15:00", "Asia/Kolkata")
    assert found.round == "technical"


@pytest.mark.parametrize(
    "body",
    [
        # No zone.
        "Your interview is scheduled for 4 December 2026 at 3:00 PM.",
        # Could be morning or night.
        "Your interview is scheduled for 4 December 2026 at 10:00 IST.",
        # Which date?
        "Interview invitation: 4 December 2026 or 5 December 2026 at 3 PM IST.",
        # Day or month first?
        "Your interview is scheduled for 04/12/2026 at 3 PM IST.",
        # Already past.
        "Your interview was scheduled on 4 January 2026 at 3 PM IST.",
        # Too far away to believe.
        "Your interview is scheduled for 4 December 2027 at 3 PM IST.",
    ],
)
def test_an_invite_that_is_not_certain_gives_no_time(body: str) -> None:
    found = read(body)

    assert found.kind == "interview_invite"
    assert found.when is None


@pytest.mark.parametrize(
    ("body", "zone", "at"),
    [
        ("Interview invite: December 4, 2026, 9:30 am PST.", "America/Los_Angeles", "09:30"),
        ("Interview confirmed for 2026-12-04 at 17:45 (Asia/Kolkata).", "Asia/Kolkata", "17:45"),
    ],
)
def test_other_ways_of_writing_a_time(body: str, zone: str, at: str) -> None:
    when = read(body).when

    assert when is not None
    assert (when.tz, when.time, when.on) == (zone, at, date(2026, 12, 4))


def test_an_offer_is_seen_but_never_acted_on() -> None:
    assert read("We are pleased to offer you the role.").kind == "offer"


LINKEDIN = """Your job alert for developer

Frontend Developer
Test Company
Bengaluru, Karnataka, India
View job: https://www.linkedin.com/comm/jobs/view/4011223344/?trackingId=abc

React Engineer
Second Company
Pune (Hybrid)
https://in.linkedin.com/jobs/view/react-engineer-at-second-4055667788?ref=x

See all jobs: https://www.linkedin.com/comm/jobs/search
"""


def test_linkedin_alerts_are_listed_with_clean_links() -> None:
    found = alerts.parse("linkedin.com", LINKEDIN)

    assert found.unreadable == 0
    assert [(j.title, j.company, j.location) for j in found.jobs] == [
        ("Frontend Developer", "Test Company", "Bengaluru, Karnataka, India"),
        ("React Engineer", "Second Company", "Pune (Hybrid)"),
    ]
    assert found.jobs[0].link == "https://www.linkedin.com/jobs/view/4011223344"
    assert found.jobs[1].link == "https://www.linkedin.com/jobs/view/4055667788"


def test_naukri_and_instahyre_links_are_read() -> None:
    naukri = alerts.parse(
        "naukri.com",
        "Java Developer\nThird Company\nHyderabad\n"
        "Apply: https://www.naukri.com/job-listings-java-developer-third-123456?src=mail\n",
    )
    instahyre = alerts.parse(
        "instahyre.com",
        "Backend Engineer at Fourth Company\n"
        "https://www.instahyre.com/job-98765-backend-engineer/?utm=x\n",
    )

    assert naukri.jobs[0].link == "https://www.naukri.com/job-listings-java-developer-third-123456"
    assert (instahyre.jobs[0].title, instahyre.jobs[0].company) == (
        "Backend Engineer",
        "Fourth Company",
    )


def test_a_changed_layout_is_counted_not_guessed() -> None:
    found = alerts.parse(
        "linkedin.com", "https://www.linkedin.com/jobs/view/4011223344\nApply now\n"
    )

    assert found.jobs == []
    assert found.unreadable == 1


@pytest.mark.parametrize(
    ("domain", "expected"),
    [
        ("jobs-noreply.linkedin.com", "linkedin.com"),
        ("naukri.com", "naukri.com"),
        ("linkedin.com.example.net", None),
        ("example.com", None),
    ],
)
def test_only_real_alert_senders(domain: str, expected: str | None) -> None:
    assert alerts.sender_of(domain) == expected


def card(number: int, company: str, title: str) -> match.Card:
    import uuid

    return match.Card(uuid.UUID(int=number), company, title)


def test_an_email_is_matched_by_name_or_domain_and_narrowed_by_title() -> None:
    cards = [
        card(1, "Quill Co Pvt Ltd", "Frontend Developer"),
        card(2, "Quill Co Pvt Ltd", "Data Engineer"),
        card(3, "Nimbus Labs", "Frontend Developer"),
    ]

    by_title = match.matches(cards, "mail.example.com", "Data Engineer", "Thanks from Quill Co.")
    by_domain = match.matches(cards, "careers.nimbus-labs.com", "Update", "Hello")
    both = match.matches(cards, "mail.example.com", "Update", "News from Quill Co.")
    none = match.matches(cards, "mail.example.com", "Nimble offers", "Hello")

    assert [c.id for c in by_title] == [cards[1].id]
    assert [c.id for c in by_domain] == [cards[2].id]
    assert [c.id for c in both] == [cards[0].id, cards[1].id]
    assert none == []
