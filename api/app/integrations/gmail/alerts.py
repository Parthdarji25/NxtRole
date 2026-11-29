"""Jobs in a job-alert email (FR-191).

The plain-text alerts list each job as a few lines followed by its link: title, company,
place. A block that does not fit that shape is counted as unreadable and nothing is
guessed. The links are kept for the owner to open; NxtRole never reads those sites, which
need a sign-in (golden rule 5).
"""

import re
from dataclasses import dataclass

MOST_JOBS = 25
LINKS = {
    "linkedin.com": re.compile(
        r"https://(?:[a-z]{2,3}\.)?linkedin\.com/(?:comm/)?jobs/view/(?:[\w%-]*-)?(\d{6,})[^\s<>\"]*"
    ),
    "naukri.com": re.compile(r"(https://(?:www\.)?naukri\.com/job-listings-[^\s?<>\"]+)[^\s<>\"]*"),
    "instahyre.com": re.compile(r"(https://(?:www\.)?instahyre\.com/job-[^\s?<>\"]+)[^\s<>\"]*"),
}
ANY_LINK = re.compile(r"https?://\S+")
# Lines that are buttons and headings, not part of a job.
NOISE = re.compile(
    r"^(?:view(?: this)? job|apply(?: now)?|see (?:all|more)|jobs? (?:for you|alert)|"
    r"your job alert|manage|unsubscribe|new jobs?|top job picks|recommended|"
    r"\d+ (?:new )?jobs?|this email|hi |dear |actively (?:hiring|recruiting)|easy apply|"
    r"promoted|be an early applicant|[-=_*·•]{3,}|\d+ (?:applicants?|connections?|school))",
    re.IGNORECASE,
)
LABEL = re.compile(r"^(?:title|job title|role|company|location)\s*:\s*", re.IGNORECASE)
AT = re.compile(r"^(?P<title>.{3,120}?)\s+at\s+(?P<company>.{2,120})$")
LONGEST = 160


@dataclass(frozen=True)
class AlertJob:
    title: str
    company: str
    location: str
    link: str


@dataclass(frozen=True)
class Alert:
    jobs: list[AlertJob]
    unreadable: int


def sender_of(domain: str) -> str | None:
    """Which alert service a sender's domain belongs to."""
    domain = domain.casefold()
    return next((known for known in LINKS if domain == known or domain.endswith(f".{known}")), None)


def _link(service: str, found: re.Match[str]) -> str:
    # Tracking parts are dropped, so that the same job always has the same link.
    if service == "linkedin.com":
        return f"https://www.linkedin.com/jobs/view/{found.group(1)}"
    return found.group(1)


def _usable(lines: list[str]) -> list[str]:
    usable = []
    for line in lines:
        cleaned = " ".join(ANY_LINK.sub(" ", line).split())
        cleaned = LABEL.sub("", cleaned).strip(" :|-–")
        if cleaned and len(cleaned) <= LONGEST and not NOISE.match(cleaned):
            usable.append(cleaned)
    return usable


def parse(service: str, body: str) -> Alert:
    pattern = LINKS[service]
    jobs: dict[str, AlertJob] = {}
    unreadable = 0
    block: list[str] = []
    for line in body.replace("\r", "").split("\n"):
        found = pattern.search(line)
        if found is None:
            if line.strip():
                block.append(line)
            else:
                # A blank line starts a new job, once there is something to keep apart.
                block.append("")
            continue
        link = _link(service, found)
        lines = [*block, line[: found.start()]]
        # The job is the last group of lines before the link.
        while lines and not lines[-1].strip():
            lines.pop()
        last_blank = max((i for i, text in enumerate(lines) if not text.strip()), default=-1)
        group = _usable(lines[last_blank + 1 :])
        if len(group) < 2 and not (group and AT.match(group[-1])):
            group = _usable(lines)[-3:]
        block = []
        if link in jobs:
            continue
        job = None
        single = AT.match(group[-1]) if group else None
        if single and len(group) == 1:
            job = AlertJob(single["title"], single["company"], "", link)
        elif len(group) >= 2:
            title, company, *rest = group[-3:] if len(group) >= 3 else group
            job = AlertJob(title, company, rest[0] if rest else "", link)
        if job is None or len(job.title) < 3:
            unreadable += 1
            continue
        jobs[link] = job
        if len(jobs) >= MOST_JOBS:
            break
    return Alert(list(jobs.values()), unreadable)
