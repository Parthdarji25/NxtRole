"""Each source's recorded answer becomes the same kind of `Posting`. No network."""

from typing import Any

import pytest

from app.jobs import text
from app.jobs.normalize import normalize
from app.sources.ashby import Ashby
from app.sources.base import Adapter, BadResponse, BoardNotFound, Pay
from app.sources.greenhouse import Greenhouse
from app.sources.lever import Lever
from tests.source_helpers import Answers, recorded


async def test_greenhouse_reads_a_recorded_board() -> None:
    data = recorded("greenhouse", "groww")
    client = Answers(data)

    postings = await Greenhouse().fetch(client, "groww")

    assert client.urls == ["https://boards-api.greenhouse.io/v1/boards/groww/jobs?content=true"]
    assert len(postings) == len(data["jobs"])
    for posting, raw in zip(postings, data["jobs"], strict=True):
        assert posting.external_id == str(raw["id"])
        assert posting.title == raw["title"].strip()
        assert posting.company_name == "Groww"
        assert posting.url == raw["absolute_url"]
        assert posting.locations[0] == raw["location"]["name"].strip()
        assert posting.posted_at is not None
        assert posting.posted_at.isoformat() == raw["first_published"]
        # The entities have become HTML, ready to be turned into plain text.
        assert posting.description_is_html
        assert "<" in posting.description
        assert "&lt;" not in posting.description


@pytest.mark.parametrize(
    "answer",
    [{}, {"jobs": "none"}, {"jobs": [1, 2]}, [], "text", None],
    ids=["no-list", "text-for-list", "numbers", "bare-list", "text", "nothing"],
)
async def test_an_unexpected_greenhouse_answer_is_reported(answer: Any) -> None:
    with pytest.raises(BadResponse):
        await Greenhouse().fetch(Answers(answer), "acme")


async def test_entries_without_an_id_or_title_are_skipped() -> None:
    answer = {"jobs": [{"id": 1}, {"title": "No id"}, {"id": 2, "title": " Kept "}]}

    postings = await Greenhouse().fetch(Answers(answer), "acme")

    assert [(p.external_id, p.title, p.posted_at, p.url) for p in postings] == [
        ("2", "Kept", None, None)
    ]


async def test_a_link_that_is_not_https_is_dropped() -> None:
    answer = {"jobs": [{"id": 1, "title": "Role", "absolute_url": "javascript:alert(1)"}]}

    postings = await Greenhouse().fetch(Answers(answer), "acme")

    assert postings[0].url is None


@pytest.mark.parametrize("token", ["../secrets", "a/b", "a?x=1", "", "x" * 101, ".hidden"])
async def test_a_board_name_cannot_change_the_address(token: str) -> None:
    client = Answers({"jobs": []})

    with pytest.raises(BoardNotFound):
        await Greenhouse().fetch(client, token)

    assert client.urls == []


async def test_lever_reads_a_recorded_board() -> None:
    data = recorded("lever", "cred")
    client = Answers(data)

    postings = await Lever().fetch(client, "cred")

    assert client.urls == ["https://api.lever.co/v0/postings/cred?mode=json"]
    assert [p.external_id for p in postings] == [job["id"] for job in data]
    for posting, raw in zip(postings, data, strict=True):
        assert posting.title == raw["text"].strip()
        assert posting.country == "IN"
        assert posting.url == raw["hostedUrl"]
        assert posting.apply_url == raw["applyUrl"]
        assert posting.posted_at is not None
        draft = normalize(posting, "Cred")
        assert draft is not None
        assert draft.country == "IN"
        # The headings and the list items are all part of the description.
        for entry in raw["lists"]:
            assert text.tidy(entry["text"]) in draft.description_text
        assert "<li" not in draft.description_text
        # Attributes of the HTML are not words of the posting.
        assert "data-section-id" not in draft.description_text


async def test_a_european_lever_board_uses_the_european_address() -> None:
    client = Answers([])

    await Lever().fetch(client, "eu:acme")

    assert client.urls == ["https://api.eu.lever.co/v0/postings/acme?mode=json"]


async def test_lever_pay_and_workplace_are_read() -> None:
    answer = [
        {
            "id": "a",
            "text": "Role",
            "workplaceType": "on-site",
            "createdAt": -1,
            "descriptionPlain": "Words",
            "salaryRange": {
                "currency": "INR",
                "interval": "per-year-salary",
                "min": 1_200_000,
                "max": 1_800_000,
            },
        }
    ]

    [posting] = await Lever().fetch(Answers(answer), "acme")

    assert posting.pay == Pay(1_200_000, 1_800_000, "INR", "year")
    assert (posting.workplace, posting.posted_at) == ("onsite", None)
    assert (posting.description, posting.description_is_html) == ("Words", False)


@pytest.mark.parametrize("board", ["atlan", "supabase"])
async def test_ashby_reads_a_recorded_board(board: str) -> None:
    data = recorded("ashby", board)
    client = Answers(data)

    postings = await Ashby().fetch(client, board)

    listed = [job for job in data["jobs"] if job["isListed"]]
    assert [p.external_id for p in postings] == [job["id"] for job in listed]
    for posting, raw in zip(postings, listed, strict=True):
        assert posting.title == raw["title"].strip()
        assert posting.url == raw["jobUrl"]
        assert posting.posted_at is not None
        assert posting.description
        assert not posting.description_is_html


async def test_only_ashby_jobs_in_india_or_open_to_it_are_shown() -> None:
    shown = {}
    for board in ("atlan", "supabase"):
        postings = await Ashby().fetch(Answers(recorded("ashby", board)), board)
        for posting in postings:
            draft = normalize(posting, board)
            shown[tuple(posting.locations)] = None if draft is None else draft.country or "world"

    assert shown[("India",)] == "IN"
    assert shown[("San Francisco",)] is None
    assert shown[("United States",)] is None
    assert shown[("Remote, Bay Area, CA, US",)] is None
    assert shown[("Remote, AMER",)] is None
    assert shown[("Remote, Global",)] == "world"


async def test_ashby_hides_unlisted_jobs_and_reads_pay() -> None:
    salary = {
        "compensationType": "Salary",
        "interval": "1 MONTH",
        "currencyCode": "INR",
        "minValue": 80_000,
        "maxValue": None,
    }
    answer = {
        "jobs": [
            {"id": "hidden", "title": "Secret", "isListed": False},
            {
                "id": "open",
                "title": "Role",
                "isRemote": True,
                "location": "Berlin",
                "secondaryLocations": [
                    {"location": "Pune", "address": {"postalAddress": {"addressCountry": "India"}}}
                ],
                "address": {"postalAddress": {"addressCountry": "Germany"}},
                "descriptionHtml": "<p>Words</p>",
                "compensation": {"summaryComponents": [{"compensationType": "Equity"}, salary]},
            },
        ]
    }

    [posting] = await Ashby().fetch(Answers(answer), "acme")

    assert posting.external_id == "open"
    assert posting.pay == Pay(80_000, None, "INR", "month")
    assert (posting.country, posting.workplace) == ("India", "remote")
    assert posting.locations == ("Berlin", "Pune")
    assert posting.description_is_html


@pytest.mark.parametrize("adapter", [Lever(), Ashby()], ids=["lever", "ashby"])
@pytest.mark.parametrize("answer", ["text", None, {"jobs": "none"}, [1]])
async def test_an_unexpected_answer_is_reported(adapter: Adapter, answer: Any) -> None:
    with pytest.raises(BadResponse):
        await adapter.fetch(Answers(answer), "acme")
