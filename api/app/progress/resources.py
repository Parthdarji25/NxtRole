"""Reading for a topic: a short list of official pages, chosen by code. The AI never
supplies web addresses, because it can invent them."""

import re

from app.progress.schemas import Resource

MDN = "https://developer.mozilla.org/en-US/docs"

# (words that name the topic, label, address, where it is from)
PAGES: tuple[tuple[str, str, str, str], ...] = (
    (
        r"event loop|microtask",
        "The event loop",
        "https://javascript.info/event-loop",
        "javascript.info",
    ),
    (r"closure", "Closures", f"{MDN}/Web/JavaScript/Guide/Closures", "MDN"),
    (r"promise|async", "Using promises", f"{MDN}/Web/JavaScript/Guide/Using_promises", "MDN"),
    (r"javascript|\bjs\b", "JavaScript guide", f"{MDN}/Web/JavaScript/Guide", "MDN"),
    (
        r"typescript",
        "TypeScript handbook",
        "https://www.typescriptlang.org/docs/handbook/intro.html",
        "typescriptlang.org",
    ),
    (r"react", "Learn React", "https://react.dev/learn", "react.dev"),
    (r"next\.?js", "Next.js documentation", "https://nextjs.org/docs", "nextjs.org"),
    (r"graphql", "Learn GraphQL", "https://graphql.org/learn/", "graphql.org"),
    (
        r"\bjest\b|unit test|testing",
        "Jest: getting started",
        "https://jestjs.io/docs/getting-started",
        "jestjs.io",
    ),
    (
        r"playwright|end.to.end",
        "Playwright documentation",
        "https://playwright.dev/docs/intro",
        "playwright.dev",
    ),
    (r"storybook", "Storybook documentation", "https://storybook.js.org/docs", "storybook.js.org"),
    (
        r"accessib|a11y|aria",
        "ARIA patterns",
        "https://www.w3.org/WAI/ARIA/apg/patterns/",
        "W3C WAI",
    ),
    (
        r"\bcss\b|layout|flexbox|grid",
        "CSS layout",
        f"{MDN}/Learn_web_development/Core/CSS_layout",
        "MDN",
    ),
    (r"performance|web vitals", "Web performance", f"{MDN}/Web/Performance", "MDN"),
    (r"\bhttp\b|\brest\b|api design", "HTTP overview", f"{MDN}/Web/HTTP/Guides/Overview", "MDN"),
    (r"python", "The Python tutorial", "https://docs.python.org/3/tutorial/", "python.org"),
    (
        r"\bsql\b|postgres|database",
        "PostgreSQL tutorial",
        "https://www.postgresql.org/docs/current/tutorial.html",
        "postgresql.org",
    ),
    (
        r"docker|container",
        "Docker: get started",
        "https://docs.docker.com/get-started/",
        "docker.com",
    ),
    (
        r"kubernetes|\bk8s\b",
        "Kubernetes basics",
        "https://kubernetes.io/docs/tutorials/kubernetes-basics/",
        "kubernetes.io",
    ),
    (r"\bgit\b", "Pro Git book", "https://git-scm.com/book/en/v2", "git-scm.com"),
    (r"node", "Learn Node.js", "https://nodejs.org/en/learn", "nodejs.org"),
    (
        r"\baws\b|amazon web",
        "AWS getting started",
        "https://aws.amazon.com/getting-started/",
        "aws.amazon.com",
    ),
    (
        r"system design",
        "System design primer",
        "https://github.com/donnemartin/system-design-primer",
        "github.com",
    ),
)
MOST = 2


def resources_for(topic: str) -> list[Resource]:
    found = [
        Resource(label=label, url=url, source=source)
        for pattern, label, url, source in PAGES
        if re.search(pattern, topic, re.IGNORECASE)
    ]
    return found[:MOST]
