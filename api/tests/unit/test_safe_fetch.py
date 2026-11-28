"""Pasted links cannot be used to reach private addresses (E-18, E-68). No network."""

import asyncio

import httpx
import pytest

from app.core.errors import AppError
from app.sources import safe_fetch
from app.sources.safe_fetch import Page, fetch_page, is_public

PUBLIC = "93.184.216.34"
PAGE = "<html><title>Role</title></html>"


class Web:
    """A stand-in for the internet: names with their addresses, and what each path says."""

    def __init__(
        self, *answers: httpx.Response, addresses: dict[str, list[str]] | None = None
    ) -> None:
        self.answers = list(answers)
        self.addresses = addresses or {}
        self.requests: list[httpx.Request] = []

    async def resolve(self, host: str) -> list[str]:
        return self.addresses.get(host, [PUBLIC])

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.answers.pop(0)

    async def fetch(self, url: str, **options: float) -> Page:
        return await fetch_page(
            url, resolver=self.resolve, transport=httpx.MockTransport(self.handle), **options
        )


def html(text: str = PAGE, content_type: str = "text/html; charset=utf-8") -> httpx.Response:
    return httpx.Response(200, headers={"content-type": content_type}, content=text.encode())


def redirect(to: str) -> httpx.Response:
    return httpx.Response(302, headers={"location": to})


async def code_of(web: Web, url: str, **options: float) -> str:
    with pytest.raises(AppError) as refused:
        await web.fetch(url, **options)
    return refused.value.code


async def test_a_public_page_is_read_from_the_checked_address() -> None:
    web = Web(html())

    page = await web.fetch("https://careers.example.com/jobs/1?ref=a")

    request = web.requests[0]
    assert page.text == PAGE
    assert page.url == "https://careers.example.com/jobs/1?ref=a"
    # Connected to the address that was checked, asking for and verifying the name.
    assert request.url.host == PUBLIC
    assert request.headers["host"] == "careers.example.com"
    assert request.extensions["sni_hostname"] == "careers.example.com"
    assert "cookie" not in request.headers
    assert "authorization" not in request.headers


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("http://careers.example.com/1", "invalid_url"),
        ("ftp://careers.example.com/1", "invalid_url"),
        ("file:///etc/passwd", "invalid_url"),
        ("careers.example.com/1", "invalid_url"),
        ("https://", "invalid_url"),
        ("https://careers.example.com/a b", "invalid_url"),
        ("https://careers.example.com\\@10.0.0.1/", "invalid_url"),
        ("https://" + "a" * 2_100 + ".com/", "invalid_url"),
        ("https://careers.example.com:99999/", "invalid_url"),
        ("https://careers.example.com:8443/1", "blocked_url"),
        ("https://user:secret@careers.example.com/1", "blocked_url"),
        ("https://localhost/", "blocked_url"),
        ("https://127.0.0.1/", "blocked_url"),
        ("https://169.254.169.254/latest/meta-data/", "blocked_url"),
        ("https://[::1]/", "blocked_url"),
        ("https://2130706433/", "blocked_url"),
        ("https://0x7f.1/", "blocked_url"),
        (f"https://{PUBLIC}/", "blocked_url"),
        ("https://printer.local/", "blocked_url"),
        ("https://service.internal/", "blocked_url"),
        ("https://intranet/", "blocked_url"),
        ("https://www.linkedin.com/jobs/view/1", "login_site"),
        ("https://in.linkedin.com/jobs/view/1", "login_site"),
        ("https://www.naukri.com/job-listings-1", "login_site"),
        ("https://in.indeed.com/viewjob?jk=1", "login_site"),
        ("https://www.indeed.co.in/viewjob?jk=1", "login_site"),
        ("https://www.glassdoor.co.in/job", "login_site"),
        ("https://www.instahyre.com/job-1", "login_site"),
        ("https://WWW.LinkedIn.com./jobs", "login_site"),
    ],
)
async def test_fetcher_ssrf_and_limits_table(url: str, code: str) -> None:
    web = Web(html())

    assert await code_of(web, url) == code
    assert web.requests == [], "nothing may leave the server"


@pytest.mark.parametrize(
    "addresses",
    [
        ["127.0.0.1"],
        ["10.1.2.3"],
        ["172.16.0.9"],
        ["192.168.1.1"],
        ["169.254.169.254"],
        ["100.64.0.1"],
        ["0.0.0.0"],  # noqa: S104 (an address to refuse, not to listen on)
        ["224.0.0.1"],
        ["::1"],
        ["fc00::1"],
        ["fe80::1%12"],
        ["::ffff:10.0.0.1"],
        ["2002:0a00:0001::1"],
        ["64:ff9b::a00:1"],
        # One private address among public ones is enough to refuse.
        [PUBLIC, "10.0.0.1"],
    ],
)
async def test_a_name_that_leads_somewhere_private_is_refused(addresses: list[str]) -> None:
    web = Web(html(), addresses={"sneaky.example.com": addresses})

    assert await code_of(web, "https://sneaky.example.com/") == "blocked_url"
    assert web.requests == []


@pytest.mark.parametrize("address", [PUBLIC, "8.8.8.8", "2606:2800:220:1:248:1893:25c8:1946"])
def test_public_addresses_are_allowed(address: str) -> None:
    assert is_public(address)


@pytest.mark.parametrize(
    ("to", "code"),
    [
        ("https://inside.example.com/", "blocked_url"),
        ("https://127.0.0.1/", "blocked_url"),
        ("http://careers.example.com/plain", "invalid_url"),
        ("https://www.linkedin.com/jobs", "login_site"),
    ],
)
async def test_every_redirect_is_checked_again(to: str, code: str) -> None:
    web = Web(redirect(to), html(), addresses={"inside.example.com": ["10.0.0.1"]})

    assert await code_of(web, "https://careers.example.com/") == code
    assert len(web.requests) == 1


async def test_a_relative_redirect_is_followed_and_reported() -> None:
    web = Web(redirect("/jobs/2"), html())

    page = await web.fetch("https://careers.example.com/old")

    assert page.url == "https://careers.example.com/jobs/2"


async def test_endless_redirects_stop() -> None:
    web = Web(*[redirect("/again") for _ in range(10)])

    assert await code_of(web, "https://careers.example.com/") == "fetch_failed"
    assert len(web.requests) == safe_fetch.MAX_REDIRECTS + 1


@pytest.mark.parametrize(
    "answer",
    [
        html("x" * (safe_fetch.MAX_BYTES + 1)),
        html(content_type="application/zip"),
        httpx.Response(403),
        httpx.Response(500),
    ],
    ids=["too-large", "wrong-kind", "login-wall", "broken"],
)
async def test_unusable_pages_end_with_a_plain_message(answer: httpx.Response) -> None:
    assert await code_of(Web(answer), "https://careers.example.com/") == "fetch_failed"


async def test_a_slow_page_is_given_up() -> None:
    async def never(_host: str) -> list[str]:
        await asyncio.sleep(5)
        return [PUBLIC]

    with pytest.raises(AppError) as refused:
        await fetch_page("https://careers.example.com/", resolver=never, time_limit=0.05)

    assert refused.value.code == "fetch_failed"


async def test_a_name_that_does_not_exist_is_explained() -> None:
    web = Web(addresses={"missing.example.com": []})

    assert await code_of(web, "https://missing.example.com/") == "fetch_failed"
