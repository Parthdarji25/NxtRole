"""The Offer check page and the comparison of offers (FR-115, FR-116, FR-119). Every number
here is worked out by code."""

import uuid
from collections.abc import Sequence
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.applications import board, words
from app.applications import service as applications
from app.applications.models import Application
from app.applications.values import OfferTerms
from app.core.errors import AppError
from app.core.time import IST
from app.offers import tax
from app.offers.models import OfferLetter
from app.offers.schemas import (
    Assumptions,
    Clause,
    CompareOffer,
    CompareRow,
    Comparison,
    Estimate,
    Letter,
    Lines,
    OfferCheck,
    OtherOffer,
    Part,
)

DEFAULTS = Assumptions(
    basic_percent=50, pf_capped=False, professional_tax=tax.PROFESSIONAL_TAX_MOST
)
WAITING = "The AI could not read the letter yet. Nothing is lost: try again later."


def total(offer: OfferTerms) -> int:
    """Everything the first year could bring."""
    return offer.fixed + offer.variable + offer.bonus + offer.joining_bonus


def certain(offer: OfferTerms) -> int:
    """What does not depend on performance."""
    return offer.fixed + offer.joining_bonus


def parts(offer: OfferTerms) -> list[Part]:
    found = [Part(name="Fixed pay", when="Every month", rupees=offer.fixed)]
    if offer.variable:
        found.append(
            Part(
                name="Variable pay",
                when="Depends on performance. It could be ₹0.",
                rupees=offer.variable,
                up_to=True,
            )
        )
    if offer.bonus:
        found.append(
            Part(name="Other bonus", when="As the letter says", rupees=offer.bonus, up_to=True)
        )
    if offer.joining_bonus:
        found.append(
            Part(
                name="Joining bonus",
                when="Once. Check whether it must be repaid if you leave early.",
                rupees=offer.joining_bonus,
            )
        )
    return found


def estimate(offer: OfferTerms, assumed: Assumptions, today: date) -> Estimate:
    """Uses the table of the year the job starts, or of today when no date is set."""
    on = offer.joining_date or today
    table = tax.table_for(on)
    if table is None:
        year = tax.financial_year(on)
        return Estimate(
            financial_year=year,
            monthly=None,
            problem=f"There is no tax table for the year {year} yet, so no estimate is shown.",
        )
    month = tax.monthly(
        offer.fixed,
        table,
        basic_percent=assumed.basic_percent,
        pf_capped=assumed.pf_capped,
        professional_tax=assumed.professional_tax,
    )
    return Estimate(
        financial_year=table.financial_year,
        monthly=Lines(**month.__dict__),
        problem=None,
    )


def letter_out(found: OfferLetter | None) -> Letter | None:
    if found is None:
        return None
    return Letter(
        status=found.status,
        clauses=[Clause.model_validate(each) for each in found.clauses],
        questions=found.questions,
        problem=WAITING if found.status == "waiting" else None,
    )


async def letter_of(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID
) -> OfferLetter | None:
    statement = select(OfferLetter).where(
        OfferLetter.user_id == user_id, OfferLetter.application_id == application_id
    )
    return (await db.scalars(statement)).one_or_none()


async def offer_card(
    db: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID
) -> tuple[Application, OfferTerms]:
    card = await applications.find(db, user_id, application_id)
    if card.offer is None:
        raise AppError("not_found", "No offer is recorded for this application.", 404)
    return card, OfferTerms.model_validate(card.offer)


def _open_offers(cards: Sequence[Application]) -> list[Application]:
    found = [card for card in cards if card.stage == "offer" and card.offer]
    return sorted(
        found, key=lambda card: (str(card.offer and card.offer["reply_by"]), str(card.id))
    )


async def page(
    db: AsyncSession,
    user_id: uuid.UUID,
    application_id: uuid.UUID,
    assumed: Assumptions,
    now: datetime,
    *,
    can_read_letter: bool,
) -> OfferCheck:
    card, offer = await offer_card(db, user_id, application_id)
    today = now.astimezone(IST).date()
    others = [
        each for each in _open_offers(await applications.shown(db, user_id)) if each.id != card.id
    ]
    places = await board.places(db, [card.job_id, *(each.job_id for each in others)])
    place = places[card.job_id]
    return OfferCheck(
        application_id=card.id,
        version=card.version,
        company=place.company,
        role=place.title,
        stage=card.stage,
        offer=offer,
        days_left=(offer.reply_by - today).days,
        parts=parts(offer),
        total=total(offer),
        certain=certain(offer),
        estimate=estimate(offer, assumed, today),
        assumptions=assumed,
        letter=letter_out(await letter_of(db, user_id, card.id)),
        others=[
            OtherOffer(application_id=each.id, company=places[each.job_id].company)
            for each in others
        ],
        can_read_letter=can_read_letter,
    )


def _best(values: Sequence[int | None]) -> int | None:
    known = [value for value in values if value is not None]
    if len(known) != len(values) or len(set(known)) < 2:
        return None
    top = max(known)
    return known.index(top) if known.count(top) == 1 else None


def _note(names: Sequence[str], offers: Sequence[OfferTerms], today: date) -> str:
    """What stands out, from the numbers only."""
    totals = [total(offer) for offer in offers]
    fixed = [offer.fixed for offer in offers]
    lines = []
    most = _best(totals)
    if most is not None:
        ahead = totals[most] - sorted(totals)[-2]
        lines.append(f"{names[most]} pays {words.lakh(ahead)} more in year one.")
    steadiest = _best(fixed)
    if steadiest is not None and steadiest != most:
        lines.append(
            f"{names[steadiest]} has the higher fixed pay ({words.lakh(fixed[steadiest])})."
        )
    open_ones = [(offer.reply_by, name) for name, offer in zip(names, offers, strict=True)]
    first, name = min(open_ones)
    if first >= today:
        lines.append(f"{name}’s reply-by date comes first ({words.day(first, today)}).")
    return " ".join(lines) or "The pay is the same in year one. Compare the other lines."


async def compare(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> Comparison:
    cards = _open_offers(await applications.shown(db, user_id))
    if len(cards) < 2:
        raise AppError("validation_error", "Two recorded offers are needed to compare.", 422)
    today = now.astimezone(IST).date()
    places = await board.places(db, [card.job_id for card in cards])
    offers = [OfferTerms.model_validate(card.offer) for card in cards]
    names = [places[card.job_id].company for card in cards]
    monthly = [estimate(offer, DEFAULTS, today).monthly for offer in offers]
    letters = [await letter_of(db, user_id, card.id) for card in cards]

    def money(label: str, amounts: Sequence[int]) -> CompareRow:
        return CompareRow(label=label, values=[words.lakh(a) for a in amounts], best=_best(amounts))

    in_hand = [month.in_hand if month else None for month in monthly]
    rows = [
        money("Fixed", [o.fixed for o in offers]),
        money("Variable", [o.variable for o in offers]),
        money("Other bonus", [o.bonus for o in offers]),
        money("Joining bonus", [o.joining_bonus for o in offers]),
        money("Year one total", [total(o) for o in offers]),
        money("Certain in year one", [certain(o) for o in offers]),
        CompareRow(
            label="In hand a month, estimated",
            values=[words.rupees(a) if a is not None else "No tax table" for a in in_hand],
            best=_best(in_hand),
        ),
        CompareRow(
            label="Clauses to ask about",
            values=[
                str(sum(c["tag"] == "ask_hr" for c in letter.clauses))
                if letter and letter.status == "done"
                else "Letter not read"
                for letter in letters
            ],
        ),
        CompareRow(
            label="Joining date",
            values=[
                words.day(o.joining_date, today) if o.joining_date else "Not set" for o in offers
            ],
        ),
        CompareRow(
            label="Work mode",
            values=[
                ", ".join(p for p in (o.work_mode.capitalize(), o.location) if p) or "Not set"
                for o in offers
            ],
        ),
        CompareRow(label="Notice buyout", values=[o.notice_buyout or "Not set" for o in offers]),
        CompareRow(
            label="Reply by",
            values=[words.day(o.reply_by, today) for o in offers],
        ),
    ]
    return Comparison(
        offers=[
            CompareOffer(
                application_id=card.id,
                company=places[card.job_id].company,
                role=places[card.job_id].title,
            )
            for card in cards
        ],
        rows=rows,
        note=_note(names, offers, today),
    )
