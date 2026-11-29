"""The ATS check: rules a program can explain, counted by code (FR-143, D-009). No tool can
promise how every hiring system ranks a resume, and the screen says so."""

import math
import re

from app.resume.schemas import Ats, Check, ResumeText

# One printed A4 page in the plain layout holds about this much.
LINE_CHARACTERS = 92
PAGE_LINES = 54
DATED = re.compile(r"(19|20)\d{2}|present", re.IGNORECASE)


def printed_lines(body: ResumeText) -> int:
    def wrapped(text: str) -> int:
        return max(1, math.ceil(len(text) / LINE_CHARACTERS)) if text else 0

    # Name, headline and contact.
    lines = 3 + wrapped(body.summary)
    if body.skills:
        lines += 2 + wrapped(", ".join(body.skills))
    if body.experience:
        lines += 2
        for job in body.experience:
            lines += 1 + sum(wrapped(bullet) for bullet in job.bullets)
    for part in (body.projects, body.education, body.certifications):
        if part:
            lines += 2 + sum(wrapped(item) for item in part)
    return lines


def check(body: ResumeText, blanks: list[str]) -> Ats:
    lines = printed_lines(body)
    bullets = [bullet for job in body.experience for bullet in job.bullets]
    found: list[tuple[str, bool, int, str]] = [
        ("Your name", bool(body.contact.name), 5, "Add your name."),
        ("Email address", bool(body.contact.email), 15, "Add an email address."),
        ("Phone number", bool(body.contact.phone), 10, "Add a phone number."),
        (
            "Experience section",
            bool(body.experience or body.projects),
            15,
            "Add your experience or projects.",
        ),
        ("Skills section", len(body.skills) >= 3, 10, "List at least three skills."),
        ("Education section", bool(body.education), 10, "Add your education."),
        (
            "Dates on each role",
            all(DATED.search(job.dates) for job in body.experience),
            10,
            "Give every role its dates, such as Jan 2024 - Present.",
        ),
        (
            "What you did in each role",
            all(job.bullets for job in body.experience),
            10,
            "Add at least one line under every role.",
        ),
        (
            "Results with numbers",
            not bullets or any(re.search(r"\d", bullet) for bullet in bullets),
            5,
            "Add a number you can stand behind to at least one line.",
        ),
        (
            "Fits one page",
            lines <= PAGE_LINES,
            10,
            "It is likely longer than one page. Shorten the longest lines.",
        ),
    ]
    checks = [
        Check(label=label, ok=ok, points=points, fix="" if ok else fix)
        for label, ok, points, fix in found
    ]
    if blanks:
        checks.append(
            Check(
                label="No blanks left",
                ok=False,
                points=0,
                fix=f"Fill in {', '.join(blanks)} before you send it.",
            )
        )
    # What gains most comes first among the ones to fix.
    checks.sort(key=lambda c: (c.ok, -c.points if c.points else -1_000))
    return Ats(
        score=sum(c.points for c in checks if c.ok),
        checks=checks,
        lines=lines,
        one_page=lines <= PAGE_LINES,
    )
