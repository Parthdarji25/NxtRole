"""Settings > Connections: tokens, the tools shared and the recent calls (FR-178 to
FR-183)."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.connections import server, tokens
from app.connections.models import McpToken
from app.core.deps import CurrentUser

router = APIRouter(prefix="/api/mcp", tags=["connections"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class NewToken(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    scopes: Annotated[list[tokens.Scope], Field(min_length=1, max_length=len(tokens.SCOPES))]


class TokenOut(BaseModel):
    id: uuid.UUID
    name: str
    prefix: str
    scopes: list[str]
    created_at: datetime
    last_used_at: datetime | None


class MadeToken(BaseModel):
    # Shown this once. It cannot be read again.
    token: str
    details: TokenOut


class Tool(BaseModel):
    name: str
    scope: str
    about: str


class Call(BaseModel):
    at: datetime
    tool: str
    token: str
    status: str
    duration_ms: int


class Connections(BaseModel):
    tokens: list[TokenOut]
    tools: list[Tool]
    never: list[str]
    calls: list[Call]


def _out(row: McpToken) -> TokenOut:
    return TokenOut(
        id=row.id,
        name=row.name,
        prefix=row.prefix,
        scopes=row.scopes,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
    )


@router.get("", response_model=Connections)
async def connections(current: CurrentUser) -> Connections:
    db, user_id = current.db, current.user.id
    return Connections(
        tokens=[_out(row) for row in await tokens.listed(db, user_id)],
        tools=[Tool(**offered.__dict__) for offered in server.OFFERED],
        never=list(server.NEVER_SHARED),
        calls=[
            Call(
                at=call.created_at,
                tool=call.tool,
                token=name,
                status=call.status,
                duration_ms=call.duration_ms,
            )
            for call, name in await tokens.calls(db, user_id)
        ],
    )


@router.post("/tokens", response_model=MadeToken, status_code=201)
async def create(body: NewToken, current: CurrentUser) -> MadeToken:
    row, secret = await tokens.create(current.db, current.user.id, body.name, body.scopes)
    return MadeToken(token=secret, details=_out(row))


@router.delete("/tokens/{token_id}", status_code=204)
async def revoke(token_id: uuid.UUID, current: CurrentUser) -> Response:
    await tokens.revoke(current.db, current.user.id, token_id)
    return Response(status_code=204)
