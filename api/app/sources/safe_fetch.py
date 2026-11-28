"""Reads a web page whose address a person or a job post supplied (NFR-SEC-05, FR-046).

Such an address could point at this computer or its network (server-side request forgery),
so: https only; the name is looked up here and every address it has must be public; the
connection goes to exactly the address that was checked; each redirect is checked again;
size, time and kind are limited; no cookies are kept and nothing personal is sent. Sites
that need a login or forbid automated reading are never opened (D-007).
"""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from app.core.errors import AppError
from app.sources.http import USER_AGENT

MAX_BYTES = 2 * 1024 * 1024
TIMEOUT_SECONDS = 8.0
MAX_REDIRECTS = 3
MAX_URL_LENGTH = 2_000
CONTENT_TYPES = ("text/html", "application/xhtml+xml", "application/json", "application/ld+json")
# Name endings that only mean something inside a private network.
PRIVATE_ENDINGS = (".local", ".localhost", ".internal", ".lan", ".home", ".arpa")
LOGIN_SITES = (
    "linkedin.com",
    "naukri.com",
    "instahyre.com",
    "foundit.in",
    "monsterindia.com",
    "wellfound.com",
)
# Sites with an address in many countries, such as in.indeed.com and indeed.co.in.
LOGIN_SITE_NAMES = ("indeed", "glassdoor")
# Address ranges that carry another address inside them.
NAT64 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))

Resolver = Callable[[str], Awaitable[list[str]]]


@dataclass(frozen=True)
class Page:
    # Where the text came from, after any redirects.
    url: str
    content_type: str
    text: str


def invalid_url() -> AppError:
    return AppError(
        "invalid_url",
        "That doesn't look like a link. It should start with https://",
        status_code=422,
    )


def blocked_url() -> AppError:
    return AppError(
        "blocked_url",
        "NxtRole does not open that address. Fill in the details by hand.",
        status_code=422,
    )


def login_site() -> AppError:
    return AppError(
        "login_site",
        "That site needs a login or does not allow automated reading. Fill in the details "
        "by hand; your link is kept.",
        status_code=422,
    )


def fetch_failed() -> AppError:
    return AppError(
        "fetch_failed",
        "Couldn't read that page. It may need a login or block automated reading. Your link "
        "is kept.",
        status_code=502,
    )


def is_public(address: str) -> bool:
    try:
        parsed = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    if isinstance(parsed, ipaddress.IPv6Address):
        if parsed.ipv4_mapped is not None:
            parsed = parsed.ipv4_mapped
        elif parsed.sixtofour or parsed.teredo or any(parsed in network for network in NAT64):
            return False
    return parsed.is_global and not parsed.is_multicast and not parsed.is_reserved


def _is_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        # Browsers also read forms such as "2130706433" and "0x7f.1" as addresses.
        labels = host.split(".")
        return all(label.isdigit() or label.startswith("0x") for label in labels)
    return True


def is_login_site(host: str) -> bool:
    if any(host == site or host.endswith(f".{site}") for site in LOGIN_SITES):
        return True
    return any(name in host.split(".")[:-1] for name in LOGIN_SITE_NAMES)


def check_url(url: str) -> str:
    """The host of an address NxtRole may try to open, or the reason it may not."""
    if len(url) > MAX_URL_LENGTH or any(ord(character) <= 32 for character in url):
        raise invalid_url()
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise invalid_url() from None
    host = (parts.hostname or "").rstrip(".")
    if parts.scheme != "https" or not host or "\\" in url:
        raise invalid_url()
    if parts.username is not None or parts.password is not None or port not in (None, 443):
        raise blocked_url()
    if _is_address(host) or "." not in host or host.endswith(PRIVATE_ENDINGS):
        raise blocked_url()
    if is_login_site(host):
        raise login_site()
    return host


async def resolve(host: str) -> list[str]:
    found = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return [str(entry[4][0]) for entry in found]


async def fetch_page(
    url: str,
    *,
    resolver: Resolver = resolve,
    transport: httpx.AsyncBaseTransport | None = None,
    time_limit: float = TIMEOUT_SECONDS,
) -> Page:
    try:
        async with asyncio.timeout(time_limit):
            return await _follow(url.strip(), resolver, transport)
    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, OSError, UnicodeError):
        raise fetch_failed() from None


async def _follow(url: str, resolver: Resolver, transport: httpx.AsyncBaseTransport | None) -> Page:
    # trust_env=False: no proxy from the environment may carry the request elsewhere.
    async with httpx.AsyncClient(
        transport=transport, follow_redirects=False, trust_env=False
    ) as client:
        for _ in range(MAX_REDIRECTS + 1):
            host = check_url(url)
            addresses = await resolver(host)
            if not addresses:
                raise fetch_failed()
            if not all(is_public(address) for address in addresses):
                raise blocked_url()
            target = httpx.URL(url)
            name = target.raw_host.decode("ascii")
            # Connect to the checked address, while asking for, and verifying, the name.
            request = client.build_request(
                "GET",
                target.copy_with(host=addresses[0]),
                headers={
                    "Host": name,
                    "User-Agent": USER_AGENT,
                    "Accept": ", ".join(CONTENT_TYPES),
                },
                extensions={"sni_hostname": name},
            )
            response = await client.send(request, stream=True)
            try:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get("location", ""))
                    # A redirect starts with nothing kept from the page before.
                    client.cookies.clear()
                    continue
                return await _read(url, response)
            finally:
                await response.aclose()
    raise fetch_failed()


async def _read(url: str, response: httpx.Response) -> Page:
    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if response.status_code != 200 or content_type not in CONTENT_TYPES:
        raise fetch_failed()
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > MAX_BYTES:
            raise fetch_failed()
    try:
        text = body.decode(response.charset_encoding or "utf-8", errors="replace")
    except LookupError:
        text = body.decode("utf-8", errors="replace")
    return Page(url=url, content_type=content_type, text=text)
