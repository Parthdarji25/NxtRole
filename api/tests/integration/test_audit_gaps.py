"""Requirements the Phase 13 audit found without a screen or a test: the people and company
on a job (FR-040, FR-041, FR-094), unseen Gmail moves (FR-103), agent switches (FR-196),
menu counts (FR-208, FR-210), alert sightings (FR-044), research before interviews
(FR-149), coach comparisons (FR-122) and the trace link (FR-198)."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import select, update

from app.config import Settings
from app.db.models import (
    AgentRun,
    Company,
    CompanyBrief,
    Contact,
    Job,
    JobSighting,
    Notification,
)
from app.jobs.manual import draft_of
from app.jobs.schemas import AddJob
from app.worker.command import run_scheduled
from tests.ai_helpers import ByPrompt, FakeTransport
from tests.integration.factories import owner_session
from tests.integration.pipeline_helpers import (
    Pipeline,
    pipeline,
    with_ai,
    with_integrations,
)
from tests.integration.test_gmail import Script, script
from tests.integration.test_network import CSV
from tests.integration.test_today import scored
from tests.integration.test_worker import Boards, Push, no_page
from tests.matching_helpers import WordEmbedder
from tests.source_helpers import recorded

SWITCHES = ("discovery", "radar", "inbox", "research", "follow_ups", "overnight_packs")
REJECTION = "We regret to inform you that we will not be moving forward."


@pytest.fixture
async def flow(test_settings: Settings) -> AsyncIterator[Pipeline]:
    async with pipeline(with_integrations(with_ai(test_settings)), ByPrompt()) as made:
        yield made


async def switch(flow: Pipeline, **values: bool) -> None:
    now = await flow.me.get("/api/settings/agents")
    body = {name: values.get(name, now[name]) for name in SWITCHES}
    await flow.do("PUT", "/api/settings/agents", body | {"version": now["version"]})


async def import_contacts(flow: Pipeline) -> None:
    response = await flow.me.client.put(
        "/api/contacts/import",
        content=CSV,
        headers=flow.me.device.headers | {"content-type": "text/csv"},
    )
    assert response.status_code == 200, response.text


async def test_a_job_shows_who_you_know_and_the_company(flow: Pipeline) -> None:
    job_id = await flow.me.job("Frontend Developer")
    await scored(flow.me, "Backend Developer", 91)
    await import_contacts(flow)

    job = await flow.me.get(f"/api/jobs/{job_id}")

    assert [person["name"] for person in job["people"]] == ["Test Alpha"]
    assert "alpha@example.com" not in str(job)
    company = job["company_info"]
    assert company["alerts_on"] is True
    assert [(role["title"], role["score"]) for role in company["roles"]] == [
        ("Backend Developer", 91)
    ]

    await flow.do("PATCH", f"/api/company-watches/{company['watch_id']}", {"alerts_on": False})
    assert (await flow.me.get(f"/api/jobs/{job_id}"))["company_info"]["alerts_on"] is False


async def test_a_gmail_move_is_listed_until_seen(flow: Pipeline) -> None:
    application_id = await flow.applied(company="Moved Co")
    sent: Script = await script(flow)
    await sent.email(REJECTION, "Your application to Moved Co")

    [move] = (await flow.me.get("/api/applications"))["gmail_moves"]

    assert (move["company"], move["stage"], move["application_id"]) == (
        "Moved Co",
        "closed",
        application_id,
    )
    await flow.do("POST", f"/api/integrations/gmail/emails/{move['email_id']}/done", status=204)
    assert (await flow.me.get("/api/applications"))["gmail_moves"] == []


async def test_an_undone_gmail_move_is_not_listed(flow: Pipeline) -> None:
    application_id = await flow.applied(company="Undone Co")
    sent = await script(flow)
    await sent.email(REJECTION, "Your application to Undone Co")
    [line, *_] = (await flow.detail(application_id))["history"]

    await flow.do("POST", f"/api/events/{line['event_id']}/undo")

    assert (await flow.me.get("/api/applications"))["gmail_moves"] == []


async def test_with_the_inbox_switched_off_emails_are_left_alone(flow: Pipeline) -> None:
    application_id = await flow.applied(company="Quiet Co")
    sent = await script(flow)
    await switch(flow, inbox=False)

    answer = await sent.email(REJECTION, "Your application to Quiet Co")

    assert (answer["processed"], answer["query"]) == (0, "label:nxtrole-switched-off")
    assert (await flow.me.get("/api/integrations/gmail"))["emails"] == []
    assert (await flow.card(application_id))["stage"] == "applied"


async def test_the_menu_counts_what_waits(flow: Pipeline) -> None:
    empty = await flow.me.get("/api/counts")
    application_id = await flow.applied(company="Count Co")
    await flow.sent_days_ago(application_id, 8)
    interview = await flow.applied(company="Soon Co")
    await flow.add_round(interview, days=3)

    found = await flow.me.get("/api/counts")

    assert set(empty.values()) == {0}
    assert (found["follow_ups"], found["prepare"], found["today"] >= 1) == (1, 1, True)


async def scheduled(
    flow: Pipeline, settings: Settings, kind: str, boards: Boards | None = None
) -> list[str]:
    lines: list[str] = []

    status = await run_scheduled(
        settings,
        "radar" if kind == "radar" else "morning",
        boards=boards or Boards(),
        transport=FakeTransport({"score": 50, "reasons": [], "missing_skills": []}),
        embedder=WordEmbedder(),
        pusher=Push(),
        now=datetime.now(UTC),
        say=lines.append,
        fetch_page=no_page,
    )
    assert status == 0, lines
    return lines


async def test_switched_off_agents_do_nothing_in_the_morning(
    flow: Pipeline, test_settings: Settings
) -> None:
    late = await flow.applied(company="Late Co")
    await flow.sent_days_ago(late, 8)
    soon = await flow.applied(company="Interview Co")
    await flow.add_round(soon, days=3)
    async with owner_session(test_settings) as db:
        company = (await db.scalars(select(Company).where(Company.name == "Acme Labs"))).one()
        company.feed_kind, company.feed_token = "greenhouse", "groww"
    await switch(flow, discovery=False, follow_ups=False, research=False, radar=False)
    boards = Boards()
    boards.data = recorded("greenhouse", "groww")

    await scheduled(flow, with_ai(test_settings), "morning", boards)

    async with owner_session(test_settings) as db:
        kinds = [n.kind for n in (await db.scalars(select(Notification))).all()]
        [run] = (await db.scalars(select(AgentRun).where(AgentRun.kind == "morning"))).all()
        research = (await db.scalars(select(AgentRun).where(AgentRun.kind == "research"))).all()
    assert "follow_up" not in kinds
    assert (run.counts["new_jobs"], run.counts["boards"], "signals" in run.counts) == (0, 0, False)
    assert research == []


async def test_an_interview_coming_gets_its_company_researched(
    flow: Pipeline, test_settings: Settings
) -> None:
    soon = await flow.applied(company="Research Co")
    await flow.add_round(soon, days=3)

    await scheduled(flow, with_ai(test_settings), "radar")
    await scheduled(flow, with_ai(test_settings), "radar")

    async with owner_session(test_settings) as db:
        runs = (await db.scalars(select(AgentRun).where(AgentRun.kind == "research"))).all()
        briefs = (await db.scalars(select(CompanyBrief))).all()
    assert len(runs) == 1
    assert len(briefs) == 1


async def test_an_alert_for_a_job_already_known_adds_where_else_it_is_listed(
    flow: Pipeline, test_settings: Settings
) -> None:
    wanted = AddJob(title="Frontend Developer", company="Acme Labs", location="Bengaluru, India")
    fingerprint = draft_of(wanted, datetime.now(UTC)).fingerprint
    on_a_board = await flow.me.job("Frontend Developer", fingerprint=fingerprint)
    sent = await script(flow)
    alert = """Frontend Developer
Acme Labs
Bengaluru, India
View job: https://www.linkedin.com/jobs/view/4011223344?trk=x
"""

    await sent.email(alert, "Jobs for you", from_domain="linkedin.com")
    await sent.email(alert, "Jobs for you", from_domain="linkedin.com")

    async with owner_session(test_settings) as db:
        [job] = (await db.scalars(select(Job).where(Job.title == "Frontend Developer"))).all()
        [seen] = (await db.scalars(select(JobSighting).where(JobSighting.job_id == job.id))).all()
    assert job.id == on_a_board
    assert seen.url == "https://www.linkedin.com/jobs/view/4011223344"


async def test_the_coach_compares_referrals_and_packs(
    flow: Pipeline, test_settings: Settings
) -> None:
    await import_contacts(flow)
    async with owner_session(test_settings) as db:
        await db.execute(
            update(Contact)
            .where(Contact.company_name == "Acme Labs Pvt Ltd")
            .values(asked_at=datetime.now(UTC) - timedelta(days=1))
        )
    # At the company of the person asked.
    await flow.applied("Referred Developer")
    for number in range(4):
        await flow.applied(f"Developer {number}", company=f"Group Co {number}")

    coach = await flow.me.get("/api/progress/coach")

    rows = {section["title"].split(":")[0]: section["rows"] for section in coach["sections"]}
    assert [(row["label"], row["total"]) for row in rows["Referrals"]] == [
        ("Asked someone there", 1),
        ("No referral ask", 4),
    ]
    assert [row["total"] for row in rows["Application packs"]] == [0, 5]


async def test_without_tracing_there_is_no_trace_link(flow: Pipeline) -> None:
    assert (await flow.me.get("/api/settings/ai"))["traces_url"] is None


async def test_the_trace_link_shows_when_tracing_is_on(test_settings: Settings) -> None:
    traced = test_settings.model_copy(
        update={
            "langfuse_public_key": "pk-test",
            "langfuse_secret_key": SecretStr("sk-test"),
            "langfuse_host": "https://cloud.langfuse.com",
        }
    )
    async with pipeline(traced) as on:
        assert (await on.me.get("/api/settings/ai"))["traces_url"] == "https://cloud.langfuse.com"
