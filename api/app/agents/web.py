"""Reading public pages for research: words, headlines and links out of a page. The page is
untrusted: only plain text and https links come out, and nothing in it is run or followed
as an instruction."""

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

TEXT_LIMIT = 6_000
MOST_LINKS = 200
MOST_HEADLINES = 40
SKIPPED = frozenset({"script", "style", "noscript", "template", "svg", "nav", "footer"})
HEADLINES = frozenset({"h1", "h2", "h3"})
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


@dataclass
class Link:
    url: str
    text: str


@dataclass
class Headline:
    title: str
    date: str | None = None


@dataclass
class Reading:
    title: str = ""
    description: str = ""
    text: str = ""
    links: list[Link] = field(default_factory=list)
    headlines: list[Headline] = field(default_factory=list)


class _Reader(HTMLParser):
    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base = base
        self.out = Reading()
        self.words: list[str] = []
        self.skip = 0
        self.title = False
        self.link: Link | None = None
        self.headline: list[str] | None = None
        self.dated: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if tag in SKIPPED:
            self.skip += 1
        elif tag == "title":
            self.title = True
        elif tag == "meta":
            name = (values.get("property") or values.get("name") or "").lower()
            if name in ("description", "og:description") and not self.out.description:
                self.out.description = " ".join(values.get("content", "").split())[:500]
        elif tag == "a" and values.get("href") and len(self.out.links) < MOST_LINKS:
            url = urljoin(self.base, values["href"].strip())
            if urlsplit(url).scheme == "https":
                self.link = Link(url, "")
        elif tag == "time" and DATE.match(values.get("datetime", "")):
            self.dated = values["datetime"][:10]
        elif tag in HEADLINES:
            self.headline = []

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIPPED:
            self.skip = max(0, self.skip - 1)
        elif tag == "title":
            self.title = False
        elif tag == "a" and self.link is not None:
            self.link.text = " ".join(self.link.text.split())
            self.out.links.append(self.link)
            self.link = None
        elif tag in HEADLINES and self.headline is not None:
            title = " ".join(" ".join(self.headline).split())
            if len(title) > 8 and len(self.out.headlines) < MOST_HEADLINES:
                self.out.headlines.append(Headline(title[:200], self.dated))
                self.dated = None
            self.headline = None

    def handle_data(self, data: str) -> None:
        # Links in menus and footers still lead somewhere worth knowing.
        if self.link is not None:
            self.link.text += data
        if self.title:
            self.out.title += data
        elif not self.skip:
            self.words.append(data)
            if self.headline is not None:
                self.headline.append(data)


def read(html: str, url: str) -> Reading:
    reader = _Reader(url)
    reader.feed(html)
    reader.close()
    reading = reader.out
    reading.title = " ".join(reading.title.split())[:200]
    reading.text = " ".join(" ".join(reader.words).split())[:TEXT_LIMIT]
    return reading


def host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def same_site(url: str, domain: str) -> bool:
    found = host(url)
    return found == domain or found.endswith(f".{domain}")
