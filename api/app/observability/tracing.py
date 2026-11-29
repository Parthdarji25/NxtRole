"""AI call traces to Langfuse, only when its keys are set.

Each trace says which task ran, with which prompt and model, how many tokens, how long and
how it ended. The words are never sent. Langfuse's OpenTelemetry address is used, as its
documentation asks (checked 29 Nov 2026). Sending never delays or breaks an answer.
"""

import asyncio
import base64
import json
import secrets
from dataclasses import dataclass
from typing import Any

import httpx
import structlog

from app.config import Settings
from app.observability.breaker import Breaker

PATH = "/api/public/otel/v1/traces"
TIMEOUT_SECONDS = 3.0

log = structlog.get_logger("nxtrole.tracing")
breaker = Breaker()
# Kept until sent, so that they are not forgotten halfway.
_sending: set[asyncio.Task[None]] = set()


@dataclass(frozen=True)
class Call:
    purpose: str
    prompt: str
    model: str
    tokens_in: int
    tokens_out: int
    started_ns: int
    ended_ns: int
    outcome: str


def _attribute(key: str, value: str) -> dict[str, Any]:
    return {"key": key, "value": {"stringValue": value}}


def body(call: Call, environment: str) -> dict[str, Any]:
    name, _, version = call.prompt.partition("@v")
    usage = {"input": call.tokens_in, "output": call.tokens_out}
    attributes = [
        _attribute("langfuse.observation.type", "generation"),
        _attribute("langfuse.observation.model.name", call.model),
        _attribute("langfuse.observation.usage_details", json.dumps(usage)),
        _attribute("langfuse.observation.prompt.name", name),
        _attribute("langfuse.trace.name", call.purpose),
        _attribute("langfuse.trace.metadata.outcome", call.outcome),
        _attribute("langfuse.environment", environment),
    ]
    if version.isdigit():
        attributes.append(
            {"key": "langfuse.observation.prompt.version", "value": {"intValue": version}}
        )
    span = {
        "traceId": secrets.token_hex(16),
        "spanId": secrets.token_hex(8),
        "name": call.purpose,
        "kind": 1,
        "startTimeUnixNano": str(call.started_ns),
        "endTimeUnixNano": str(call.ended_ns),
        "attributes": attributes,
        "status": {"code": 1 if call.outcome == "ok" else 2},
    }
    resource = {"attributes": [_attribute("service.name", "nxtrole-api")]}
    scope = {"scope": {"name": "nxtrole"}, "spans": [span]}
    return {"resourceSpans": [{"resource": resource, "scopeSpans": [scope]}]}


class Tracer:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        self.transport = transport
        self.on = bool(settings.langfuse_public_key and settings.langfuse_secret_key)

    async def send(self, call: Call) -> None:
        if not self.on or not breaker.allows():
            return
        assert self.settings.langfuse_secret_key is not None  # noqa: S101  (it is on)
        pair = (
            f"{self.settings.langfuse_public_key}:"
            f"{self.settings.langfuse_secret_key.get_secret_value()}"
        )
        headers = {
            "Authorization": f"Basic {base64.b64encode(pair.encode()).decode()}",
            "x-langfuse-ingestion-version": "4",
        }
        try:
            async with httpx.AsyncClient(transport=self.transport) as client:
                response = await client.post(
                    f"{self.settings.langfuse_host}{PATH}",
                    json=body(call, self.settings.app_env),
                    headers=headers,
                    timeout=TIMEOUT_SECONDS,
                )
            response.raise_for_status()
        except httpx.HTTPError as error:
            breaker.failed()
            log.warning("trace_not_sent", reason=type(error).__name__)
            return
        breaker.succeeded()

    def later(self, call: Call) -> None:
        """Sends without making the answer wait."""
        if not self.on:
            return
        task = asyncio.get_running_loop().create_task(self.send(call))
        _sending.add(task)
        task.add_done_callback(_sending.discard)
