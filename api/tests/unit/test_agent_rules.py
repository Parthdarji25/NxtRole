"""The rules code applies around the agents: claim checks, tool budgets, reading pages,
the finder, the resume checks and the LaTeX file."""

import asyncio

import pytest

from app.agents import checks, framework, pack, research, web
from app.companies.detect import detect
from app.core import skills
from app.prepare.service import mock_questions, significant
from app.resume import ats, tex
from app.resume.schemas import Contact, Experience, ResumeText
from app.sources.base import BoardNotFound
from app.sources.safe_fetch import Page

FACTS = ["Frontend Developer at Lantern (Jan 2024 - Present)", "React", "4 years"]


@pytest.mark.parametrize(
    "claim",
    [
        "Built React screens for 4 years.",
        "Frontend Developer since 2024.",
        "Excited to help [Their team].",
        "Worked with [NAME_1] on React.",
    ],
)
def test_claims_from_the_facts_pass(claim: str) -> None:
    assert checks.problems(claim, FACTS) == []


@pytest.mark.parametrize(
    ("claim", "word"),
    [
        ("Cut load time by 40%.", "40"),
        ("Led 12 engineers.", "12"),
        ("Ran Kubernetes.", "Kubernetes"),
        ("Built GraphQL APIs.", "GraphQL"),
        ("See https://me.example", "address"),
        ("Write to a@b.in", "address"),
    ],
)
def test_invented_numbers_skills_and_addresses_fail(claim: str, word: str) -> None:
    assert word in " ".join(checks.problems(claim, FACTS))


def test_skills_are_found_by_name_and_not_inside_other_words() -> None:
    assert skills.found_in("We use ReactJS, Node js and postgres.") == [
        "React",
        "Node.js",
        "PostgreSQL",
    ]
    assert skills.found_in("Reactive thinking and an express delivery.") == []
    assert skills.found_in("Java and JavaScript") == ["JavaScript", "Java"]


async def test_a_run_stops_at_its_tool_budget() -> None:
    meter = framework.Meter()

    async def tool() -> str:
        return "ok"

    results = [await meter.tool(f"t{n}", tool, str) for n in range(8)]

    assert results.count("ok") == framework.MOST_TOOL_CALLS
    assert meter.tool_calls == framework.MOST_TOOL_CALLS
    assert meter.steps[-1]["summary"] == "Skipped: no tool calls left."


async def test_a_slow_or_broken_tool_gives_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(framework, "TOOL_SECONDS", 0.01)
    meter = framework.Meter()

    async def slow() -> str:
        await asyncio.sleep(1)
        return "late"

    async def broken() -> str:
        raise ValueError("secret words")

    assert await meter.tool("slow", slow, str) is None
    assert await meter.tool("broken", broken, str) is None
    assert [step["ok"] for step in meter.steps] == [False, False]
    assert "secret" not in str(meter.steps)


def test_a_page_gives_words_links_and_dated_headlines_only() -> None:
    page = (
        "<title>Acme</title><script>steal()</script><nav><a href='/careers'>Careers</a></nav>"
        "<time datetime='2026-11-02'></time><h2>A new billing screen</h2>"
        "<a href='javascript:alert(1)'>x</a><a href='http://insecure.example'>y</a>"
    )

    read = web.read(page, "https://acme.in/")

    assert read.title == "Acme"
    assert "steal" not in read.text
    assert [link.url for link in read.links] == ["https://acme.in/careers"]
    assert read.headlines[0].date == "2026-11-02"


@pytest.mark.parametrize(
    ("domain", "urls", "expected"),
    [
        ("acme.in", [], "acme.in"),
        (None, ["https://careers.acme.in/jobs"], "acme.in"),
        (None, ["https://boards.greenhouse.io/acme", "https://www.acme.com/x"], "acme.com"),
        (None, ["https://jobs.lever.co/acme"], None),
        (None, [], None),
    ],
)
def test_the_company_address_is_never_a_job_board(
    domain: str | None, urls: list[str | None], expected: str | None
) -> None:
    assert research.domain_of(domain, urls) == expected


class NoBoards:
    async def get_json(self, url: str) -> object:
        raise BoardNotFound


async def test_the_finder_follows_a_careers_link_one_step() -> None:
    pages = {
        "https://acme.in/": "<a href='/join'>Careers</a><a href='https://other.in/jobs'>x</a>",
        "https://acme.in/join": "<a href='https://jobs.lever.co/acme'>Openings</a>",
    }
    asked: list[str] = []

    async def fetch(url: str) -> Page:
        asked.append(url)
        return Page(url, "text/html", pages[url])

    found = await detect(NoBoards(), "https://acme.in/", fetch_page=fetch)

    assert asked == ["https://acme.in/", "https://acme.in/join"]
    assert "Followed its careers link" in found.steps


def resume(**values: object) -> ResumeText:
    return ResumeText.model_validate(
        {
            "contact": Contact(name="A", email="a@b.in", phone="1"),
            "skills": ["React", "CSS", "Git"],
            "experience": [Experience(title="Dev", dates="2024 - Present", bullets=["Did 3"])],
            "education": ["B.E."],
        }
        | values
    )


def test_a_complete_resume_scores_full_marks() -> None:
    result = ats.check(resume(), [])

    assert (result.score, result.one_page) == (100, True)


def test_what_gains_most_is_listed_first() -> None:
    result = ats.check(resume(contact=Contact(), education=[]), ["[N]"])

    to_fix = [c.label for c in result.checks if not c.ok]
    # Blanks stop the resume being used, so they come before anything that adds points.
    assert to_fix == [
        "No blanks left",
        "Email address",
        "Phone number",
        "Education section",
        "Your name",
    ]
    assert result.score == 100 - 15 - 10 - 10 - 5


def test_a_long_resume_is_over_one_page() -> None:
    long = resume(projects=["A line about a project. " * 16] * 12)

    assert ats.check(long, []).one_page is False


def test_latex_commands_in_the_words_are_only_text() -> None:
    body = resume(headline=r"\input{/etc/passwd} 50% & $x_1 #1 ~^ {y} < > |")

    out = tex.render(body)

    assert r"\input{" not in out
    assert r"\textbackslash{}input\{/etc/passwd\} 50\% \& \$x\_1 \#1" in out
    assert out.count(r"\begin{document}") == 1


def test_a_mock_has_ten_different_questions_starting_with_the_chosen_one() -> None:
    questions = mock_questions("Q1?", ["q1?", "Q2?"], [f"P{n}?" for n in range(8)])

    assert questions[:2] == ["Q1?", "Q2?"]
    assert len(questions) == 10


def test_salary_matching_ignores_seniority_words() -> None:
    assert significant("Senior Frontend Developer II") == ["frontend", "developer"]


def test_each_sentence_of_a_letter_is_checked_on_its_own() -> None:
    written = pack.Written(
        bullets=[pack.Bullet(text="Mentored 3 junior developers.", facts=["f1"])],
        note="I mentor developers. Your work on Node.js interests me.  I would like to talk.",
        why_role="",
    )

    claims = pack.claims_of(written)

    assert [(c["part"], c["text"]) for c in claims] == [
        ("bullet", "Mentored 3 junior developers."),
        ("note", "I mentor developers."),
        ("note", "Your work on Node.js interests me."),
        ("note", "I would like to talk."),
    ]


@pytest.mark.parametrize(
    ("line", "added"),
    [
        ("Raised test coverage with Jest, ensuring reliable releases.", ["ensuring"]),
        ("Mentored developers while managing delivery.", ["managing"]),
        ("Built portals; showcasing collaboration.", ["showcasing"]),
        ("Rebuilt the dashboard, cutting load time.", []),
        ("Built portals, using React.", []),
        ("Wrote testing tools for billing.", []),
    ],
)
def test_a_result_tacked_on_to_a_resume_line_is_caught(line: str, added: list[str]) -> None:
    facts = ["Rebuilt the dashboard, cutting load time.", "Mentored developers."]

    found = checks.padding(line, facts)

    assert [reason.split("“")[1].split(" ")[0] for reason in found] == added
