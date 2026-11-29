"""The plain words the pipeline shows: dates, round times, money and history lines."""

from collections.abc import Mapping
from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from app.applications.values import Round
from app.core.time import IST

ROUND_NAMES = {
    "recruiter_screen": "Recruiter screen",
    "hr_screen": "HR screen",
    "online_assessment": "Online assessment",
    "technical": "Technical",
    "machine_coding": "Machine coding",
    "system_design": "Frontend system design",
    "manager": "Manager",
    "manager_hr": "Manager + HR",
}
REASON_NAMES = {
    "rejected": "Rejected",
    "withdrawn": "Withdrawn",
    "ghosted": "Ghosted",
    "declined": "Declined",
    "accepted": "Accepted",
}
STAGE_NAMES = {
    "saved": "Saved",
    "applied": "Applied",
    "interview": "Interview",
    "offer": "Offer",
    "closed": "Closed",
}
# Zones whose own abbreviation is a number.
ZONE_LETTERS = {"Asia/Singapore": "SGT"}

LAKH = 100_000


def day(value: date, today: date | None = None) -> str:
    words = f"{value:%a} {value.day} {value:%b}"
    if today is not None and value.year != today.year:
        words += f" {value.year}"
    return words


def clock(moment: datetime) -> str:
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {'PM' if moment.hour >= 12 else 'AM'}"


def starts_at(each: Round) -> datetime:
    hour, minute = (int(part) for part in each.time.split(":"))
    return datetime.combine(each.date, time(hour, minute), ZoneInfo(each.tz))


def round_when(each: Round) -> str:
    """The time in India, which is what the owner reads."""
    ist = starts_at(each).astimezone(IST)
    return f"{day(ist.date())} · {clock(ist)} IST"


def round_for_them(each: Round) -> str:
    """The time as the invite has it, when that is not India time."""
    if each.tz == "Asia/Kolkata":
        return ""
    there = starts_at(each)
    letters = ZONE_LETTERS.get(each.tz) or there.tzname()
    return f"{day(there.date())} · {clock(there)} {letters} for the interviewer"


def lakh(rupees: int) -> str:
    value = f"{rupees / LAKH:.2f}".rstrip("0").rstrip(".")
    return f"₹{value} L"


def rupees(amount: int) -> str:
    """Indian grouping: ₹1,34,325."""
    digits = str(abs(amount))
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    sign = "-" if amount < 0 else ""
    return f"{sign}₹{','.join([*groups, tail])}"


def _round_line(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> str:
    old = {each["id"]: each for each in before}
    for each in after:
        now = Round.model_validate(each)
        name = ROUND_NAMES[now.kind]
        was = old.get(each["id"])
        if was is None:
            return f"Added {name} on {day(now.date)}"
        if was == each:
            continue
        if was["status"] != now.status and now.status == "cancelled":
            return f"Cancelled {name}"
        if was["status"] != now.status and now.status == "done":
            return f"{name} done"
        if (was["date"], was["time"], was["tz"]) != (each["date"], each["time"], each["tz"]):
            return f"Rescheduled {name} to {round_when(now)}"
        if now.outcome:
            return f"{name}: {now.outcome}" if now.outcome != "waiting" else f"{name}: waiting"
        return f"{name} changed"
    kept = {each["id"] for each in after}
    gone = next((each for each in before if each["id"] not in kept), None)
    return f"Removed {ROUND_NAMES[gone['kind']]}" if gone else "Rounds changed"


def describe(before: Mapping[str, Any], after: Mapping[str, Any]) -> str:
    """One line for the card's history, from what a change set."""
    if "exists" in after:
        if not after["exists"]:
            return "Card deleted"
        if "job_id" in after:
            if after.get("reapply_of_id"):
                return "Reapplied · linked to the earlier attempt"
            return "Marked as applied"
        return "Card restored"
    stage = after.get("stage")
    if stage == "closed":
        reason = after.get("closed_reason")
        if reason == "accepted":
            return "Offer accepted"
        if reason == "declined":
            return "Offer declined"
        return f"Closed · {REASON_NAMES.get(str(reason), 'Closed')}"
    rounds = None
    if "rounds" in after:
        rounds = _round_line(before.get("rounds") or [], after.get("rounds") or [])
    if stage == "interview" and rounds:
        return f"{rounds} · moved to Interview"
    if "offer" in after:
        if stage == "offer":
            return "Offer recorded"
        return "Offer details changed" if after["offer"] else "Offer removed"
    if stage == "applied" and before.get("stage") == "saved":
        return "Marked as applied"
    if stage:
        return f"Moved to {STAGE_NAMES.get(stage, stage)}"
    if rounds:
        return rounds
    if "followup" in after:
        return _follow_up_line(before.get("followup") or {}, after.get("followup") or {})
    if "replied_at" in after:
        return "Marked: they replied" if after["replied_at"] else "Reply removed"
    if "notes" in after:
        return "Notes changed"
    return "Card changed"


def _follow_up_line(before: Mapping[str, Any], after: Mapping[str, Any]) -> str:
    for field, words in (
        ("nudge_1_sent", "First follow-up marked as sent"),
        ("nudge_2_sent", "Second follow-up marked as sent"),
    ):
        if after.get(field) and not before.get(field):
            return words
    until = after.get("snoozed_until")
    if until and until != before.get("snoozed_until"):
        return f"Follow-up snoozed to {day(date.fromisoformat(until))}"
    return "Follow-up changed"
