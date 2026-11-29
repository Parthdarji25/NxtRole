"""Shared steps for the pipeline tests."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import update

from app.ai.transport import Transport
from app.companies.detect import FetchPage
from app.config import Settings
from app.core.time import IST
from app.db.models import Application
from tests.integration.factories import owner_session
from tests.integration.matching_world import World, world


def with_ai(settings: Settings) -> Settings:
    """A key and generous limits; the tests stand in for the provider."""
    return settings.model_copy(
        update={
            "groq_api_key": SecretStr("test"),
            "groq_zdr_confirmed_on": date(2026, 11, 1),
            "ai_tokens_per_minute": 10_000_000,
            "ai_tokens_per_day": 100_000_000,
            "ai_requests_per_minute": 10_000,
            "ai_requests_per_day": 100_000,
        }
    )


def with_integrations(settings: Settings) -> Settings:
    """An encryption key and Google credentials; the tests stand in for Google."""
    return settings.model_copy(
        update={
            "app_encryption_key": SecretStr(Fernet.generate_key().decode()),
            "google_oauth_client_id": "test-client",
            "google_oauth_client_secret": SecretStr("test-secret"),
            "public_url": "https://nxtrole.example",
        }
    )


def india_today() -> date:
    return datetime.now(UTC).astimezone(IST).date()


def in_days(days: int) -> str:
    return (india_today() + timedelta(days=days)).isoformat()


class Pipeline:
    def __init__(self, me: World) -> None:
        self.me = me

    async def applied(self, title: str = "Frontend Developer", company: str | None = None) -> str:
        """A job at a watched company, marked as applied. Returns the card's id."""
        company_id = await self.me.company(company) if company else None
        job_id = await self.me.job(title, company_id=company_id)
        done = await self.me.call("POST", f"/api/jobs/{job_id}/applied")
        assert done.status_code == 200, done.text
        board = await self.me.get("/api/applications")
        [card] = [c for c in board["cards"] if c["job_id"] == str(job_id)]
        return str(card["id"])

    async def card(self, application_id: str) -> dict[str, Any]:
        return dict((await self.me.get(f"/api/applications/{application_id}"))["card"])

    async def detail(self, application_id: str) -> dict[str, Any]:
        return await self.me.get(f"/api/applications/{application_id}")

    async def do(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        status: int = 200,
        **options: Any,
    ) -> dict[str, Any]:
        response = await self.me.call(method, path, body, **options)
        assert response.status_code == status, response.text
        return dict(response.json()) if response.content else {}

    async def add_round(
        self, application_id: str, days: int = 5, status: int = 201, **values: Any
    ) -> dict[str, Any]:
        card = await self.card(application_id)
        body = {
            "kind": "technical",
            "date": in_days(days),
            "time": "3:00 PM",
            "version": card["version"],
        } | values
        return await self.do("POST", f"/api/applications/{application_id}/rounds", body, status)

    async def offer(self, application_id: str, status: int = 200, **terms: Any) -> dict[str, Any]:
        card = await self.card(application_id)
        offer = {"fixed": 1_900_000, "reply_by": in_days(10)} | terms
        return await self.do(
            "PUT",
            f"/api/applications/{application_id}/offer",
            {"offer": offer, "version": card["version"]},
            status,
        )

    async def to_offer(self, company: str, **terms: Any) -> str:
        application_id = await self.applied(company=company)
        await self.add_round(application_id)
        await self.offer(application_id, **terms)
        return application_id

    async def sent_days_ago(self, application_id: str, days: int) -> None:
        """Moves the sending date back, as if time had passed."""
        moment = datetime.now(UTC) - timedelta(days=days)
        async with owner_session(self.me.settings) as db:
            await db.execute(
                update(Application)
                .where(Application.id == uuid.UUID(application_id))
                .values(applied_at=moment)
            )


@asynccontextmanager
async def pipeline(
    settings: Settings,
    transport: Transport | None = None,
    fetch_page: FetchPage | None = None,
    google: httpx.AsyncClient | None = None,
) -> AsyncIterator[Pipeline]:
    async with world(settings, transport=transport, fetch_page=fetch_page, google=google) as me:
        yield Pipeline(me)
