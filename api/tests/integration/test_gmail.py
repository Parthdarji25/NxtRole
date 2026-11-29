"""The Gmail script's webhook and what happens to each email (J8, FR-184 to FR-191, D-004).
E-31, E-67. The script, the AI and the emails are made up for these tests."""

import json
import re
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from app.config import Settings
from app.db.models import InboundEmail, IntegrationKey, Job, TrustCheck
from app.integrations.gmail import keys
from app.worker.command import run_scheduled
from tests.ai_helpers import ByPrompt
from tests.integration.auth_helpers import device, make_user
from tests.integration.factories import owner_session
from tests.integration.pipeline_helpers import (
    Pipeline,
    in_days,
    pipeline,
    with_ai,
    with_integrations,
)
from tests.integration.test_worker import no_page
from tests.matching_helpers import WordEmbedder

ALERT = """Frontend Developer
Alert Company
Bengaluru, India
View job: https://www.linkedin.com/jobs/view/4011223344?trk=x
"""


@pytest.fixture
def ai() -> ByPrompt:
    # Nothing is prepared: any AI call would fail the test.
    return ByPrompt()


@pytest.fixture
async def flow(test_settings: Settings, ai: ByPrompt) -> AsyncIterator[Pipeline]:
    async with pipeline(with_integrations(with_ai(test_settings)), ai) as made:
        yield made


class Script:
    """Signs requests as the Apps Script does."""

    def __init__(self, flow: Pipeline, key_id: str, secret: str) -> None:
        self.flow, self.key_id, self.secret = flow, key_id, secret

    async def post(
        self,
        content: dict[str, Any],
        status: int = 202,
        *,
        secret: str | None = None,
        at: float | None = None,
    ) -> dict[str, Any]:
        body = json.dumps(content).encode()
        moment = str(int(at or time.time()))
        signed = keys.signature(secret or self.secret, moment, body)
        response = await self.flow.me.client.post(
            "/api/webhooks/gmail",
            content=body,
            headers={
                "content-type": "application/json",
                "x-nxtrole-key": self.key_id,
                "x-nxtrole-time": moment,
                "x-nxtrole-signature": signed,
            },
        )
        assert response.status_code == status, response.text
        return dict(response.json())

    async def email(
        self, body: str, subject: str = "Your application", **values: Any
    ) -> dict[str, Any]:
        email = {
            "message_id": uuid.uuid4().hex,
            "from_domain": "mail.example.com",
            "subject": subject,
            "received_at": datetime.now(UTC).isoformat(),
            "text": body,
        } | values
        return await self.post({"emails": [email]})


async def script(flow: Pipeline) -> Script:
    made = await flow.do("POST", "/api/integrations/gmail/key", status=201)
    text = made["script"]
    key_id = re.search(r'keyId: "([^"]+)"', text)
    secret = re.search(r'secret: "([^"]+)"', text)
    assert key_id and secret
    assert 'url: "https://nxtrole.example"' in text
    return Script(flow, key_id.group(1), secret.group(1))


async def status(flow: Pipeline) -> dict[str, Any]:
    return await flow.me.get("/api/integrations/gmail")


async def test_the_script_is_shown_once_with_read_only_access(
    flow: Pipeline, test_settings: Settings
) -> None:
    made = await flow.do("POST", "/api/integrations/gmail/key", status=201)
    manifest = json.loads(made["manifest"])
    async with owner_session(test_settings) as db:
        [row] = (await db.scalars(select(IntegrationKey))).all()
    secret = re.search(r'secret: "([^"]+)"', made["script"])

    assert "https://www.googleapis.com/auth/gmail.readonly" in manifest["oauthScopes"]
    assert not any("mail.google.com" in scope for scope in manifest["oauthScopes"])
    assert secret and secret.group(1) not in row.secret_encrypted
    shown = await status(flow)
    assert (shown["set_up"], shown["connected"]) == (True, False)
    assert secret.group(1) not in json.dumps(shown)


async def test_a_ping_connects_and_gives_the_search(flow: Pipeline) -> None:
    await flow.applied(company="Search Co")
    sent = await script(flow)

    answer = await sent.post({"ping": True})

    assert answer["processed"] == 0
    assert '"Search Co"' in answer["query"]
    assert "from:linkedin.com" in answer["query"]
    assert (await status(flow))["connected"] is True


async def test_bad_requests_are_refused(flow: Pipeline) -> None:
    sent = await script(flow)

    wrong = await sent.post({"ping": True}, 401, secret="not-the-key")
    stale = await sent.post({"ping": True}, 401, at=time.time() - 400)
    unknown = await Script(flow, "gk_missing", sent.secret).post({"ping": True}, 401)
    shape = await sent.post({"nonsense": True}, 422)
    big = await sent.post({"emails": [], "padding": "x" * 310_000}, 413)

    assert wrong["detail"]["code"] == "invalid_signature"
    assert stale["detail"]["code"] == "stale_timestamp"
    assert unknown["detail"]["code"] == "invalid_signature"
    assert shape["detail"]["code"] == "validation_error"
    assert big["detail"]["code"] == "too_large"


async def test_a_new_key_switches_the_old_one_off(flow: Pipeline) -> None:
    old = await script(flow)
    new = await script(flow)

    refused = await old.post({"ping": True}, 401)
    await new.post({"ping": True})
    await flow.do("DELETE", "/api/integrations/gmail", status=204)
    after = await new.post({"ping": True}, 401)

    assert refused["detail"]["code"] == after["detail"]["code"] == "invalid_signature"


async def test_a_rejection_closes_the_card_once_and_can_be_undone(
    flow: Pipeline, test_settings: Settings
) -> None:
    application_id = await flow.applied(company="Reject Co")
    sent = await script(flow)
    email = {
        "message_id": "m1",
        "from_domain": "reject.co",
        "subject": "Your application to Reject Co",
        "received_at": datetime.now(UTC).isoformat(),
        "text": "We regret to inform you that we will not be moving forward.",
    }

    first = await sent.post({"emails": [email]})
    again = await sent.post({"emails": [email]})

    assert (first["processed"], again["processed"]) == (1, 0)
    card = await flow.card(application_id)
    assert (card["stage"], card["closed_reason"], card["moved_by_gmail"]) == (
        "closed",
        "rejected",
        True,
    )
    detail = await flow.detail(application_id)
    assert detail["history"][0]["by"] == "Gmail"
    [stored] = (await status(flow))["emails"]
    assert stored["action"] == "auto_moved"
    async with owner_session(test_settings) as db:
        row = (await db.scalars(select(InboundEmail))).one()
    assert "regret" not in str(vars(row))
    await flow.do("POST", f"/api/events/{detail['history'][0]['event_id']}/undo")
    assert (await flow.card(application_id))["stage"] == "applied"


async def test_a_certain_invite_adds_the_round(flow: Pipeline) -> None:
    application_id = await flow.applied(company="Invite Co")
    sent = await script(flow)
    day = datetime.fromisoformat(in_days(5)).strftime("%d %B %Y")

    await sent.email(f"Invite Co would like to invite you to an interview on {day} at 3:00 PM IST.")

    card = await flow.card(application_id)
    assert card["stage"] == "interview"
    assert [(r["date"], r["time"], r["tz"]) for r in card["rounds"]] == [
        (in_days(5), "15:00", "Asia/Kolkata")
    ]


async def test_an_uncertain_invite_only_asks_the_owner(flow: Pipeline) -> None:
    application_id = await flow.applied(company="Vague Co")
    sent = await script(flow)

    await sent.email("Vague Co: we have scheduled your interview for next week.")

    card = await flow.card(application_id)
    assert (card["stage"], card["gmail_waiting"]) == ("applied", 1)
    today = await flow.me.get("/api/brief/today")
    assert "email" in [need["kind"] for need in today["needs"]]
    [stored] = (await status(flow))["emails"]
    await flow.do("POST", f"/api/integrations/gmail/emails/{stored['id']}/done", status=204)
    assert (await flow.card(application_id))["gmail_waiting"] == 0


async def test_an_unclear_reply_becomes_a_suggestion(flow: Pipeline, ai: ByPrompt) -> None:
    """FR-189: anything unclear only ever becomes a suggestion. No AI sees an email."""
    application_id = await flow.applied(company="Ask Co")
    sent = await script(flow)

    await sent.email("Hello from Ask Co. Could you share your notice period?")

    card = await flow.card(application_id)
    assert card["replied_at"] is None
    [stored] = (await status(flow))["emails"]
    assert (stored["action"], stored["proposal_status"]) == ("proposed", "pending")
    assert "notice period" not in json.dumps(stored["note"])
    await flow.do("POST", f"/api/proposals/{stored['proposal_id']}/approve")
    assert (await flow.card(application_id))["replied_at"] is not None
    assert ai.sent == []


async def test_a_reply_after_one_was_noted_waits_for_a_look(flow: Pipeline) -> None:
    await flow.applied(company="Again Co")
    sent = await script(flow)
    await sent.email("Hello from Again Co.")
    [first] = (await status(flow))["emails"]
    await flow.do("POST", f"/api/proposals/{first['proposal_id']}/approve")

    await sent.email("Following up, Again Co.")

    newest = (await status(flow))["emails"][0]
    assert (newest["action"], newest["proposal_id"]) == ("needs_look", None)


async def test_a_receipt_changes_nothing(flow: Pipeline) -> None:
    application_id = await flow.applied(company="Receipt Co")
    sent = await script(flow)

    await sent.email("Thank you for applying to Receipt Co. We will be in touch.")

    [stored] = (await status(flow))["emails"]
    assert (stored["action"], stored["proposal_id"]) == ("ignored", None)
    assert (await flow.card(application_id))["replied_at"] is None


async def test_two_matching_applications_ask_which(flow: Pipeline) -> None:
    company_id = await flow.me.company("Twin Co")
    cards = []
    for title in ("Frontend Developer", "Data Engineer"):
        job_id = await flow.me.job(title, company_id=company_id)
        await flow.do("POST", f"/api/jobs/{job_id}/applied")
        board = await flow.me.get("/api/applications")
        cards += [c["id"] for c in board["cards"] if c["job_id"] == str(job_id)]
    first, second = cards
    sent = await script(flow)

    await sent.email("We regret to inform you that Twin Co is not hiring for the role.")

    [stored] = (await status(flow))["emails"]
    assert stored["action"] == "needs_look"
    assert sorted(c["id"] for c in stored["choices"]) == sorted([first, second])
    await flow.do(
        "POST",
        f"/api/integrations/gmail/emails/{stored['id']}/choose",
        {"application_id": second},
        204,
    )
    [chosen] = (await status(flow))["emails"]
    assert (chosen["action"], chosen["application_id"]) == ("proposed", second)
    # Only a suggestion: nothing moved.
    assert (await flow.card(second))["stage"] == "applied"


async def test_a_job_alert_adds_private_jobs_marked_as_from_an_email(
    flow: Pipeline, test_settings: Settings
) -> None:
    sent = await script(flow)

    await sent.email(ALERT, "3 new jobs", from_domain="jobalerts.linkedin.com")
    await sent.email(ALERT, "Same jobs again", from_domain="jobalerts.linkedin.com")

    async with owner_session(test_settings) as db:
        [job] = (await db.scalars(select(Job).where(Job.title == "Frontend Developer"))).all()
        check = (await db.scalars(select(TrustCheck).where(TrustCheck.job_id == job.id))).one()
    assert job.added_by_user_id == flow.me.user_id
    assert job.url == "https://www.linkedin.com/jobs/view/4011223344"
    assert "Found in one alert email" in [s["label"] for s in check.signals]
    actions = [e["action"] for e in (await status(flow))["emails"]]
    assert actions == ["job_added", "job_added"]


async def test_an_unreadable_alert_is_pointed_out(flow: Pipeline) -> None:
    sent = await script(flow)

    await sent.email("https://www.naukri.com/job-listings-x-123456\n", from_domain="naukri.com")

    [stored] = (await status(flow))["emails"]
    assert stored["action"] == "needs_look"
    assert "layout may have changed" in stored["note"]


async def test_emails_that_match_nothing_are_ignored(flow: Pipeline) -> None:
    sent = await script(flow)

    await sent.email("We regret to inform you of a change.")

    [stored] = (await status(flow))["emails"]
    assert stored["action"] == "ignored"


async def test_old_email_facts_are_deleted_and_others_see_nothing(
    flow: Pipeline, test_settings: Settings
) -> None:
    sent = await script(flow)
    await sent.email("Nothing to match.")
    await make_user(test_settings, "other@example.com")
    other = await device(flow.me.client, "other@example.com")
    theirs = await flow.do("GET", "/api/integrations/gmail", headers=other.headers)
    assert (theirs["set_up"], theirs["emails"]) == (False, [])
    async with owner_session(test_settings) as db:
        await db.execute(
            update(InboundEmail).values(expires_at=datetime.now(UTC) - timedelta(days=1))
        )

    await flow.me.profile()
    await run_scheduled(
        flow.me.settings,
        "morning",
        transport=ByPrompt(),
        embedder=WordEmbedder(),
        say=lambda _: None,
        fetch_page=no_page,
    )

    assert (await status(flow))["emails"] == []
