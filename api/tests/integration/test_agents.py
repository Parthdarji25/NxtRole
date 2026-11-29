"""The application pack and research agents, and Studio (FR-128 to FR-139, FR-153,
FR-154). The AI and the web are stand-ins. E-43, E-44, E-45."""

import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text, update

from app.agents import framework
from app.ai.transport import RateLimited
from app.companies.detect import FetchPage
from app.config import Settings
from app.core.redis import create_redis
from app.db.models import AgentRun, Company, CompanyBrief, Document, Job
from app.db.session import set_current_user
from app.sources.safe_fetch import Page, fetch_failed
from tests.ai_helpers import ByPrompt
from tests.integration.factories import owner_session
from tests.integration.matching_world import World
from tests.integration.pipeline_helpers import Pipeline, pipeline, with_ai

GOOD: dict[str, Any] = {
    "bullets": [
        {"text": "Built web pages with React and TypeScript.", "facts": ["f2", "f3"]},
        {"text": "Worked as a Frontend Developer for 4 years.", "facts": ["f1", "f4"]},
    ],
    "note": "I build web pages with React and would like to help your team.",
    "why_role": "The role matches my React work.",
}
INVENTED: dict[str, Any] = {
    "bullets": [
        {"text": "Built web pages with React.", "facts": ["f2"]},
        {"text": "Ran Kubernetes clusters for 12 teams.", "facts": ["f2"]},
    ],
    "note": "I build web pages with React.",
    "why_role": "The role matches my React work.",
}


def yes(count: int) -> dict[str, Any]:
    return {
        "verdicts": [{"number": n, "supported": True, "reason": ""} for n in range(1, count + 1)]
    }


SITE = "https://www.acmelabs.in/careers"
HOME = (
    "<html><head><title>Careers at Acme</title>"
    '<meta name="description" content="Acme makes billing software for clinics."></head>'
    "<body><h1>Work with us</h1><p>Acme makes billing software for clinics.</p>"
    '<a href="/blog">Engineering blog</a></body></html>'
)
BLOG = (
    '<html><body><article><time datetime="2026-11-01">1 Nov</time>'
    "<h2>How we made billing faster</h2></article></body></html>"
)
PAGES: dict[str, tuple[str, str]] = {
    SITE: ("text/html", HOME),
    "https://www.acmelabs.in/blog": ("text/html", BLOG),
    "https://api.github.com/orgs/acmelabs": (
        "application/json",
        json.dumps({"login": "acmelabs", "blog": "https://acmelabs.in"}),
    ),
    "https://api.github.com/orgs/acmelabs/repos?sort=pushed&per_page=5&type=public": (
        "application/json",
        json.dumps(
            [
                {
                    "name": "billing-ui",
                    "description": "Screens",
                    "language": "TypeScript",
                    "pushed_at": "2026-11-20T00:00:00Z",
                    "html_url": "https://github.com/acmelabs/billing-ui",
                }
            ]
        ),
    ),
}


class Web:
    def __init__(self, pages: dict[str, tuple[str, str]] = PAGES) -> None:
        self.pages = pages
        self.read: list[str] = []

    async def __call__(self, url: str) -> Page:
        self.read.append(url)
        if url.startswith("https://hn.algolia.com/"):
            hits = [
                {
                    "title": "Acme opens its billing code",
                    "url": "https://www.acmelabs.in/news",
                    "objectID": "123",
                    "created_at": "2026-10-02T00:00:00Z",
                },
                {"title": "Another company", "url": "https://other.example", "objectID": "9"},
            ]
            return Page(url, "application/json", json.dumps({"hits": hits}))
        if url not in self.pages:
            raise fetch_failed()
        content_type, body = self.pages[url]
        return Page(url, content_type, body)


SUMMARY = {
    "what": "Billing software for clinics.",
    "quote": "Acme makes billing software for clinics.",
    "questions": [{"question": "Who uses the billing screens?"}],
}


async def clear_ai_pauses(me: World) -> None:
    """Forgets the provider's pause, but not the sign-in limits' own keys."""
    redis = create_redis(me.settings.redis_url.get_secret_value())
    async for key in redis.scan_iter("ai:*"):
        await redis.delete(key)
    await redis.aclose()


@pytest.fixture
def ai() -> ByPrompt:
    return ByPrompt(pack_write=GOOD, pack_judge=yes(4), company_summary=SUMMARY)


@pytest.fixture
def web() -> Web:
    return Web()


@pytest.fixture
async def flow(test_settings: Settings, ai: ByPrompt, web: FetchPage) -> AsyncIterator[Pipeline]:
    async with pipeline(with_ai(test_settings), ai, web) as made:
        await made.me.profile()
        async with owner_session(test_settings) as db:
            await db.execute(
                update(Company).where(Company.id == made.me.company_id).values(careers_url=SITE)
            )
        yield made


async def pack(flow: Pipeline, **job: Any) -> tuple[str, dict[str, Any]]:
    job_id = await flow.me.job(**job)
    started = await flow.do("POST", "/api/documents/pack", {"job_id": str(job_id)}, 202)
    detail = await flow.me.get(f"/api/documents/{started['document_id']}")
    return started["document_id"], detail


async def checkpoints(flow: Pipeline) -> int:
    async with owner_session(flow.me.settings) as db:
        return int(await db.scalar(text("SELECT count(*) FROM langgraph.checkpoints")) or 0)


async def needs(flow: Pipeline) -> list[str]:
    today = await flow.me.get("/api/brief/today")
    return [need["kind"] for need in today["needs"]]


async def test_a_pack_waits_for_approval_and_blanks_block_it(flow: Pipeline, ai: ByPrompt) -> None:
    document_id, detail = await pack(flow)

    assert (detail["status"], detail["run"]["status"]) == ("draft", "waiting_approval")
    assert [b["text"] for b in detail["body"]["bullets"]] == [b["text"] for b in GOOD["bullets"]]
    assert detail["checks"]["invented"] == 0
    assert detail["blanks"] == ["[1]", "[2]"]
    labels = [blank["label"] for blank in detail["body"]["blanks"]]
    assert labels == ["Your notice period", "Your expected CTC"]
    assert detail["body"]["research"]["what"] == "Billing software for clinics."
    assert detail["keywords"]["percent"] > 0
    assert await checkpoints(flow) > 0
    # Nothing personal was sent as it is.
    assert "Meera" not in ai.everything_sent()
    # Today says it waits.
    assert "pack" in await needs(flow)

    blocked = await flow.do(
        "POST", f"/api/documents/{document_id}/approve", {"version": detail["version"]}, 409
    )
    assert blocked["detail"]["blanks"] == ["[1]", "[2]"]

    body = detail["body"]
    answers = [
        a | {"answer": {"[1]": "30 days", "[2]": "₹20 lakh"}.get(a["answer"], a["answer"])}
        for a in body["answers"]
    ]
    await flow.do(
        "PUT",
        f"/api/documents/{document_id}",
        {
            "version": detail["version"],
            "body": {"bullets": body["bullets"], "note": body["note"], "answers": answers},
        },
    )
    filled = await flow.me.get(f"/api/documents/{document_id}")
    assert (filled["blanks"], filled["made_by"]) == ([], "you")
    approved = await flow.do(
        "POST", f"/api/documents/{document_id}/approve", {"version": filled["version"]}
    )
    again = await flow.do(
        "POST",
        f"/api/documents/{document_id}/approve",
        {"version": filled["version"] + 1},
    )

    done = await flow.me.get(f"/api/documents/{document_id}")
    assert (done["status"], done["run"]["status"]) == ("approved", "done")
    assert "pack" not in await needs(flow)
    assert again["event_id"] is None
    assert await checkpoints(flow) == 0
    await flow.do("POST", f"/api/events/{approved['event_id']}/undo")
    assert (await flow.me.get(f"/api/documents/{document_id}"))["status"] == "draft"


async def test_pack_blank_and_failed_claims(flow: Pipeline, ai: ByPrompt) -> None:
    """E-43: an invented skill and number are rewritten twice, then removed."""
    ai.answers["pack_write"] = [INVENTED]
    ai.answers["pack_judge"] = [yes(3)]

    _, detail = await pack(flow)

    assert [b["text"] for b in detail["body"]["bullets"]] == ["Built web pages with React."]
    checks = detail["checks"]
    assert (checks["rewrites"], checks["removed"], checks["invented"]) == (2, 1, 0)
    assert "Kubernetes" in checks["removed_lines"][0]["why"]
    assert "12" in checks["removed_lines"][0]["why"]
    assert len(ai.asked("pack_write")) == 3
    # The second try is told what failed.
    assert "Kubernetes" in ai.asked("pack_write")[1].user


async def test_the_second_model_can_reject_a_line(flow: Pipeline, ai: ByPrompt) -> None:
    refuse = {
        "verdicts": [
            {"number": 1, "supported": False, "reason": "The facts do not say pages."},
            {"number": 2, "supported": True, "reason": ""},
            {"number": 3, "supported": True, "reason": ""},
            {"number": 4, "supported": True, "reason": ""},
        ]
    }
    ai.answers["pack_judge"] = [refuse]

    _, detail = await pack(flow)

    assert len(detail["body"]["bullets"]) == 1
    assert detail["checks"]["removed_lines"][0]["why"] == "The facts do not say pages."


async def test_a_pack_waits_for_the_ai_and_resumes_where_it_stopped(
    flow: Pipeline, ai: ByPrompt, web: Web
) -> None:
    """E-44."""
    # Both models of the chain are out of allowance.
    ai.answers["pack_write"] = [RateLimited(3600), RateLimited(3600), GOOD]
    document_id, detail = await pack(flow)
    assert (detail["status"], detail["run"]["status"]) == ("making", "queued")
    assert detail["run"]["problem"]
    pages_read = len(web.read)
    # The provider's pause is over.
    await clear_ai_pauses(flow.me)

    await flow.do("POST", f"/api/documents/{document_id}/retry", status=202)

    detail = await flow.me.get(f"/api/documents/{document_id}")
    assert (detail["status"], detail["run"]["status"]) == ("draft", "waiting_approval")
    assert detail["run"]["problem"] is None
    # The research done before is not repeated.
    assert len(web.read) == pages_read


async def test_agent_resumes_after_restart(flow: Pipeline, ai: ByPrompt, web: Web) -> None:
    """E-44: a run cut off in the middle is shown as waiting and carries on."""
    ai.answers["pack_write"] = [RateLimited(3600), RateLimited(3600), GOOD]
    document_id, detail = await pack(flow)
    run_id = uuid.UUID(detail["run"]["id"])
    pages_read = len(web.read)
    await clear_ai_pauses(flow.me)
    # As if the server had stopped while it was working, an hour ago.
    async with owner_session(flow.me.settings) as db:
        await db.execute(
            update(AgentRun)
            .where(AgentRun.id == run_id)
            .values(status="running", claimed_at=datetime.now(UTC) - timedelta(hours=1))
        )

    cut_off = await flow.me.get(f"/api/documents/{document_id}")
    await flow.do("POST", f"/api/documents/{document_id}/retry", status=202)
    done = await flow.me.get(f"/api/documents/{document_id}")

    assert cut_off["run"]["status"] == "queued"
    assert cut_off["run"]["problem"] == framework.STOPPED
    assert (done["status"], done["run"]["status"]) == ("draft", "waiting_approval")
    assert len(web.read) == pages_read


async def test_one_pack_a_job_and_never_for_a_risky_one(flow: Pipeline) -> None:
    """E-45."""
    job_id = await flow.me.job()
    first = await flow.do("POST", "/api/documents/pack", {"job_id": str(job_id)}, 202)
    second = await flow.do("POST", "/api/documents/pack", {"job_id": str(job_id)}, 202)
    assert first["document_id"] == second["document_id"]
    async with owner_session(flow.me.settings) as db:
        assert len((await db.scalars(select(Document))).all()) == 1

    risky = await flow.me.job(level="risky")
    refused = await flow.do("POST", "/api/documents/pack", {"job_id": str(risky)}, 409)
    assert refused["detail"]["code"] == "risky_job"


async def test_a_closed_job_is_shown_as_closed_before_approval(flow: Pipeline) -> None:
    document_id, _ = await pack(flow)
    async with owner_session(flow.me.settings) as db:
        await db.execute(update(Job).values(closed_at=text("now()")))

    detail = await flow.me.get(f"/api/documents/{document_id}")

    assert detail["job"]["closed"] is True


async def test_rewriting_does_not_silently_replace_my_edits(flow: Pipeline, ai: ByPrompt) -> None:
    document_id, detail = await pack(flow)
    body = detail["body"]
    mine = {"bullets": body["bullets"], "note": "My own words.", "answers": body["answers"]}
    await flow.do(
        "PUT", f"/api/documents/{document_id}", {"version": detail["version"], "body": mine}
    )
    version = detail["version"] + 1
    path = f"/api/documents/{document_id}/rewrite"

    refused = await flow.do("POST", path, {"version": version, "tone": "brief"}, 409)
    assert refused["detail"]["code"] == "edited_by_you"
    await flow.do("POST", path, {"version": version, "tone": "brief", "replace_edits": True})

    after = await flow.me.get(f"/api/documents/{document_id}")
    assert (after["tone"], after["made_by"], after["current"]) == ("brief", "ai", 3)
    assert "Tone: brief" in ai.asked("pack_write")[-1].user
    assert len(after["versions"]) == 3


async def test_a_run_that_spends_all_its_tokens_stops(
    flow: Pipeline, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(framework, "MOST_TOKENS", 0)

    _, detail = await pack(flow)

    assert (detail["status"], detail["run"]["status"]) == ("failed", "failed")
    assert detail["run"]["problem"] == framework.OUT_OF_TOKENS


async def test_research_names_its_sources_and_what_it_did_not_find(
    flow: Pipeline, ai: ByPrompt, web: Web
) -> None:
    company = flow.me.company_id
    await flow.me.job(description_text="We use React, TypeScript and PostgreSQL here.")

    await flow.do("POST", f"/api/companies/{company}/research", status=202)
    view = await flow.me.get(f"/api/companies/{company}/brief")

    brief = view["brief"]
    assert brief["what"]["quote"] == "Acme makes billing software for clinics."
    assert {"name": "React", "count": 1} in brief["stack"]
    assert [r["name"] for r in brief["open_source"]] == ["billing-ui"]
    assert [item["title"] for item in brief["recent"]] == [
        "How we made billing faster",
        "Acme opens its billing code",
    ]
    assert brief["not_found"] == []
    assert [s["label"] for s in view["sources"]] == [
        "Careers page",
        "Blog or news page",
        "GitHub",
        "Hacker News",
    ]
    assert view["tool_calls"] == 5
    assert view["stale"] is False
    # Public pages only: nothing about the owner was sent.
    assert "React" not in ai.asked("company_summary")[0].system
    assert "Meera" not in ai.everything_sent()


async def test_research_ignores_a_namesake_and_says_not_found(flow: Pipeline, web: Web) -> None:
    web.pages = {
        "https://api.github.com/orgs/acmelabs": (
            "application/json",
            json.dumps({"login": "acmelabs", "blog": "https://another-acme.com"}),
        )
    }
    company = flow.me.company_id

    await flow.do("POST", f"/api/companies/{company}/research", status=202)
    view = await flow.me.get(f"/api/companies/{company}/brief")

    assert view["brief"]["open_source"] == []
    assert "What they build" in view["brief"]["not_found"]
    assert "Open-source work" in view["brief"]["not_found"]
    async with owner_session(flow.me.settings) as db:
        assert len((await db.scalars(select(CompanyBrief))).all()) == 1


async def test_a_brief_older_than_a_week_is_marked_old(flow: Pipeline) -> None:
    """E-54."""
    company = flow.me.company_id
    await flow.do("POST", f"/api/companies/{company}/research", status=202)
    async with owner_session(flow.me.settings) as db:
        await db.execute(
            update(CompanyBrief)
            .where(CompanyBrief.company_id == company)
            .values(made_at=datetime.now(UTC) - timedelta(days=8))
        )

    old = await flow.me.get(f"/api/companies/{company}/brief")
    await flow.do("POST", f"/api/companies/{company}/research", status=202)
    new = await flow.me.get(f"/api/companies/{company}/brief")

    assert (old["stale"], new["stale"]) == (True, False)


async def test_a_message_draft_uses_only_known_numbers(flow: Pipeline, ai: ByPrompt) -> None:
    application_id = await flow.to_offer("Offer Co")
    ai.answers["draft"] = [
        {"subject": "About the offer", "body": "Could the fixed pay be ₹25 lakh? [Your name]"},
        {"subject": "About the offer", "body": "Could ₹19 L fixed be higher? [Your name]"},
    ]
    new = {"kind": "negotiation", "application_id": application_id}

    refused = await flow.do("POST", "/api/documents", new, 502)
    made = await flow.do("POST", "/api/documents", new, 201)

    assert refused["detail"]["code"] == "claims_unchecked"
    detail = await flow.me.get(f"/api/documents/{made['document_id']}")
    assert detail["blanks"] == ["[Your name]"]
    listed = await flow.me.get("/api/documents")
    assert [d["kind"] for d in listed["documents"]] == ["negotiation"]
    early = await flow.do("POST", f"/api/documents/{made['document_id']}/sent", {"version": 1}, 409)
    assert early["detail"]["code"] == "not_approved"
    # Editing changes the words; what the draft was asked to answer is kept.
    mine = {"subject": "My offer", "body": "Could we talk?"}
    path = f"/api/documents/{made['document_id']}"
    await flow.do("PUT", path, {"version": detail["version"], "body": mine})
    edited = await flow.me.get(path)
    assert edited["body"] == mine | {"context": ""}


async def test_studio_lists_what_waits_elsewhere(flow: Pipeline) -> None:
    quiet = await flow.applied(company="Quiet Co")
    await flow.sent_days_ago(quiet, 7)

    listed = await flow.me.get("/api/documents")

    assert [w["title"] for w in listed["waiting"]] == ["Follow-up to Quiet Co"]


async def test_the_owner_can_switch_overnight_packs_off(flow: Pipeline) -> None:
    assert (await flow.me.get("/api/settings/agents"))["overnight_packs"] is True

    saved = await flow.do("PUT", "/api/settings/agents", {"overnight_packs": False, "version": 0})
    assert saved["agents"]["overnight_packs"] is False
    await flow.do("POST", f"/api/events/{saved['event_id']}/undo")

    assert (await flow.me.get("/api/settings/agents"))["overnight_packs"] is True


async def test_runs_are_private(flow: Pipeline, test_settings: Settings) -> None:
    await pack(flow)
    async with owner_session(test_settings) as db:
        [run] = (await db.scalars(select(AgentRun))).all()
    assert run.kind == "pack"
    async with flow.me.sessions.begin() as db:
        await set_current_user(db, uuid.uuid4())
        count = await db.scalar(text("SELECT count(*) FROM langgraph.checkpoints"))
    assert count == 0
