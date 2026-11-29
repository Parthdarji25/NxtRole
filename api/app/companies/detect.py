"""Finds a company's public job board from its name or careers page, in code (D-056).

An address that is already a board is recognised. Any other careers page is read safely and
searched for a link to a board. A name is tried as a board name on each source. Every board
found is read once, so the owner sees its real jobs before agreeing to watch it.
"""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote, urlsplit

from app.agents import web
from app.core.errors import AppError
from app.jobs.fetch import ADAPTERS
from app.jobs.identity import company_key
from app.jobs.normalize import normalize
from app.sources import safe_fetch
from app.sources.base import TOKEN, BoardNotFound, JsonGetter, SourceError
from app.sources.lever import EU_PREFIX

# Words of a link that leads to a company's openings.
CAREER_WORDS = ("career", "jobs", "join us", "openings", "work with us", "hiring")
# The most boards read for one search, so a search stays quick and polite.
MOST_TRIES = 6
SAMPLE_TITLES = 3

GREENHOUSE_HOSTS = frozenset(
    {"boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io",
     "boards.eu.greenhouse.io", "boards-api.greenhouse.io"}
)  # fmt: skip
LEVER_HOSTS = frozenset({"jobs.lever.co", "jobs.eu.lever.co"})
ASHBY_HOSTS = frozenset({"jobs.ashbyhq.com"})
LINKS_IN_A_PAGE = re.compile(
    r"https?://(?:[a-z0-9-]+\.)*(?:greenhouse\.io|lever\.co|ashbyhq\.com)/[^\s\"'<>\\)]+",
    re.IGNORECASE,
)
# Path parts that are not a company's board.
NOT_BOARDS = frozenset({"embed", "v1", "boards", "api", "posting-api", "job-board"})
NAMES = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby"}

FetchPage = Callable[[str], Awaitable[safe_fetch.Page]]


@dataclass(frozen=True)
class BoardAddress:
    kind: str
    token: str


@dataclass(frozen=True)
class FoundBoard:
    kind: str
    token: str
    # Jobs listed now, and how many of them are in India or open to it.
    open_jobs: int
    shown_jobs: int
    sample_titles: list[str]


@dataclass
class Detection:
    # What was typed, tidied into a name to show.
    name: str
    careers_url: str | None
    found: FoundBoard | None = None
    # What was done, in words, for the screen.
    steps: list[str] = field(default_factory=list)


def board_from_url(url: str) -> BoardAddress | None:
    """The board an address belongs to, if it is a board address."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    path = [unquote(piece) for piece in parts.path.split("/") if piece]
    if host in GREENHOUSE_HOSTS:
        kind = "greenhouse"
        if path[:1] == ["embed"]:
            path = parse_qs(parts.query).get("for", [])
        elif path[:2] == ["v1", "boards"]:
            path = path[2:]
    elif host in LEVER_HOSTS:
        kind = "lever"
    elif host in ASHBY_HOSTS:
        kind = "ashby"
    else:
        return None
    if not path or path[0].lower() in NOT_BOARDS or not TOKEN.fullmatch(path[0]):
        return None
    token = path[0]
    if host == "jobs.eu.lever.co":
        token = EU_PREFIX + token
    return BoardAddress(kind, token)


def boards_in_page(html: str) -> list[BoardAddress]:
    found = (board_from_url(match.group(0)) for match in LINKS_IN_A_PAGE.finditer(html))
    return list(dict.fromkeys(board for board in found if board))


def guesses(name: str) -> list[BoardAddress]:
    """ "Acme Labs" may be "acmelabs" or "acme-labs" on any source."""
    words = company_key(name).split()
    if not words:
        return []
    names = dict.fromkeys(["".join(words), "-".join(words)])
    return [
        BoardAddress(kind, token) for token in names if TOKEN.fullmatch(token) for kind in ADAPTERS
    ]


async def read_board(client: JsonGetter, board: BoardAddress, name: str) -> FoundBoard:
    """Reads the board once. Raises `SourceError`."""
    postings = await ADAPTERS[board.kind].fetch(client, board.token)
    shown = [draft for p in postings if (draft := normalize(p, name)) is not None]
    return FoundBoard(
        kind=board.kind,
        token=board.token,
        open_jobs=len(postings),
        shown_jobs=len(shown),
        sample_titles=[draft.title for draft in shown[:SAMPLE_TITLES]],
    )


def _name_from(board: BoardAddress) -> str:
    plain = board.token.removeprefix(EU_PREFIX).replace("-", " ").replace("_", " ")
    return plain.title()


async def _try(
    client: JsonGetter, boards: list[BoardAddress], result: Detection, *, first_wins: bool
) -> None:
    for board in boards[:MOST_TRIES]:
        try:
            found = await read_board(client, board, result.name)
        except BoardNotFound:
            continue
        except SourceError as error:
            result.steps.append(f"Could not check {NAMES[board.kind]}: {error.message}")
            continue
        best = result.found
        if best is None or found.open_jobs > best.open_jobs:
            result.found = found
        if first_wins or found.open_jobs:
            break


async def _further(
    page: safe_fetch.Page, typed: str, result: Detection, fetch_page: FetchPage
) -> list[BoardAddress]:
    """One step further, such as from a home page to its "Careers" page, on the same site
    only (FR-028)."""
    reading = web.read(page.text, page.url)
    site = web.host(page.url)
    for link in reading.links:
        words = f"{link.text} {urlsplit(link.url).path}".lower()
        if (
            link.url not in (page.url, typed)
            and web.same_site(link.url, site)
            and any(word in words for word in CAREER_WORDS)
        ):
            try:
                found = await fetch_page(link.url)
            except AppError as error:
                result.steps.append(f"Could not open the careers link: {error.message}")
                return []
            result.steps.append("Followed its careers link")
            result.careers_url = link.url
            return [*boards_in_page(found.url), *boards_in_page(found.text)]
    return []


async def detect(
    client: JsonGetter, typed: str, *, fetch_page: FetchPage = safe_fetch.fetch_page
) -> Detection:
    """`typed` is a company name or the address of its careers page."""
    typed = " ".join(typed.split())
    is_address = "://" in typed or ("." in typed and "/" in typed and " " not in typed)
    if is_address:
        url = typed if "://" in typed else f"https://{typed}"
        direct = board_from_url(url)
        if direct:
            result = Detection(name=_name_from(direct), careers_url=url)
            await _try(client, [direct], result, first_wins=True)
        else:
            # Refused and unreadable pages raise an `AppError` with a plain message.
            page = await fetch_page(url)
            host = (urlsplit(page.url).hostname or "").removeprefix("www.")
            labels = [label for label in host.split(".") if label not in ("careers", "jobs")]
            result = Detection(name=(labels[0] if labels else host).title(), careers_url=url)
            result.steps.append("Read the careers page")
            boards = [*boards_in_page(page.url), *boards_in_page(page.text)]
            if not boards:
                boards = await _further(page, url, result, fetch_page)
            await _try(client, boards, result, first_wins=False)
    else:
        if len(typed) < 2:
            raise AppError("invalid_name", "Enter a company name or its careers page.", 422)
        result = Detection(name=typed, careers_url=None)
        await _try(client, guesses(typed), result, first_wins=False)

    if result.found:
        found = result.found
        result.steps.append(f"It uses {NAMES[found.kind]}, which has a public job feed")
        result.steps.append(
            f"Tested the feed: {found.open_jobs} open jobs, {found.shown_jobs} in India or "
            "open to it"
        )
    else:
        result.steps.append("No public job feed found on Greenhouse, Lever or Ashby")
    return result
