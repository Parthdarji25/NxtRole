"""Which jobs a rule hides, as database conditions, so lists, counts and scoring agree.

A rule hides a job only when the post clearly breaks it: a detail the post does not state
never hides it (D-060). Saved jobs and jobs the owner added are never hidden by a rule.
"""

import re
import uuid
from collections.abc import Iterable, Sequence
from typing import Any

from sqlalchemy import ColumnElement, Integer, and_, cast, false, func, not_, or_

from app.jobs.models import Job, UserJobState
from app.preferences.values import CITY_NAMES
from app.rules import kinds
from app.rules.models import Rule

REMOTE_PLACE = "Remote (India)"
IMMEDIATE_ONLY = "Immediate joiners only"
# Up to this many days still counts as joining immediately.
IMMEDIATE_DAYS = 15


def _contains(words: str) -> str:
    escaped = words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _spellings(places: Iterable[str]) -> list[str]:
    """Every way the cities are written: a post may say Bangalore for Bengaluru."""
    wanted = [place for place in places if place != REMOTE_PLACE]
    found = {place.casefold() for place in wanted}
    found |= {alias for alias, name in CITY_NAMES.items() if name in wanted}
    return sorted(found)


def _in_place(places: Sequence[str]) -> ColumnElement[bool]:
    spellings = _spellings(places)
    if not spellings:
        return false()
    raw = func.coalesce(Job.location_raw, "")
    return or_(
        func.lower(Job.city).in_(spellings),
        *[raw.ilike(_contains(spelling), escape="\\") for spelling in spellings],
    )


def _word(word: str) -> str:
    """A pattern for the word on its own, so "intern" does not hide "internal"."""
    return rf"(^|[^[:alnum:]]){re.escape(word)}($|[^[:alnum:]])"


def breaks(kind: str, value: dict[str, Any]) -> ColumnElement[bool]:
    match kind:
        case kinds.MIN_FIXED_PAY:
            # Only the most the post offers, when it says: below the wish is clearly below.
            most = func.coalesce(Job.salary_max_inr, Job.salary_min_inr)
            return and_(most.is_not(None), most < value["amount_inr"])
        case kinds.WORK_MODES:
            return and_(Job.remote_type != "unknown", Job.remote_type.not_in(value["modes"]))
        case kinds.PLACES:
            return and_(
                Job.remote_type != "remote",
                Job.city.is_not(None),
                not_(func.coalesce(_in_place(value["places"]), False)),
            )
        case kinds.EXPERIENCE:
            clash = []
            if value.get("max") is not None:
                clash.append(Job.experience_min > value["max"])
            if value.get("min") is not None:
                clash.append(Job.experience_max < value["min"])
            return or_(false(), *clash)
        case kinds.NOTICE_PERIOD:
            days = int(value["days"])
            stated = cast(func.substring(Job.notice_requirement, r"\d+"), Integer)
            too_soon = and_(Job.notice_requirement.like("Notice period:%"), stated < days)
            if days > IMMEDIATE_DAYS:
                return or_(too_soon, Job.notice_requirement == IMMEDIATE_ONLY)
            return too_soon
        case kinds.EXCLUDE_COMPANIES:
            return Job.company_id.in_([uuid.UUID(c["id"]) for c in value["companies"]])
        case kinds.EXCLUDE_TITLE_WORD:
            return Job.title.op("~*")(_word(value["word"]))
        case kinds.EXCLUDE_CITY:
            return and_(Job.remote_type != "remote", _in_place([value["city"]]))
        case kinds.EXCLUDE_IMMEDIATE:
            return Job.notice_requirement == IMMEDIATE_ONLY
    # Company types are not known, so nothing breaks them yet.
    return false()


def broken(rule: Rule) -> ColumnElement[bool]:
    return func.coalesce(breaks(rule.kind, rule.value), False)


def hidden(user_id: uuid.UUID, rules: Sequence[Rule]) -> ColumnElement[bool]:
    """The job breaks one of these rules, and is neither saved nor added by the owner."""
    return and_(
        or_(false(), *[broken(rule) for rule in rules]),
        func.coalesce(UserJobState.saved, False).is_(False),
        Job.added_by_user_id.is_distinct_from(user_id),
    )
