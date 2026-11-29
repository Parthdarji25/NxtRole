"""The company research agent (FR-153, FR-154, FR-157).

Reads only public pages and public APIs: the company's careers page and its blog or news
page, its GitHub organisation (matched by web address, never by name alone) and Hacker News
stories that link to it. Its stack is counted from its own job posts by code. Every item
carries where it came from and when; what no source shows is listed as not found. Nothing
about the owner is read or sent.
"""

import itertools
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, NotRequired, TypedDict
from urllib.parse import quote, urlsplit

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.agents import web
from app.agents.framework import Tools
from app.ai import prompts
from app.ai.models import COMPANY_SUMMARY
from app.companies.detect import FetchPage, board_from_url
from app.companies.models import Company
from app.core import skills
from app.core.errors import AppError
from app.db.session import set_current_user
from app.jobs.models import Job
from app.matching.quotes import in_posting, posting_words
from app.prepare.models import CompanyBrief

FRESH_FOR = timedelta(days=7)
PROMPT = ("company_summary", 1)
POSTS_COUNTED = 100
TITLES_SENT = 15
STACK_SHOWN = 12
RECENT_SHOWN = 6
REPOS_SHOWN = 5
QUESTIONS = 4
# Not the company's own address.
NOT_ITS_SITE = ("greenhouse.io", "lever.co", "ashbyhq.com", "github.com", "linkedin.com")
BLOG_WORDS = ("blog", "news", "engineering", "newsroom", "press")


class State(TypedDict):
    company_id: str
    name: NotRequired[str]
    domain: NotRequired[str | None]
    careers_url: NotRequired[str | None]
    titles: NotRequired[list[str]]
    open_jobs: NotRequired[int]
    stack: NotRequired[list[dict[str, Any]]]
    page: NotRequired[dict[str, str] | None]
    recent: NotRequired[list[dict[str, Any]]]
    open_source: NotRequired[list[dict[str, Any]]]
    sources: NotRequired[list[dict[str, Any]]]
    summary: NotRequired[dict[str, Any]]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str


class Summary(BaseModel):
    """The shape the AI answers in."""

    model_config = ConfigDict(extra="forbid")

    what: str
    quote: str
    questions: list[Question]


def domain_of(company_domain: str | None, urls: list[str | None]) -> str | None:
    """The company's own web address, from what is known. Job board addresses are not it."""
    for candidate in [company_domain and f"https://{company_domain}", *urls]:
        if not candidate:
            continue
        host = web.host(candidate)
        if not host or "." not in host or board_from_url(candidate):
            continue
        if any(host == other or host.endswith(f".{other}") for other in NOT_ITS_SITE):
            continue
        labels = host.split(".")
        if labels[0] in ("careers", "jobs") and len(labels) > 2:
            labels = labels[1:]
        return ".".join(labels)
    return None


def _source(label: str, url: str) -> dict[str, Any]:
    return {"label": label, "url": url, "on": datetime.now(UTC).date().isoformat()}


def blog_link(home: web.Reading, domain: str | None) -> str | None:
    """The company's own blog or news page, when its careers page links to one."""
    return next(
        (
            link.url
            for link in home.links
            if domain
            and web.same_site(link.url, domain)
            and any(word in f"{link.text} {urlsplit(link.url).path}".lower() for word in BLOG_WORDS)
        ),
        None,
    )


def github_address(domain: str) -> str:
    return f"https://api.github.com/orgs/{quote(domain.split('.')[0], safe='')}"


def is_theirs(organisation: Any, domain: str) -> bool:
    """Two companies may share a name: only one that links to this web address is theirs."""
    return isinstance(organisation, dict) and domain in str(organisation.get("blog", "")).lower()


def repos_address(about: str) -> str:
    return f"{about}/repos?sort=pushed&per_page={REPOS_SHOWN}&type=public"


def repos_of(rows: Any) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        return []
    return [
        {
            "name": str(row.get("name", ""))[:100],
            "description": str(row.get("description") or "")[:200],
            "language": row.get("language"),
            "pushed": str(row.get("pushed_at", ""))[:10],
            "url": str(row.get("html_url", "")),
        }
        for row in rows
        if str(row.get("html_url", "")).startswith("https://github.com/")
    ]


def stories_address(domain: str) -> str:
    return (
        "https://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=20"
        f"&restrictSearchableAttributes=url&query={quote(domain)}"
    )


def stories_of(found: Any, domain: str) -> list[dict[str, Any]]:
    """Hacker News stories that link to the company's own site."""
    if not isinstance(found, dict):
        return []
    mine = [
        hit
        for hit in found.get("hits", [])
        if str(hit.get("url", "")).startswith("https://") and web.same_site(str(hit["url"]), domain)
    ][:RECENT_SHOWN]
    return [
        {
            "title": str(hit.get("title", ""))[:200],
            "date": str(hit.get("created_at", ""))[:10],
            "url": f"https://news.ycombinator.com/item?id={int(hit['objectID'])}",
            "source": "Hacker News",
        }
        for hit in mine
        if str(hit.get("objectID", "")).isdigit()
    ]


def graph(tools: Tools, fetch_page: FetchPage) -> Any:
    meter = tools.meter

    async def from_posts(state: State) -> State:
        """What our own job table says: no web call."""
        company_id = uuid.UUID(state["company_id"])
        async with tools.sessions.begin() as db:
            await set_current_user(db, tools.user_id)
            company = await db.get(Company, company_id)
            if company is None:
                raise AppError("not_found", "That company is not here any more.", 404)
            # Posts everyone may see; jobs one person added stay private.
            posts = (
                await db.execute(
                    select(Job.title, Job.description_text, Job.apply_url)
                    .where(
                        Job.company_id == company_id,
                        Job.closed_at.is_(None),
                        Job.added_by_user_id.is_(None),
                    )
                    .order_by(Job.first_seen_at.desc())
                    .limit(POSTS_COUNTED)
                )
            ).all()
            domain = domain_of(company.domain, [company.careers_url, *(url for _, _, url in posts)])
            stack = [
                {"name": name, "count": count}
                for name, count in skills.counted(f"{t}\n{d}" for t, d, _ in posts)
            ][:STACK_SHOWN]
            meter.note("job_posts", True, f"Counted the stack in {len(posts)} job posts")
            careers = company.careers_url
            return {
                **state,
                "name": company.name,
                "domain": domain,
                "careers_url": careers or (f"https://{domain}" if domain else None),
                "titles": list(dict.fromkeys(title for title, _, _ in posts))[:TITLES_SENT],
                "open_jobs": len(posts),
                "stack": stack,
                "sources": [],
                "recent": [],
                "open_source": [],
                "page": None,
            }

    async def read_pages(state: State) -> State:
        url = state.get("careers_url")
        sources = list(state.get("sources", []))
        if not url:
            meter.note("careers_page", False, "No web address is known for this company.")
            return state

        async def page(address: str) -> web.Reading:
            fetched = await fetch_page(address)
            return web.read(fetched.text, fetched.url)

        home = await meter.tool(
            "careers_page", lambda: page(url), lambda r: f"Read “{r.title or url}”"
        )
        if home is None:
            return state
        sources.append(_source("Careers page", url))
        blog = blog_link(home, state.get("domain"))
        recent: list[dict[str, Any]] = []
        if blog:
            news = await meter.tool(
                "blog_page",
                lambda: page(blog),
                lambda r: f"Read {len(r.headlines)} headlines",
            )
            if news is not None:
                sources.append(_source("Blog or news page", blog))
                recent = [
                    {"title": h.title, "date": h.date, "url": blog, "source": "Their site"}
                    for h in news.headlines[:RECENT_SHOWN]
                ]
        text = f"{home.title}\n{home.description}\n{home.text}"
        return {
            **state,
            "page": {"url": url, "text": text},
            "recent": recent,
            "sources": sources,
        }

    async def json_of(address: str) -> Any:
        fetched = await fetch_page(address)
        return json.loads(fetched.text)

    async def public_apis(state: State) -> State:
        domain = state.get("domain")
        if not domain:
            meter.note("public_apis", False, "Without its web address nothing is matched.")
            return state
        sources = list(state.get("sources", []))
        recent = list(state.get("recent", []))
        repos: list[dict[str, Any]] = []
        about = github_address(domain)
        organisation = about.rsplit("/", 1)[1]
        found = await meter.tool(
            "github_organisation",
            lambda: json_of(about),
            lambda data: f"Found “{data.get('login', organisation)}” on GitHub",
        )
        if is_theirs(found, domain):
            rows = await meter.tool(
                "github_repositories",
                lambda: json_of(repos_address(about)),
                lambda data: f"Read {len(data)} repositories",
            )
            if isinstance(rows, list):
                repos = repos_of(rows)
                sources.append(_source("GitHub", f"https://github.com/{organisation}"))
        elif found is not None:
            meter.note("github_match", False, "That GitHub account does not link to this site.")
        search = stories_address(domain)
        stories = await meter.tool(
            "hacker_news",
            lambda: json_of(search),
            lambda data: f"Searched Hacker News: {len(data.get('hits', []))} results",
        )
        mine = stories_of(stories, domain)
        if mine:
            recent += mine
            sources.append(_source("Hacker News", search))
        return {**state, "recent": recent, "open_source": repos, "sources": sources}

    async def summarise(state: State) -> State:
        page = state.get("page")
        empty: dict[str, Any] = {"what": None, "questions": []}
        if page is None:
            return {**state, "summary": empty}
        data = {"page": page["text"], "titles": "\n".join(state.get("titles", [])) or "None"}
        try:
            answer = await tools.gateway.run(COMPANY_SUMMARY, prompts.load(*PROMPT), data, Summary)
        except AppError as error:
            meter.note("summary", False, error.message)
            return {**state, "summary": empty}
        value = answer.value
        what = None
        # Shown only with words that really are on the page.
        if value.what.strip() and in_posting(value.quote, posting_words(page["text"])):
            what = {"text": value.what.strip()[:400], "quote": value.quote.strip()[:300]}
        questions = [
            " ".join(each.question.split())[:300]
            for each in value.questions
            if each.question.strip()
        ][:QUESTIONS]
        meter.note("summary", True, "Summarised the page")
        return {**state, "summary": {"what": what, "questions": questions}}

    async def store(state: State) -> State:
        summary: dict[str, Any] = state.get("summary") or {"what": None, "questions": []}
        sources = state.get("sources", [])
        brief: dict[str, Any] = {
            "what": summary["what"],
            "stack": state.get("stack", []),
            "recent": sorted(
                state.get("recent", []), key=lambda item: item["date"] or "", reverse=True
            )[:RECENT_SHOWN],
            "open_source": state.get("open_source", []),
            "hiring": {
                "open_jobs": state.get("open_jobs", 0),
                "titles": state.get("titles", [])[:5],
            },
            "questions": summary["questions"],
        }
        brief["not_found"] = [
            name
            for name, found in (
                ("What they build", brief["what"]),
                ("Their stack", brief["stack"]),
                ("Recent news or posts", brief["recent"]),
                ("Open-source work", brief["open_source"]),
                ("Open jobs", brief["hiring"]["open_jobs"]),
            )
            if not found
        ]
        company_id = uuid.UUID(state["company_id"])
        async with tools.sessions.begin() as db:
            await set_current_user(db, tools.user_id)
            stored = await db.get(CompanyBrief, company_id)
            if stored is None:
                stored = CompanyBrief(company_id=company_id)
                db.add(stored)
            stored.brief = brief
            stored.sources = sources
            stored.tool_calls = meter.tool_calls
            stored.made_at = datetime.now(UTC)
        return state

    builder = StateGraph(State)
    steps = [
        ("job_posts", from_posts),
        ("pages", read_pages),
        ("public_apis", public_apis),
        ("summarise", summarise),
        ("store", store),
    ]
    for name, node in steps:
        builder.add_node(name, node)
    names = [START, *(name for name, _ in steps), END]
    for before, after in itertools.pairwise(names):
        builder.add_edge(before, after)
    return builder


def fresh(stored: CompanyBrief | None, now: datetime) -> bool:
    return stored is not None and now - stored.made_at < FRESH_FOR
