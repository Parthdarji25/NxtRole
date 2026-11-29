"""A resume made by code from the approved facts and the owner's own contact details.
Nothing is added that the facts do not say (FR-140)."""

from collections.abc import Sequence
from typing import Any

from app.ai.privacy import Identity
from app.resume.schemas import Contact, Experience, ResumeText


def contact_of(identity: Identity) -> Contact:
    return Contact(
        name=identity.name[:200],
        email=identity.emails[0] if identity.emails else "",
        phone=identity.phones[0] if identity.phones else "",
        links=identity.links[:6],
    )


def from_facts(facts: Sequence[dict[str, Any]], identity: Identity) -> ResumeText:
    def values(kind: str) -> list[dict[str, Any]]:
        return [fact for fact in facts if fact.get("kind") == kind]

    def line(fact: dict[str, Any]) -> str:
        return str(fact.get("value", ""))[:400]

    roles = values("role")
    achievements = values("achievement")
    experience = [
        Experience(
            title=line(role)[:200],
            company=str(role.get("company") or "")[:200],
            dates=str(role.get("dates") or "")[:200],
            bullets=[
                line(each)
                for each in achievements
                if each.get("company") and each.get("company") == role.get("company")
            ][:12],
        )
        for role in roles[:20]
    ]
    companies = {role.get("company") for role in roles}
    # Achievements not tied to a role listed here are not lost.
    others = [line(a) for a in achievements if a.get("company") not in companies]
    headline = experience[0].title if experience else ""
    years = next((line(f) for f in values("experience_years")), "")
    summary = ""
    if headline and years:
        number = years.split()[0]
        if number.replace(".", "", 1).isdigit():
            summary = f"{headline} with {number} years of experience."
    return ResumeText(
        contact=contact_of(identity),
        headline=headline,
        summary=summary,
        skills=list(dict.fromkeys(line(f)[:200] for f in values("skill")))[:60],
        experience=experience,
        projects=[*(line(f) for f in values("project")), *others][:12],
        education=[
            " · ".join(
                part
                for part in (line(f), str(f.get("company") or ""), str(f.get("dates") or ""))
                if part
            )[:400]
            for f in values("education")
        ][:10],
        certifications=[line(f) for f in values("certification")][:12],
    )
