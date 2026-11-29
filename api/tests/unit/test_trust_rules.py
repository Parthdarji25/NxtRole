"""Each trust rule, true and false (E-11, E-12, FR-053). The hostile lines are written for
the tests (synthetic); the harmless ones are sentences found on real job boards."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.trust import rules
from app.trust.rules import JobFacts, Signal, check, contact_keys, level_of

NOW = datetime(2026, 11, 28, tzinfo=UTC)
LAKH = 100_000


def facts(description: str = "", **changes: Any) -> JobFacts:
    values: dict[str, Any] = {
        "description": description,
        "from_board": True,
        "first_seen_at": NOW - timedelta(days=2),
    }
    return JobFacts(**(values | changes))


def by_rule(job: JobFacts) -> dict[str, Signal]:
    return {signal.rule: signal for signal in check(job, NOW)}


@pytest.mark.parametrize(
    "sentence",
    [
        "Pay a refundable registration fee of ₹2,499 to confirm your seat.",
        "Candidates must pay a training fee before joining.",
        "A security deposit of Rs 5000 is required.",
        "Selected applicants will bear the verification charges.",
        "Kindly submit the processing fee today.",
        "Registration fee: INR 999.",
        "There is a service bond of 2 years.",
        "We follow an employment bond policy.",
        "Original certificates will be retained until the bond ends.",
        "You must submit your original documents on day one.",
        "A refundable deposit is collected from each candidate.",
    ],
)
def test_asking_for_money_or_certificates_is_risky(sentence: str) -> None:
    signal = by_rule(facts(f"Great role.\n{sentence}\nApply now."))["asks_for_money"]

    assert (signal.status, signal.quote) == ("fail", sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        # From real job posts.
        "Coordinate lease agreement execution and track security deposits and notice periods.",
        "Model monthly interest accruals and processing fee (PF) yields.",
        "We are now building a bond desk that acquires bond inventory.",
        "Knowledge of bond pricing, yield curves and secondary market liquidity in India.",
        "It offers portfolio insights with no account-opening fee and zero AMC for life.",
        "Manage campaign budgets and incentives such as fee waivers.",
        "Ensure timely deduction, deposit, and reporting of TDS.",
        "Experience with securitisation and pass-through certificates.",
        "Coordinate distribution of IEC materials, handouts, and certificates.",
        "Define vendor allocation strategies and handle fee structures.",
        # Companies warning against scams.
        "We never ask candidates to pay a registration fee.",
        "Groww does not charge any application fee at any stage.",
        "Beware of fraud: anyone asking you to pay a security deposit is not from us.",
        "There is no service bond.",
    ],
)
def test_ordinary_sentences_about_money_are_not_flagged(sentence: str) -> None:
    assert by_rule(facts(sentence))["asks_for_money"].status == "pass"


@pytest.mark.parametrize(
    "sentence",
    [
        "Send your resume on WhatsApp 98765 43210.",
        "Interested candidates can contact us on Telegram.",
        "WhatsApp your CV to apply.",
        "Apply via WhatsApp only.",
        "WhatsApp: +91 98765 43210",
        "Ping me on WhatsApp for details.",
    ],
)
def test_contact_only_on_a_messaging_app_is_risky_without_other_contact(sentence: str) -> None:
    unverified = by_rule(facts(sentence, from_board=False))["messaging_only"]
    on_board = by_rule(facts(sentence))["messaging_only"]
    with_email = by_rule(facts(f"{sentence}\nOr write to jobs@acme.example.", from_board=False))

    assert unverified.status == "fail"
    assert on_board.status == "warn"
    assert with_email["messaging_only"].status == "warn"


@pytest.mark.parametrize(
    "sentence",
    [
        "Integrated Channels: Crafting engaging push notifications and WhatsApp campaigns.",
        "Run tests across offers, coupons, push notifications, WhatsApp, and in-app nudges.",
        "Build voice and chat agents (Voice AI, WhatsApp, RCS, SMS) on Pi Agents.",
        "The role focuses on CRM channels: Push, WhatsApp, SMS, Email.",
        "Plan campaigns to reach users on WhatsApp channels.",
        "Familiarity with webhook configuration for Push, Email, SMS, WhatsApp.",
        "It runs customer journeys across Voice AI, WhatsApp, RCS and SMS.",
        "Send reminders to customers via WhatsApp campaigns.",
    ],
)
def test_work_about_messaging_apps_is_not_flagged(sentence: str) -> None:
    assert by_rule(facts(sentence, from_board=False))["messaging_only"].status == "pass"


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("Send your CV to hr.hiring@gmail.com today.", "warn"),
        ("Mail acmejobs@yahoo.co.in", "warn"),
        ("Mail careers@acme.example", "pass"),
        ("We never write from a gmail.com address such as x@gmail.com.", "pass"),
        ("Expertise in Google Apps, including Gmail, Calendar and Drive.", "pass"),
    ],
)
def test_free_email_addresses(text: str, status: str) -> None:
    assert by_rule(facts(text))["free_email"].status == status


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"salary_min_inr": 40 * LAKH, "experience_min": 0}, "warn"),
        ({"salary_max_inr": 70 * LAKH, "experience_min": 2}, "warn"),
        ({"salary_min_inr": 250 * LAKH, "experience_min": 10}, "warn"),
        ({"salary_min_inr": 18 * LAKH, "experience_min": 2}, "pass"),
        ({"salary_min_inr": 40 * LAKH, "experience_min": 8}, "pass"),
        # Without the experience there is nothing to compare with.
        ({"salary_min_inr": 90 * LAKH}, "pass"),
        ({}, "pass"),
    ],
)
def test_pay_far_above_normal(changes: dict[str, Any], status: str) -> None:
    assert by_rule(facts(**changes))["pay_far_above"].status == status


@pytest.mark.parametrize(
    ("sentence", "status"),
    [
        ("Earn ₹5,000 per day working from home.", "warn"),
        ("Earn Rs 2000 - 8000 daily from your phone.", "warn"),
        ("₹80,000 a week income, part time.", "pass"),
        ("Earnings of ₹80,000 weekly for part-time work.", "warn"),
        ("Our systems handle millions of orders per day.", "pass"),
        ("You will handle multiple calls per day.", "pass"),
    ],
)
def test_promises_of_quick_money(sentence: str, status: str) -> None:
    assert by_rule(facts(sentence))["pay_far_above"].status == status


@pytest.mark.parametrize(
    ("low", "high", "status"),
    [(5, 20, "warn"), (10, 26, "warn"), (10, 25, "pass"), (14, 18, "pass"), (None, 18, "pass")],
)
def test_very_wide_salary_range(low: int | None, high: int, status: str) -> None:
    job = facts(salary_min_inr=None if low is None else low * LAKH, salary_max_inr=high * LAKH)

    assert by_rule(job)["wide_salary_range"].status == status


@pytest.mark.parametrize(
    ("sentence", "status"),
    [
        ("No interview required.", "warn"),
        ("Direct joining for freshers.", "warn"),
        ("Offer letter on the same day.", "warn"),
        ("Get hired without any interview.", "warn"),
        ("Ensure timely interview scheduling.", "pass"),
        ("There are three interview rounds.", "pass"),
    ],
)
def test_offer_without_interview(sentence: str, status: str) -> None:
    assert by_rule(facts(sentence))["offer_without_interview"].status == status


@pytest.mark.parametrize(
    ("changes", "rule", "status", "label"),
    [
        ({"repost_count": 0}, "reposted", "pass", None),
        ({"repost_count": 1}, "reposted", "pass", None),
        ({"repost_count": 3}, "reposted", "warn", "Reposted 3 times"),
        ({"first_seen_at": NOW - timedelta(days=29)}, "open_long", "pass", "Recent posting"),
        ({"first_seen_at": NOW - timedelta(days=30)}, "open_long", "pass", "Open for 30 days"),
        ({"posted_at": NOW - timedelta(days=41)}, "open_long", "pass", "Open for 41 days"),
        ({"from_board": False}, "company_page", "warn", None),
    ],
)
def test_trust_repost_count_and_level(
    changes: dict[str, Any], rule: str, status: str, label: str | None
) -> None:
    signal = by_rule(facts(**changes))[rule]

    assert signal.status == status
    if label:
        assert signal.label == label


def test_every_signal_shows_its_evidence() -> None:
    """FR-055."""
    for signal in check(facts("Pay a registration fee of ₹500."), NOW):
        assert signal.quote or signal.fact, signal.rule
        assert signal.by == "code"


@pytest.mark.parametrize(
    ("statuses", "level"),
    [
        (["pass", "pass"], "high"),
        (["pass", "warn"], "check"),
        (["warn", "warn", "warn"], "check"),
        (["warn", "fail"], "risky"),
        ([], "high"),
    ],
)
def test_the_level_follows_the_worst_signal(statuses: list[str], level: str) -> None:
    assert level_of(statuses) == level


def test_a_clean_post_from_a_company_board_is_high_trust() -> None:
    job = facts("Build dashboards in React. Three interview rounds.", experience_min=2)

    assert level_of([signal.status for signal in check(job, NOW)]) == "high"


def test_a_long_open_post_is_still_high_trust() -> None:
    """D-057: age is shown, and on its own never asks for a closer look."""
    job = facts("Build dashboards in React.", posted_at=NOW - timedelta(days=200))

    assert level_of([signal.status for signal in check(job, NOW)]) == "high"


def test_shared_contacts_are_kept_only_as_fingerprints() -> None:
    text = (
        "WhatsApp your CV to +91 98765 43210 or call 080-23456789.\n"
        "Mail jobs.now@gmail.com or careers@acme.example"
    )

    keys = contact_keys(text)
    same = contact_keys("WhatsApp 9876543210. JOBS.NOW@gmail.com")

    assert same <= keys
    assert {kind for kind, _ in keys} >= {"whatsapp", "email"}
    assert all(len(value) == 64 and "98765" not in value for _, value in keys)
    assert contact_keys("Mail careers@acme.example") == set()


def test_the_rules_have_a_version() -> None:
    assert rules.RULES_VERSION


@pytest.mark.parametrize(
    "sentence",
    [
        "Call HR on 98765 43210 to confirm your interview.",
        "Contact Priya at +91 9876543210.",
        "SMS your name to 09876543210.",
    ],
)
def test_contact_only_on_a_personal_number_is_risky_without_other_contact(sentence: str) -> None:
    unverified = by_rule(facts(sentence, from_board=False))["messaging_only"]
    on_board = by_rule(facts(sentence))["messaging_only"]

    assert (unverified.status, on_board.status) == ("fail", "warn")
    assert unverified.quote


@pytest.mark.parametrize(
    "sentence",
    [
        "We serve 98765 customers and 43210 stores.",
        "Our helpline for customers is 1800 123 4567.",
        "Contact our team at careers@acme.example.",
        "Reference number 9876543210 is shown on your application.",
        "Never call 9876543210: it is not ours.",
    ],
)
def test_ordinary_numbers_are_not_a_personal_contact(sentence: str) -> None:
    assert by_rule(facts(sentence, from_board=False))["messaging_only"].status == "pass"
