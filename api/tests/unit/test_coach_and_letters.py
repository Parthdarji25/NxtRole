"""The coach's counting (E-38), the guard on AI numbers, and the offer letter checks (E-41)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.ai.privacy import Identity
from app.applications.models import Application
from app.core.errors import AppError
from app.followups.schemas import DraftAnswer
from app.followups.service import check
from app.offers.letter import checked, hidden_identity, redact
from app.offers.schemas import ClauseAnswer, LetterAnswer
from app.progress import coach, stats
from app.progress.resources import resources_for

NOW = datetime(2026, 11, 29, 10, 0, tzinfo=UTC)


def sent(
    replied: bool = False, hours: float = 30, source: str = "Greenhouse", profile: int | None = 1
) -> stats.Sent:
    appeared = NOW - timedelta(days=10)
    applied = appeared + timedelta(hours=hours)
    return stats.Sent(
        application=Application(
            id=uuid.uuid4(),
            applied_at=applied,
            replied_at=applied + timedelta(days=2) if replied else None,
            rounds=[],
            offer=None,
            profile_version=profile,
            stage="applied",
            stage_at=applied,
        ),
        company="x",
        source=source,
        appeared_at=appeared,
    )


def test_a_group_under_five_is_too_few_and_has_no_percentage() -> None:
    four = [sent(replied=True, hours=2) for _ in range(4)]

    fast, slow = stats.by_speed(four)

    assert (fast.total, fast.percent) == (4, None)
    assert (slow.total, slow.percent) == (0, None)


def test_five_make_a_percentage() -> None:
    five = [sent(replied=n < 2, hours=2) for n in range(5)]

    assert stats.by_speed(five)[0].percent == 40


def test_no_applications_divide_nothing() -> None:
    assert stats.funnel([]) == stats.Funnel(0, 0, 0, 0)
    assert stats.by_source([]) == []
    assert [g.total for g in stats.by_speed([])] == [0, 0]
    assert stats.median_hours_to_apply([]) is None
    assert coach.headline([]) == "No applications yet."
    assert coach.advice([]).change == "Send your first application from Today."


def test_a_few_applications_ask_for_more() -> None:
    three = [sent() for _ in range(3)]

    assert coach.headline(three) == "3 sent so far: too few to see a pattern."
    assert coach.advice(three).change == "Send 2 more applications this week."


def test_fast_applications_that_do_better_are_said_so() -> None:
    all_sent = [sent(replied=n < 3, hours=3) for n in range(6)]
    all_sent += [sent(replied=n < 1, hours=50) for n in range(8)]

    assert coach.headline(all_sent) == "Fast applications got 3 of your 4 replies."
    plain = coach.advice(all_sent)
    assert plain.summary == "Applying within 24 hours got 50% replies, against 12% later."


def test_a_source_that_does_better_is_the_advice() -> None:
    all_sent = [sent(replied=n < 3, source="Company page") for n in range(6)]
    all_sent += [sent(source="Adzuna") for _ in range(5)]

    assert coach.advice(all_sent).change == "Look at Company page first this week."


def test_equal_groups_are_not_ranked() -> None:
    same = [stats.Group("A", 1, 5), stats.Group("B", 2, 10), stats.Group("C", 0, 4)]

    assert stats.best_and_worst(same) is None


@pytest.mark.parametrize(
    ("words", "allowed"),
    [
        ("5 of 14 replied", True),
        ("Apply to jobs sooner", True),
        ("Your rate rose by 36%", False),
        ("Send 20 applications", False),
    ],
)
def test_ai_words_may_only_use_counted_numbers(words: str, allowed: bool) -> None:
    assert coach.only_known_numbers(words, "Within 24 hours: 5 of 14") is allowed


LETTER = (
    "Dear Meera Iyer,\n"
    "Flat 4, Green Road, Pune 411001\n"
    "PAN: ABCDE1234F  Email meera.iyer@example.com  Mobile +91 98765 43210\n"
    "Notice period: 90 days. Buyout is at the company’s discretion.\n"
    "The joining bonus is recoverable in full if you resign within 12 months of joining."
)
IDENTITY = Identity(name="Meera Iyer")


def test_identity_is_removed_from_a_letter_before_it_is_kept_or_sent() -> None:
    kept = redact(LETTER, hidden_identity(IDENTITY, LETTER))

    for private in ("Meera", "Iyer", "411001", "ABCDE1234F", "example.com", "98765"):
        assert private not in kept
    assert "Notice period: 90 days." in kept


def clause(quote: str, name: str = "Notice period") -> ClauseAnswer:
    return ClauseAnswer(name=name, quote=quote, plain="Ask about it.", ask_hr=True)


def test_only_clauses_quoted_from_the_letter_are_kept() -> None:
    answer = LetterAnswer(
        clauses=[
            clause("“Notice period: 90 days. Buyout is at the company's discretion.”"),
            clause("You may not join a competitor for two years."),
            clause("days"),
        ],
        questions=["Can the notice period be shorter?"],
    )

    found = checked(answer, LETTER)

    assert [c["tag"] for c in found.clauses] == ["ask_hr"]
    assert found.clauses[0]["quote"].startswith("Notice period: 90 days.")
    assert found.questions == ["Can the notice period be shorter?"]


def test_without_a_true_clause_there_is_nothing_to_ask() -> None:
    answer = LetterAnswer(clauses=[clause("invented words here")], questions=["Why?"])

    assert checked(answer, LETTER).questions == []


def test_a_draft_gets_a_signature_place() -> None:
    draft = check(DraftAnswer(subject="Following up", body="Hi [Recipient],\nAny news?"))

    assert draft.body.endswith("[Your name]")


@pytest.mark.parametrize(
    "body",
    ["See https://example.test", "Write to hr@example.test", "Visit www.example.test", "  "],
)
def test_a_draft_with_an_invented_address_is_refused(body: str) -> None:
    with pytest.raises(AppError):
        check(DraftAnswer(subject="Following up", body=body))


def test_reading_comes_from_the_short_list_only() -> None:
    first = resources_for("Event loop in JavaScript")[0]
    assert first.source == "javascript.info"
    assert resources_for("Conflict at work") == []
    assert all(r.url.startswith("https://") for r in resources_for("react testing"))
