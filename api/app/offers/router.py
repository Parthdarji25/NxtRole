"""Offers under /api/offers. Pay maths runs in code; the AI only reads the letter."""

import re
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from app.ai.factory import gateway_for
from app.applications import service as applications
from app.core.body_limit import Allowance
from app.core.deps import CurrentUser
from app.core.rate_limit import enforce_rate_limit
from app.db.session import set_current_user
from app.files import text
from app.offers import check, letter, tax
from app.offers.schemas import (
    Assumptions,
    Comparison,
    Letter,
    OfferCheck,
    PastedLetter,
)

router = APIRouter(prefix="/api/offers", tags=["offers"])

LETTERS_A_MINUTE = 5
UPLOADS = Allowance(
    "PUT",
    re.compile(r"/api/offers/[0-9a-fA-F-]{36}/letter"),
    text.MAX_BYTES + 1_000,
    "That file is over 5 MB.",
)


@router.get("/compare", response_model=Comparison)
async def compare(current: CurrentUser) -> Comparison:
    return await check.compare(current.db, current.user.id, datetime.now(UTC))


@router.get("/{application_id}", response_model=OfferCheck)
async def offer(
    application_id: uuid.UUID,
    request: Request,
    current: CurrentUser,
    basic_percent: Annotated[int, Query(ge=10, le=100)] = check.DEFAULTS.basic_percent,
    pf_capped: bool = False,
    professional_tax: Annotated[
        int, Query(ge=0, le=tax.PROFESSIONAL_TAX_MOST)
    ] = tax.PROFESSIONAL_TAX_MOST,
) -> OfferCheck:
    assumed = Assumptions(
        basic_percent=basic_percent, pf_capped=pf_capped, professional_tax=professional_tax
    )
    return await check.page(
        current.db,
        current.user.id,
        application_id,
        assumed,
        datetime.now(UTC),
        can_read_letter=request.app.state.settings.groq_api_key is not None,
    )


async def _store_and_read(
    application_id: uuid.UUID, request: Request, user_id: uuid.UUID, words: str
) -> Letter:
    state = request.app.state
    # Saved first, in its own transaction, so a failing AI loses nothing.
    async with state.sessions.begin() as db:
        await set_current_user(db, user_id)
        await letter.save_text(db, user_id, application_id, words)
    return await letter.read(state.sessions, gateway_for(state, user_id), user_id, application_id)


async def _limit(request: Request, user_id: uuid.UUID) -> None:
    await enforce_rate_limit(request.app.state.redis, f"letters:{user_id}", LETTERS_A_MINUTE, 60)


@router.put("/{application_id}/letter", response_model=Letter)
async def upload(application_id: uuid.UUID, request: Request, current: CurrentUser) -> Letter:
    """The file's bytes. It is read in memory and not kept."""
    await _limit(request, current.user.id)
    # The card must be the owner's before the file is read.
    await check.offer_card(current.db, current.user.id, application_id)
    data = await request.body()
    content_type = request.headers.get("content-type", "").split(";")[0].strip()
    extracted = await text.read_letter(data, content_type)
    return await _store_and_read(application_id, request, current.user.id, extracted.text)


@router.post("/{application_id}/letter/text", response_model=Letter)
async def paste(
    application_id: uuid.UUID, body: PastedLetter, request: Request, current: CurrentUser
) -> Letter:
    await _limit(request, current.user.id)
    await check.offer_card(current.db, current.user.id, application_id)
    return await _store_and_read(application_id, request, current.user.id, text.clean(body.text))


@router.post("/{application_id}/letter/read", response_model=Letter)
async def read_again(application_id: uuid.UUID, request: Request, current: CurrentUser) -> Letter:
    await _limit(request, current.user.id)
    state = request.app.state
    return await letter.read(
        state.sessions, gateway_for(state, current.user.id), current.user.id, application_id
    )


@router.delete("/{application_id}/letter", status_code=204)
async def remove(application_id: uuid.UUID, current: CurrentUser) -> Response:
    # Another person's card answers "not found", like every other address of it.
    await applications.find(current.db, current.user.id, application_id)
    found = await check.letter_of(current.db, current.user.id, application_id)
    if found is not None:
        await current.db.delete(found)
    return Response(status_code=204)
