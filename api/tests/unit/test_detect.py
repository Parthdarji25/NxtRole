"""Finding a company's job board, and reading a job from a page (FR-028, FR-047, E-59)."""

import json
from typing import Any

import pytest

from app.companies.detect import BoardAddress, board_from_url, boards_in_page, detect, guesses
from app.core.errors import AppError
from app.jobs import page
from app.sources.base import BoardNotFound, SourceUnavailable
from app.sources.safe_fetch import Page
from tests.source_helpers import recorded


@pytest.mark.parametrize(
    ("url", "found"),
    [
        ("https://boards.greenhouse.io/groww", ("greenhouse", "groww")),
        ("https://job-boards.eu.greenhouse.io/groww/jobs/497", ("greenhouse", "groww")),
        ("https://boards.greenhouse.io/embed/job_board?for=druva", ("greenhouse", "druva")),
        ("https://boards-api.greenhouse.io/v1/boards/druva/jobs", ("greenhouse", "druva")),
        ("https://jobs.lever.co/cred/af4c", ("lever", "cred")),
        ("https://jobs.eu.lever.co/acme", ("lever", "eu:acme")),
        ("https://jobs.ashbyhq.com/atlan", ("ashby", "atlan")),
        ("https://jobs.ashbyhq.com/Acme%20Labs/123", ("ashby", "Acme Labs")),
        ("https://jobs.lever.co/", None),
        ("https://boards.greenhouse.io/embed", None),
        ("https://greenhouse.io.evil.example/acme", None),
        ("https://example.com/jobs.lever.co/acme", None),
        ("https://jobs.lever.co/..%2Fsecret", None),
        ("not a url", None),
    ],
)
def test_board_addresses_are_recognised(url: str, found: tuple[str, str] | None) -> None:
    board = board_from_url(url)

    assert (None if board is None else (board.kind, board.token)) == found


def test_board_links_are_found_in_a_page() -> None:
    html = (
        '<a href="https://jobs.lever.co/acme/1">Role</a>'
        '<script src="https://boards.greenhouse.io/embed/job_board/js?for=acme"></script>'
        '<a href="https://jobs.lever.co/acme/2">Other</a>'
        '<a href="https://example.com/">No</a>'
    )

    # Each board once, in the order the page links to them.
    assert boards_in_page(html) == [
        BoardAddress("lever", "acme"),
        BoardAddress("greenhouse", "acme"),
    ]


def test_a_name_is_tried_on_each_source() -> None:
    found = guesses("Acme Labs Pvt Ltd")

    assert [(b.kind, b.token) for b in found] == [
        ("greenhouse", "acmelabs"),
        ("lever", "acmelabs"),
        ("ashby", "acmelabs"),
        ("greenhouse", "acme-labs"),
        ("lever", "acme-labs"),
        ("ashby", "acme-labs"),
    ]
    assert guesses("!!!") == []


class Web:
    """Answers board addresses that contain a known piece; everything else is not found."""

    def __init__(self, **answers: Any) -> None:
        self.answers = answers
        self.asked: list[str] = []

    async def get_json(self, url: str) -> Any:
        self.asked.append(url)
        for piece, answer in self.answers.items():
            if piece in url:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise BoardNotFound


def pages(text: str, url: str = "https://careers.acme.example/jobs") -> Any:
    async def fetch(asked: str) -> Page:
        return Page(url=url, content_type="text/html", text=text)

    return fetch


async def test_a_board_address_is_tested_and_shown() -> None:
    client = Web(greenhouse=recorded("greenhouse", "groww"))

    result = await detect(client, "boards.greenhouse.io/groww")

    assert result.found is not None
    assert (result.found.kind, result.found.token) == ("greenhouse", "groww")
    assert result.found.open_jobs == result.found.shown_jobs == 4
    assert len(result.found.sample_titles) == 3
    assert result.name == "Groww"
    assert result.steps[-1] == "Tested the feed: 4 open jobs, 4 in India or open to it"


async def test_a_name_finds_the_board_that_has_jobs() -> None:
    client = Web(**{"greenhouse": {"jobs": []}, "api.lever.co": recorded("lever", "cred")})

    result = await detect(client, "Cred")

    assert result.found is not None
    assert (result.found.kind, result.found.open_jobs) == ("lever", 4)
    assert len(client.asked) == 2, "it stops at the first board with jobs"


async def test_a_name_with_no_board_says_so_after_a_few_tries() -> None:
    client = Web()

    result = await detect(client, "Nowhere Labs")

    assert result.found is None
    assert len(client.asked) == 6
    assert result.steps == ["No public job feed found on Greenhouse, Lever or Ashby"]


async def test_a_source_that_fails_is_reported() -> None:
    client = Web(greenhouse=SourceUnavailable())

    result = await detect(client, "Acme")

    assert "Could not check Greenhouse: The source did not answer." in result.steps


async def test_a_careers_page_leads_to_its_board() -> None:
    client = Web(ashbyhq=recorded("ashby", "atlan"))
    page_text = '<a href="https://jobs.ashbyhq.com/atlan">Open roles</a>'

    result = await detect(client, "https://careers.acme.example", fetch_page=pages(page_text))

    assert result.found is not None
    assert (result.found.kind, result.found.token) == ("ashby", "atlan")
    assert result.name == "Acme"
    assert result.steps[0] == "Read the careers page"


async def test_a_page_that_may_not_be_opened_is_refused() -> None:
    with pytest.raises(AppError) as refused:
        await detect(Web(), "https://www.linkedin.com/company/acme/jobs")

    assert refused.value.code == "login_site"


POSTING = {
    "@context": "https://schema.org",
    "@type": "JobPosting",
    "title": "Frontend Developer",
    "hiringOrganization": {"@type": "Organization", "name": "Acme Labs"},
    "jobLocation": [{"address": {"addressLocality": "Pune", "addressCountry": "IN"}}],
    "baseSalary": {
        "currency": "INR",
        "value": {"minValue": 1200000, "maxValue": 1800000, "unitText": "YEAR"},
    },
    "description": "&lt;p&gt;Build &lt;b&gt;dashboards&lt;/b&gt;.&lt;/p&gt;<script>x()</script>",
}


@pytest.mark.parametrize(
    "block",
    [POSTING, [POSTING], {"@graph": [{"@type": "WebPage"}, POSTING]}],
    ids=["alone", "list", "graph"],
)
def test_job_details_are_read_from_a_page(block: Any) -> None:
    # As pages do: a slash after "<" is escaped, so the data cannot end its own script
    # element.
    data = json.dumps(block).replace("</", r"<\/")
    html = (
        "<html><head><title>Careers</title>"
        f'<script type="application/ld+json">{data}</script></head></html>'
    )

    fields = page.read(html)

    assert fields["title"] == "Frontend Developer"
    assert fields["company"] == "Acme Labs"
    assert fields["location"] == "Pune, IN"
    assert fields["pay"] == "INR 1,200,000 - 1,800,000 per year"
    assert fields["description"] == "Build dashboards."


def test_a_page_without_job_data_gives_its_title() -> None:
    html = (
        '<head><meta property="og:title" content="UI Engineer">'
        '<meta property="og:site_name" content="Acme">'
        '<meta name="description" content="Make screens."></head>'
        '<script type="application/ld+json">{broken</script>'
    )

    fields = page.read(html)

    assert (fields["title"], fields["company"]) == ("UI Engineer", "Acme")
    assert fields["description"] == "Make screens."
    assert page.read("")["title"] == ""
    # Deeply nested data cannot stop the reader.
    deep = "[" * 5_000 + "]" * 5_000
    assert page.read(f'<script type="application/ld+json">{deep}</script>')["title"] == ""
