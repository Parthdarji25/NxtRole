"""The resume builder (FR-140 to FR-146), interview preparation and the mock interview
(FR-148 to FR-156), and overnight packs (FR-135). The AI is a stand-in."""

from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import select, text

from app.ai.transport import RateLimited
from app.config import Settings
from app.db.models import AgentRun, Document
from app.worker.command import run_scheduled
from tests.ai_helpers import ByPrompt
from tests.files_helpers import pdf
from tests.integration.factories import owner_session
from tests.integration.pipeline_helpers import Pipeline, in_days, pipeline, with_ai
from tests.integration.test_agents import GOOD, SUMMARY, Web, yes
from tests.matching_helpers import WordEmbedder
from tests.source_helpers import recorded

SCORE = {
    "score": 88,
    "reasons": [
        {"kind": "good", "point": "React fits.", "quote": "React and TypeScript"},
        {"kind": "good", "point": "Years fit.", "quote": "three to five years"},
        {"kind": "good", "point": "Pune fits.", "quote": "based in Pune"},
    ],
    "missing_skills": [],
}
POST = "We use React and TypeScript. You will build accessible pages and write tests."


@pytest.fixture
def ai() -> ByPrompt:
    return ByPrompt(
        pack_write=GOOD,
        pack_judge=yes(4),
        company_summary=SUMMARY,
        resume_review={
            "suggestions": [
                {
                    "before": "Frontend Developer with 4 years of experience.",
                    "after": "Frontend Developer building React pages for 4 years.",
                    "why": "Names the skill.",
                },
                {
                    "before": "Frontend Developer with 4 years of experience.",
                    "after": "Led 20 engineers on Kubernetes.",
                    "why": "Invented.",
                },
            ]
        },
        predict_questions={
            "questions": [
                {
                    "question": "How do you make a page accessible?",
                    "why": "The post asks for it.",
                    "quote": "build accessible pages",
                },
                {"question": "Invented?", "why": "x", "quote": "not in the post at all"},
            ]
        },
        mock_feedback={
            "rating": "ok",
            "heard": "Clear but short.",
            "improve": "Add an example.",
            "better": "I would start with semantic HTML. [Your example]",
        },
    )


@pytest.fixture
async def flow(test_settings: Settings, ai: ByPrompt) -> AsyncIterator[Pipeline]:
    async with pipeline(with_ai(test_settings), ai, Web({})) as made:
        await made.me.profile()
        yield made


async def test_the_resume_starts_from_the_approved_facts(flow: Pipeline) -> None:
    page = await flow.me.get("/api/resume")

    assert (page["id"], page["has_profile"], page["title"]) == (None, True, "Master resume")
    body = page["body"]
    assert body["contact"]["name"] == "Meera Iyer"
    assert body["skills"] == ["React", "TypeScript"]
    assert body["headline"] == "Frontend Developer"
    assert body["summary"] == "Frontend Developer with 4 years of experience."
    fixes = [c["label"] for c in page["ats"]["checks"] if not c["ok"]]
    assert "Education section" in fixes
    assert 0 < page["ats"]["score"] < 100


async def test_resume_versions_blanks_keywords_and_downloads(flow: Pipeline) -> None:
    job = await flow.applied()
    card = await flow.card(job)
    body = (await flow.me.get("/api/resume"))["body"]
    body["experience"][0]["bullets"] = ["Cut load time by [N]% & improved C# checks."]

    made = await flow.do(
        "POST",
        "/api/resume",
        {"title": "For Acme", "body": body, "job_id": card["job_id"]},
        201,
    )
    page = await flow.me.get("/api/resume", id=made["document_id"])
    assert page["blanks"] == ["[N]"]
    assert sorted(page["keywords"]["present"]) == ["React", "TypeScript"]
    assert "Accessibility" in page["keywords"]["missing"]
    refused = await flow.do("GET", f"/api/resume/{made['document_id']}/tex", status=409)
    assert refused["detail"]["code"] == "blocked_placeholders"

    body["experience"][0]["bullets"] = ["Cut load time by 30% & improved C# checks."]
    await flow.do("PUT", f"/api/documents/{made['document_id']}", {"version": 1, "body": body})
    tex = await flow.me.call("GET", f"/api/resume/{made['document_id']}/tex")
    assert tex.status_code == 200, tex.text
    assert r"Cut load time by 30\% \& improved C\# checks." in tex.text
    assert "attachment" in tex.headers["content-disposition"]
    assert (await flow.me.get("/api/documents"))["documents"] == []


async def test_review_suggestions_stay_inside_the_facts(flow: Pipeline, ai: ByPrompt) -> None:
    job = await flow.applied()
    card = await flow.card(job)
    body = (await flow.me.get("/api/resume"))["body"]
    made = await flow.do("POST", "/api/resume", {"title": "Master", "body": body}, 201)

    review = await flow.do(
        "POST", f"/api/resume/{made['document_id']}/review?job_id={card['job_id']}"
    )

    assert [s["after"] for s in review["suggestions"]] == [
        "Frontend Developer building React pages for 4 years."
    ]
    assert review["left_out"] == 1
    assert "Meera" not in ai.everything_sent()


async def test_a_pdf_shows_what_a_program_reads(flow: Pipeline) -> None:
    lines = [
        "Meera Iyer",
        "meera.iyer@example.com  +91 98765 43210",
        "Summary",
        "Frontend developer who builds pages people can use.",
        "Skills",
        "React, TypeScript, CSS and testing of web pages for many years.",
        "Experience",
        "Frontend Developer at a studio since January 2024, building dashboards.",
    ]
    data = pdf(chr(10).join(lines))
    response = await flow.me.call(
        "PUT", "/api/resume/parse", content=data, headers={"Content-Type": "application/pdf"}
    )

    assert response.status_code == 200, response.text
    parsed = response.json()
    assert parsed["headings"] == ["summary", "skills", "experience"]
    assert (parsed["email_found"], parsed["phone_found"]) == (True, True)


async def test_without_a_profile_the_resume_waits(test_settings: Settings, ai: ByPrompt) -> None:
    async with pipeline(with_ai(test_settings), ai) as bare:
        page = await bare.me.get("/api/resume")
        assert page["has_profile"] is False
        refused = await bare.do("POST", "/api/resume", {"title": "x", "body": page["body"]}, 409)
        assert refused["detail"]["code"] == "profile_not_approved"


async def test_prepare_gathers_what_is_known(flow: Pipeline, ai: ByPrompt) -> None:
    application = await flow.applied(company="Interview Co")
    for number in range(3):
        await flow.me.job(
            salary_min_inr=1_000_000 + number * 200_000,
            salary_max_inr=1_400_000 + number * 200_000,
        )
    await flow.add_round(application, days=3)
    await flow.do(
        "POST",
        "/api/interview-logs",
        {
            "company": "interview co",
            "held_on": in_days(0),
            "questions": ["What is the event loop?"],
        },
        201,
    )

    listed = await flow.me.get("/api/prepare")
    [interview] = listed["interviews"]
    assert (interview["company"], interview["number"]) == ("Interview Co", 1)

    page = await flow.me.get(f"/api/prepare/{application}")
    assert page["company_view"]["brief"] is None
    assert [q["question"] for q in page["asked"]] == ["What is the event loop?"]
    assert page["salary"]["count"] == 3
    assert page["salary"]["median"] == 1_400_000
    assert page["predicted"] == []

    async with owner_session(flow.me.settings) as db:
        await db.execute(text("UPDATE jobs SET description_text = :post"), {"post": POST})
    predicted = await flow.do("POST", f"/api/prepare/{application}/predict")
    assert predicted["questions"] == 1
    saved = await flow.do(
        "PUT", f"/api/prepare/{application}/plan", {"done": ["company", "company"]}
    )
    assert saved["done"] == ["company"]
    page = await flow.me.get(f"/api/prepare/{application}")
    assert page["predicted"][0]["question"] == "How do you make a page accessible?"
    assert page["done"] == ["company"]


async def test_the_mock_interview_keeps_answers_and_gives_feedback(
    flow: Pipeline, ai: ByPrompt
) -> None:
    application = await flow.applied()
    started = await flow.do(
        "POST",
        "/api/mock-interviews",
        {"application_id": application, "question": "Why us?"},
        201,
    )
    mock = await flow.me.get(f"/api/mock-interviews/{started['mock_id']}")
    assert mock["questions"][0] == "Why us?"
    assert len(mock["questions"]) == 7

    path = f"/api/mock-interviews/{started['mock_id']}/answer"
    answered = await flow.do("POST", path, {"index": 0, "answer": "I like it.", "version": 1})
    assert answered["answers"][0]["feedback"]["rating"] == "ok"
    await flow.do("POST", path, {"index": 0, "answer": "x", "version": 1}, 409)
    await flow.do("POST", path, {"index": 19, "answer": "x", "version": 2}, 404)

    ai.answers["mock_feedback"] = [RateLimited(3600)]
    await flow.do("POST", path, {"index": 1, "answer": "Kept.", "version": 2}, 503)
    mock = await flow.me.get(f"/api/mock-interviews/{started['mock_id']}")
    # The words typed are not lost when the AI is busy.
    assert mock["answers"][-1] == {"index": 1, "answer": "Kept.", "feedback": None}
    assert (await flow.me.get(f"/api/prepare/{application}"))["mock_id"] == started["mock_id"]


class Boards:
    """The recorded board, so that a morning run has a watched company to read."""

    async def get_json(self, url: str) -> Any:
        return recorded("greenhouse", "groww")


async def test_the_morning_run_drafts_packs_once(
    test_settings: Settings,
) -> None:
    settings = with_ai(test_settings)
    ai = ByPrompt(
        job_score=SCORE,
        pack_write=GOOD,
        pack_judge=yes(4),
        trust_description={
            "specific": True,
            "reason": "x",
        },
    )
    async with pipeline(settings, ai) as flow:
        await flow.me.profile()
        for number in range(4):
            await flow.me.job(f"Frontend Developer {number}")

        for _ in range(2):
            status = await run_scheduled(
                settings,
                "morning",
                boards=Boards(),
                transport=ai,
                embedder=WordEmbedder(),
                fetch_page=Web({}),
                say=lambda _: None,
            )
            assert status == 0

        async with owner_session(settings) as db:
            packs = (await db.scalars(select(Document))).all()
            runs = (await db.scalars(select(AgentRun).where(AgentRun.kind == "pack"))).all()
        assert len(packs) == 3
        assert {pack.status for pack in packs} == {"draft"}
        assert {run.status for run in runs} == {"waiting_approval"}
        listed = await flow.me.get("/api/documents")
        assert len(listed["documents"]) == 3
