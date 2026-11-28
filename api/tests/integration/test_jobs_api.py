"""Watched companies, the Jobs list, a job's page and the owner's choices, through the API.
Recorded boards and stand-in web pages: no network."""

import copy
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest

from app.config import Settings
from app.sources import safe_fetch
from app.sources.base import BoardNotFound
from app.sources.safe_fetch import Page
from tests.integration.auth_helpers import api, code_of, device, make_user
from tests.source_helpers import recorded

pytestmark = pytest.mark.usefixtures("quick_hashing")

SCAM = (
    "&lt;p&gt;Pay a refundable registration fee of Rs 2,499. WhatsApp your CV to "
    "+91 98765 43210.&lt;/p&gt;"
)


class Boards:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {"groww": copy.deepcopy(recorded("greenhouse", "groww"))}
        self.asked: list[str] = []

    async def get_json(self, url: str) -> Any:
        self.asked.append(url)
        for name, data in self.data.items():
            if f"greenhouse.io/v1/boards/{name}/" in url:
                return data
        raise BoardNotFound


async def no_page(url: str) -> Page:
    safe_fetch.check_url(url)
    raise safe_fetch.fetch_failed()


@dataclass
class Owner:
    client: httpx.AsyncClient
    headers: dict[str, str]
    boards: Boards
    settings: Settings

    async def call(self, method: str, path: str, **options: Any) -> httpx.Response:
        return await self.client.request(method, path, headers=self.headers, **options)

    async def watch(self, name: str = "Groww", board: str | None = "groww") -> httpx.Response:
        feed = {"feed_kind": "greenhouse", "feed_token": board} if board else {}
        return await self.call("POST", "/api/company-watches", json={"name": name} | feed)

    async def jobs(self, **params: Any) -> dict[str, Any]:
        response = await self.call("GET", "/api/jobs", params=params)
        assert response.status_code == 200, response.text
        return dict(response.json())

    async def scam(self) -> str:
        """The first job of the board asks for money. Returns its id."""
        self.boards.data["groww"]["jobs"][0]["content"] = SCAM
        self.boards.data["groww"]["jobs"][1]["content"] += "&lt;p&gt;WhatsApp 9876543210&lt;/p&gt;"
        title = self.boards.data["groww"]["jobs"][0]["title"].strip()
        await self.watch()
        everything = await self.call("GET", "/api/settings/safety")
        [hidden] = [j for j in everything.json()["hidden"] if j["title"] == title]
        return str(hidden["job_id"])


@pytest.fixture
async def owner(test_settings: Settings) -> AsyncIterator[Owner]:
    await make_user(test_settings)
    boards = Boards()
    async with api(test_settings, source_client=boards, fetch_page=no_page) as client:
        mine = await device(client)
        yield Owner(client, mine.headers, boards, test_settings)


async def test_watching_a_company_brings_its_jobs(owner: Owner) -> None:
    assert (await owner.jobs())["items"] == []

    added = await owner.watch()

    assert added.status_code == 201
    watch = added.json()["watch"]
    assert (watch["name"], watch["feed_kind"], watch["paused"]) == ("Groww", "greenhouse", False)
    # The board was read once the watch was saved.
    listed = await owner.jobs()
    assert len(listed["items"]) == 4
    assert listed["counts"] == {"all": 4, "saved": 0, "companies": 1}
    job = listed["items"][0]
    assert job["company"] == "Groww"
    assert job["sources"] == ["Greenhouse"]
    assert job["trust"]["level"] in ("high", "check")
    assert job["trust"]["reason"]
    [shown] = (await owner.call("GET", "/api/company-watches")).json()["items"]
    assert (shown["open_jobs"], shown["new_today"], shown["problem"]) == (4, 4, None)


async def test_a_company_is_found_before_it_is_watched(owner: Owner) -> None:
    found = await owner.call("POST", "/api/company-watches/find", json={"name_or_url": "Groww"})

    assert found.status_code == 200
    body = found.json()
    assert body["feed"]["token"] == "groww"
    assert body["feed"]["open_jobs"] == 4
    assert (body["name"], body["name_fixed"]) == ("Groww", False)
    # Looking saves nothing.
    assert (await owner.call("GET", "/api/company-watches")).json()["items"] == []


async def test_the_name_chosen_for_a_new_company_is_kept(owner: Owner) -> None:
    added = await owner.watch("  Groww Invest Tech ")

    assert added.json()["watch"]["name"] == "Groww Invest Tech"
    assert (await owner.jobs())["items"][0]["company"] == "Groww Invest Tech"


async def test_a_job_board_already_listed_keeps_its_name(owner: Owner) -> None:
    watch = (await owner.watch()).json()["watch"]
    await owner.call("DELETE", f"/api/company-watches/{watch['id']}")

    found = await owner.call("POST", "/api/company-watches/find", json={"name_or_url": "Groww"})
    again = await owner.watch("Another spelling")

    assert (found.json()["name"], found.json()["name_fixed"]) == ("Groww", True)
    assert again.json()["watch"]["name"] == "Groww"


async def test_a_company_name_needs_a_letter_or_a_number(owner: Owner) -> None:
    refused = await owner.watch("--", None)

    assert (refused.status_code, code_of(refused)) == (422, "validation_error")
    assert (await owner.watch("3M", None)).status_code == 201


async def test_watching_twice_or_with_a_wrong_feed_is_refused(owner: Owner) -> None:
    """E-59."""
    await owner.watch()

    twice = await owner.watch()
    wrong = await owner.watch("Other", "no-such-board")
    half = await owner.call(
        "POST", "/api/company-watches", json={"name": "Half", "feed_kind": "lever"}
    )

    assert (twice.status_code, code_of(twice)) == (409, "already_watching")
    assert (wrong.status_code, code_of(wrong)) == (422, "feed_unreadable")
    assert half.status_code == 422
    assert len((await owner.call("GET", "/api/company-watches")).json()["items"]) == 1


async def test_adding_companies_is_limited(owner: Owner) -> None:
    answers = [(await owner.watch(f"Company {n}", None)).status_code for n in range(11)]

    assert answers == [201] * 10 + [429]


async def test_a_company_without_a_feed_can_be_watched(owner: Owner) -> None:
    added = await owner.watch("Quiet Company", None)

    assert added.json()["watch"]["feed_kind"] is None
    assert owner.boards.asked == []


async def test_pausing_and_removing_a_watch_can_be_undone(owner: Owner) -> None:
    watch = (await owner.watch()).json()["watch"]
    path = f"/api/company-watches/{watch['id']}"

    paused = await owner.call("PATCH", path, json={"alerts_on": False})
    removed = await owner.call("DELETE", path)
    gone = await owner.jobs()
    undone = await owner.call("POST", f"/api/events/{removed.json()['event_id']}/undo")

    assert paused.json()["watch"]["alerts_on"] is False
    assert gone["items"] == []
    assert undone.status_code == 200, undone.text
    [back] = (await owner.call("GET", "/api/company-watches")).json()["items"]
    assert back["alerts_on"] is False
    assert len((await owner.jobs())["items"]) == 4


async def test_the_list_filters_sorts_and_pages(owner: Owner) -> None:
    jobs = owner.boards.data["groww"]["jobs"]
    for index, job in enumerate(jobs):
        job["first_published"] = f"2026-0{index + 1}-15T10:00:00+05:30"
    jobs[0]["content"] += "&lt;p&gt;CTC 30 LPA&lt;/p&gt;"
    jobs[2]["location"] = {"name": "Remote - India"}
    jobs[2]["offices"] = []
    await owner.watch()

    newest = await owner.jobs(limit=3)
    rest = await owner.jobs(limit=3, cursor=newest["next_cursor"])
    by_pay = await owner.jobs(sort="salary", limit=1)
    second = await owner.jobs(sort="salary", limit=10, cursor=by_pay["next_cursor"])
    remote = await owner.jobs(remote=True)
    recent = await owner.jobs(posted_within=30)
    watched = (await owner.call("GET", "/api/company-watches")).json()["items"]
    one_company = await owner.jobs(company_id=watched[0]["company_id"])
    no_company = await owner.jobs(company_id=str(uuid.uuid4()))

    titles = [job["title"].strip() for job in jobs]
    assert [j["title"] for j in newest["items"] + rest["items"]] == titles[::-1]
    assert rest["next_cursor"] is None
    assert by_pay["items"][0]["salary_max_inr"] == 3_000_000
    everything = [j["id"] for j in by_pay["items"] + second["items"]]
    assert len(everything) == len(set(everything)) == 4
    assert [j["remote_type"] for j in remote["items"]] == ["remote"]
    assert recent["hidden"]["older"] + len(recent["items"]) == 4
    assert (len(one_company["items"]), no_company["items"]) == (4, [])
    bad = await owner.call(
        "GET", "/api/jobs", params={"cursor": newest["next_cursor"], "sort": "salary"}
    )
    assert bad.status_code == 422


async def test_a_job_page_shows_the_trust_check_and_history(owner: Owner) -> None:
    await owner.watch()
    job_id = (await owner.jobs())["items"][0]["id"]

    detail = (await owner.call("GET", f"/api/jobs/{job_id}")).json()

    assert len(detail["description"]) > 200
    assert "<div" not in detail["description"]
    assert {signal["by"] for signal in detail["signals"]} == {"code"}
    assert all(signal["quote"] or signal["fact"] for signal in detail["signals"])
    assert detail["sightings"][0]["source"] == "Greenhouse"
    assert detail["company_info"]["watch_id"]
    assert detail["state"]["saved"] is False
    assert detail["days_open"] >= 0


async def test_saving_and_not_for_me_can_be_undone(owner: Owner) -> None:
    await owner.watch()
    first, second = [j["id"] for j in (await owner.jobs())["items"][:2]]

    await owner.call("PUT", f"/api/jobs/{first}/state", json={"saved": True})
    no_reason = await owner.call("PUT", f"/api/jobs/{second}/state", json={"skipped": True})
    skipped = await owner.call(
        "PUT", f"/api/jobs/{second}/state", json={"skipped": True, "skip_reason": "location"}
    )
    after = await owner.jobs()
    saved = await owner.jobs(segment="saved")
    await owner.call("POST", f"/api/events/{skipped.json()['event_id']}/undo")

    assert no_reason.status_code == 422
    assert second not in [j["id"] for j in after["items"]]
    assert after["hidden"]["set_aside"] == 1
    assert [j["id"] for j in saved["items"]] == [first]
    assert second in [j["id"] for j in (await owner.jobs())["items"]]


async def test_risky_jobs_are_hidden_by_safety_rules_and_can_be_kept(owner: Owner) -> None:
    job_id = await owner.scam()

    listed = await owner.jobs()
    detail = (await owner.call("GET", f"/api/jobs/{job_id}")).json()
    kept = await owner.call("POST", f"/api/jobs/{job_id}/keep")

    assert job_id not in [j["id"] for j in listed["items"]]
    assert listed["hidden"]["by_safety"] >= 1
    assert detail["trust"]["level"] == "risky"
    assert kept.json()["state"]["kept_despite_risky"] is True
    assert job_id in [j["id"] for j in (await owner.jobs())["items"]]
    await owner.call("POST", f"/api/events/{kept.json()['event_id']}/undo")
    assert job_id not in [j["id"] for j in (await owner.jobs())["items"]]


async def test_a_company_post_that_mentions_whatsapp_is_warned_not_hidden(owner: Owner) -> None:
    """The setting hides posts whose only contact is WhatsApp, as its words say."""
    scam = await owner.scam()
    title = owner.boards.data["groww"]["jobs"][1]["title"].strip()

    listed = {job["title"]: job for job in (await owner.jobs())["items"]}
    hidden = (await owner.call("GET", "/api/settings/safety")).json()["hidden"]

    assert listed[title]["trust"]["level"] == "check"
    assert [job["job_id"] for job in hidden] == [scam]


async def test_changing_a_safety_rule_shows_the_job_with_its_warning(owner: Owner) -> None:
    job_id = await owner.scam()
    before = (await owner.call("GET", "/api/settings/safety")).json()
    choices = {rule["rule"]: rule["action"] for rule in before["rules"]}

    saved = await owner.call(
        "PUT",
        "/api/settings/safety",
        json=choices | {"asks_for_money": "warn", "messaging_only": "warn", "version": 0},
    )
    stale = await owner.call("PUT", "/api/settings/safety", json=choices | {"version": 0})

    assert choices == {
        "asks_for_money": "hide",
        "messaging_only": "hide",
        "pay_far_above": "warn",
        "free_email": "warn",
    }
    assert saved.status_code == 200
    assert job_id in [j["id"] for j in (await owner.jobs())["items"]]
    assert code_of(stale) == "conflict"
    await owner.call("POST", f"/api/events/{saved.json()['event_id']}/undo")
    assert job_id not in [j["id"] for j in (await owner.jobs())["items"]]


async def test_posts_sharing_a_contact_are_hidden_together(owner: Owner) -> None:
    job_id = await owner.scam()

    detail = (await owner.call("GET", f"/api/jobs/{job_id}")).json()
    hidden = (await owner.call("POST", f"/api/jobs/{job_id}/hide-similar")).json()

    assert detail["similar"] == 1
    assert hidden["hidden_count"] == 2
    assert len((await owner.jobs())["items"]) == 2
    for event_id in hidden["event_ids"]:
        undone = await owner.call("POST", f"/api/events/{event_id}/undo")
        assert undone.status_code == 200
    assert (await owner.call("GET", f"/api/jobs/{job_id}")).json()["state"]["hidden"] is False


async def test_a_wrong_call_is_recorded_for_a_rule_that_ran(owner: Owner) -> None:
    job_id = await owner.scam()
    path = f"/api/jobs/{job_id}/trust-report"

    good = await owner.call("POST", path, json={"rule": "asks_for_money", "note": "It is fine"})
    bad = await owner.call("POST", path, json={"rule": "made_up"})

    assert (good.status_code, bad.status_code) == (204, 422)


async def test_a_job_is_added_by_hand_and_checked(owner: Owner) -> None:
    added = await owner.call(
        "POST",
        "/api/jobs",
        json={
            "title": "React Developer",
            "company": "Lantern Works",
            "location": "Bangalore",
            "pay": "₹15-20 L",
            "experience": "2-4 yrs",
            "description": "<script>alert(1)</script> Build. Pay a registration fee of Rs 500.",
            "link": "https://careers.lantern.example/1",
        },
    )

    assert added.status_code == 201, added.text
    detail = (await owner.call("GET", f"/api/jobs/{added.json()['job_id']}")).json()
    assert detail["added_by_you"] is True
    assert detail["city"] == "Bengaluru"
    assert (detail["salary_min_inr"], detail["salary_max_inr"]) == (1_500_000, 2_000_000)
    assert detail["salary_text"] == "₹15-20 L"
    assert (detail["experience_min"], detail["experience_max"]) == (2, 4)
    # Kept as the words typed, shown as text (FR-049).
    assert "<script>" in detail["description"]
    assert detail["trust"]["level"] == "risky"
    assert detail["sources"] == ["Added by you"]


async def test_add_job_duplicate_offered(owner: Owner) -> None:
    """E-19."""
    await owner.watch()
    existing = (await owner.jobs())["items"][0]
    body = {"title": existing["title"], "company": "Groww", "location": existing["location"]}

    first = await owner.call("POST", "/api/jobs", json=body)
    anyway = await owner.call("POST", "/api/jobs", json=body | {"add_anyway": True})

    assert (first.status_code, code_of(first)) == (409, "duplicate_found")
    assert first.json()["detail"]["job_id"] == existing["id"]
    assert anyway.status_code == 201


@pytest.mark.parametrize(
    "body",
    [
        {"company": "Acme"},
        {"title": "Role"},
        {"title": "Role", "company": "Acme", "link": "http://acme.example"},
        {"title": "Role", "company": "Acme", "link": "javascript:alert(1)"},
        {"title": "Role", "company": "Acme", "extra": 1},
    ],
)
async def test_an_unusable_job_is_refused(owner: Owner, body: dict[str, Any]) -> None:
    assert (await owner.call("POST", "/api/jobs", json=body)).status_code == 422


async def test_a_job_board_link_fills_the_form(owner: Owner) -> None:
    raw = owner.boards.data["groww"]["jobs"][0]

    filled = await owner.call(
        "POST", "/api/jobs/from-link", json={"url": raw["absolute_url"].replace(".eu.", ".")}
    )

    assert filled.status_code == 200, filled.text
    body = filled.json()
    assert body["filled_from"] == "Greenhouse job board"
    assert body["fields"]["title"] == raw["title"].strip()
    assert body["fields"]["company"] == "Groww"
    assert body["fields"]["description"]


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("http://careers.acme.example", "invalid_url"),
        ("https://127.0.0.1/", "blocked_url"),
        ("https://www.linkedin.com/jobs/view/1", "login_site"),
        ("https://www.naukri.com/job-listings", "login_site"),
        ("https://careers.acme.example/unreadable", "fetch_failed"),
        ("https://boards.greenhouse.io/groww/jobs/1", "job_not_listed"),
    ],
)
async def test_an_unusable_link_is_explained(owner: Owner, url: str, code: str) -> None:
    response = await owner.call("POST", "/api/jobs/from-link", json={"url": url})

    assert code_of(response) == code


async def test_sources_report_their_health_and_can_be_retried(owner: Owner) -> None:
    await owner.watch()
    sources = (await owner.call("GET", "/api/sources")).json()["items"]
    greenhouse = next(s for s in sources if s["kind"] == "greenhouse")

    just_tried = await owner.call("POST", f"/api/sources/{greenhouse['id']}/retry")
    other = next(s for s in sources if s["kind"] == "lever")
    retried = await owner.call("POST", f"/api/sources/{other['id']}/retry")
    missing = await owner.call("POST", f"/api/sources/{uuid.uuid4()}/retry")

    assert [s["name"] for s in sources] == ["Ashby", "Greenhouse", "Lever"]
    assert greenhouse["status"] == "ok"
    assert greenhouse["last_ok_at"]
    assert (just_tried.status_code, retried.status_code, missing.status_code) == (429, 204, 404)
    # Pressing again before the run has recorded itself starts nothing more.
    again = await owner.call("POST", f"/api/sources/{other['id']}/retry")
    assert again.status_code == 429


async def test_another_person_sees_none_of_it(owner: Owner) -> None:
    """FR-011."""
    mine = await owner.call("POST", "/api/jobs", json={"title": "Private role", "company": "Acme"})
    watch = (await owner.watch()).json()["watch"]
    shared = (await owner.jobs())["items"]
    await make_user(owner.settings, "other@example.com")
    stranger = await device(owner.client, "other@example.com")

    async def theirs(method: str, path: str, **options: Any) -> httpx.Response:
        return await owner.client.request(method, path, headers=stranger.headers, **options)

    job = f"/api/jobs/{mine.json()['job_id']}"
    assert (await theirs("GET", "/api/jobs")).json()["items"] == []
    assert (await theirs("GET", job)).status_code == 404
    assert (await theirs("PUT", f"{job}/state", json={"saved": True})).status_code == 404
    assert (await theirs("POST", f"{job}/keep")).status_code == 404
    assert (await theirs("POST", f"{job}/hide-similar")).status_code == 404
    assert (await theirs("DELETE", f"/api/company-watches/{watch['id']}")).status_code == 404
    # A shared job is not listed for someone who does not watch the company.
    assert (await theirs("GET", f"/api/jobs/{shared[-1]['id']}")).status_code == 404


async def test_a_refused_page_never_reaches_the_network(test_settings: Settings) -> None:
    """The real reader is used: a private address is refused before any request."""
    await make_user(test_settings)
    async with api(test_settings, source_client=Boards()) as client:
        mine = await device(client)
        response = await client.post(
            "/api/jobs/from-link", headers=mine.headers, json={"url": "https://localhost/x"}
        )

    assert code_of(response) == "blocked_url"
