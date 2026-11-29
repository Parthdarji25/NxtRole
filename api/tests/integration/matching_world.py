"""A person who watches one company, with jobs that tests describe field by field."""

import secrets
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.transport import Transport
from app.companies.detect import FetchPage
from app.config import Settings
from app.db.models import Company, CompanyWatch, File, Job, ProfileVersion, Source, TrustCheck
from app.db.session import create_engine, create_session_factory
from app.matching.embed import Embedder
from app.trust import rules
from tests.integration.auth_helpers import Device, api, device, make_user
from tests.integration.factories import owner_session
from tests.matching_helpers import WordEmbedder

DESCRIPTION = (
    "We are hiring a frontend developer to build the web pages our customers use every day. "
    "You will work with React and TypeScript in a small team, review code, write tests and "
    "improve how fast the pages load. We ask for three to five years of experience building "
    "web applications, a good eye for accessibility, and clear written English. The role is "
    "based in Pune with two days a week in the office. You will own features from the first "
    "sketch to release, talk with designers and product managers, and help newer developers. "
    "We value people who explain their choices, ask questions early and finish what they start."
)
FACTS = [
    {"fact_id": "f1", "kind": "role", "value": "Frontend Developer", "source": "you"},
    {"fact_id": "f2", "kind": "skill", "value": "React", "source": "you"},
    {"fact_id": "f3", "kind": "skill", "value": "TypeScript", "source": "you"},
    {"fact_id": "f4", "kind": "experience_years", "value": "4 years", "source": "you"},
]
NAME = "Meera Iyer"
IDENTITY = {"name": NAME, "emails": ["meera.iyer@example.com"], "phones": ["+91 98765 43210"]}


@dataclass
class World:
    settings: Settings
    client: httpx.AsyncClient
    device: Device
    user_id: uuid.UUID
    company_id: uuid.UUID
    # Connections as the limited user the app uses.
    sessions: async_sessionmaker[AsyncSession]

    async def job(
        self,
        title: str = "Frontend Developer",
        *,
        level: str = "high",
        company_id: uuid.UUID | None = None,
        added_by: uuid.UUID | None = None,
        **values: Any,
    ) -> uuid.UUID:
        token = secrets.token_hex(8)
        fields: dict[str, Any] = {
            "title": title,
            "normalized_title": title.casefold(),
            "description_text": DESCRIPTION,
            "content_hash": token,
            "fingerprint": token,
        }
        async with owner_session(self.settings) as db:
            kind = "manual" if added_by else "greenhouse"
            source = (await db.scalars(select(Source.id).where(Source.kind == kind))).one()
            job = Job(
                company_id=company_id or self.company_id,
                source_id=source,
                external_id=token,
                added_by_user_id=added_by,
                **(fields | values),
            )
            db.add(job)
            await db.flush()
            db.add(
                TrustCheck(
                    job_id=job.id, rules_version=rules.RULES_VERSION, level=level, signals=[]
                )
            )
            return job.id

    async def company(self, name: str, *, watched: bool = True) -> uuid.UUID:
        async with owner_session(self.settings) as db:
            company = Company(name=name, normalized_name=name.casefold())
            db.add(company)
            await db.flush()
            if watched:
                db.add(CompanyWatch(user_id=self.user_id, company_id=company.id))
            return company.id

    async def profile(self, facts: list[dict[str, Any]] | None = None, number: int = 1) -> None:
        async with owner_session(self.settings) as db:
            old = (
                await db.scalars(
                    select(ProfileVersion).where(
                        ProfileVersion.user_id == self.user_id, ProfileVersion.status == "approved"
                    )
                )
            ).first()
            if old is not None:
                old.status = "superseded"
                await db.flush()
            resume = File(
                user_id=self.user_id,
                kind="resume",
                storage_path=secrets.token_hex(8),
                original_name="resume.pdf",
                content_type="application/pdf",
                size_bytes=1,
                hidden_identity=IDENTITY,
            )
            db.add(resume)
            await db.flush()
            db.add(
                ProfileVersion(
                    user_id=self.user_id,
                    version_no=number,
                    status="approved",
                    facts=facts or FACTS,
                    source_file_id=resume.id,
                    approved_at=datetime.now(UTC),
                )
            )

    async def call(
        self, method: str, path: str, body: object = None, **options: Any
    ) -> httpx.Response:
        headers = self.device.headers | options.pop("headers", {})
        return await self.client.request(method, path, json=body, headers=headers, **options)

    async def get(self, path: str, **params: Any) -> dict[str, Any]:
        response = await self.call("GET", path, params=params)
        assert response.status_code == 200, response.text
        return dict(response.json())

    async def listed(self, **params: Any) -> list[str]:
        return [job["title"] for job in (await self.get("/api/jobs", **params))["items"]]


@asynccontextmanager
async def world(
    settings: Settings,
    *,
    transport: Transport | None = None,
    embedder: Embedder | None = None,
    fetch_page: FetchPage | None = None,
    google: httpx.AsyncClient | None = None,
) -> AsyncIterator[World]:
    account = await make_user(settings)
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        async with api(
            settings,
            transport=transport,
            embedder=embedder or WordEmbedder(),
            fetch_page=fetch_page,
            google=google,
        ) as client:
            made = World(
                settings,
                client,
                await device(client),
                account.user.id,
                uuid.uuid4(),
                create_session_factory(engine),
            )
            made.company_id = await made.company("Acme Labs")
            yield made
    finally:
        await engine.dispose()
