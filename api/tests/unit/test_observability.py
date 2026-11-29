"""Error reports, traces and circuit breakers: nothing personal leaves, and a failing
service never breaks NxtRole."""

import json
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.config import Settings
from app.observability import errors, scrub, tracing
from app.observability.breaker import Breaker

SETTINGS: dict[str, Any] = {
    "database_url": SecretStr("postgresql+psycopg://a:b@localhost/x"),
    "redis_url": SecretStr("redis://localhost/0"),
}


@pytest.mark.parametrize(
    ("raw", "gone"),
    [
        ("Failed for meera@example.com", "meera@example.com"),
        ("Call +91 98765 43210 now", "98765"),
        ("Authorization: Bearer abc.def-ghi", "abc.def"),
        ("token nxr_live_1234567890abcdef", "1234567890"),
        ("gsk_secretvalue123", "secretvalue"),
        ("postgresql+psycopg://user:pass@db/x", "pass"),
        ("jwt eyJhbGci.eyJzdWIi.c2lnbmF0dXJl", "c2lnbmF0"),
    ],
)
def test_the_scrubber_removes_personal_data_and_secrets(raw: str, gone: str) -> None:
    assert gone not in scrub.text(raw)


def test_an_error_report_keeps_no_request_data() -> None:
    report = {
        "user": {"email": "meera@example.com"},
        "extra": {"resume": "text"},
        "breadcrumbs": [{"message": "x"}],
        "request": {
            "method": "POST",
            "url": "https://x/api/profile?email=meera@example.com",
            "data": {"name": "Meera"},
            "headers": {"Authorization": "Bearer abc"},
        },
        "exception": {
            "values": [
                {
                    "value": "bad email meera@example.com",
                    "stacktrace": {"frames": [{"function": "f", "vars": {"text": "secret"}}]},
                }
            ]
        },
    }

    cleaned = json.dumps(scrub.event(report))

    for gone in ("meera", "Bearer", "secret", "resume", "breadcrumbs"):
        assert gone not in cleaned.lower() if gone == "meera" else gone not in cleaned
    assert '"function": "f"' in cleaned


def test_error_reports_are_off_without_a_dsn() -> None:
    assert errors.start(Settings(_env_file=None, **SETTINGS)) is False


def call() -> tracing.Call:
    return tracing.Call(
        "ask_plan", "ask_plan@v1", "openai/gpt-oss-20b", 900, 40, 1, 2_000_000, "ok"
    )


async def test_a_trace_holds_counts_and_no_words() -> None:
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={})

    settings = Settings(
        _env_file=None,
        langfuse_public_key="pk-test",
        langfuse_secret_key=SecretStr("sk-test"),
        **SETTINGS,
    )
    await tracing.Tracer(settings, httpx.MockTransport(answer)).send(call())

    [request] = sent
    assert request.url.path == "/api/public/otel/v1/traces"
    assert request.headers["authorization"].startswith("Basic ")
    attributes = {
        a["key"]: a["value"]
        for a in json.loads(request.content)["resourceSpans"][0]["scopeSpans"][0]["spans"][0][
            "attributes"
        ]
    }
    assert attributes["langfuse.observation.model.name"]["stringValue"] == "openai/gpt-oss-20b"
    assert json.loads(attributes["langfuse.observation.usage_details"]["stringValue"]) == {
        "input": 900,
        "output": 40,
    }
    assert "langfuse.observation.input" not in attributes


async def test_tracing_off_or_down_never_fails() -> None:
    off = tracing.Tracer(Settings(_env_file=None, **SETTINGS))
    await off.send(call())

    def down(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no")

    settings = Settings(
        _env_file=None,
        langfuse_public_key="pk",
        langfuse_secret_key=SecretStr("sk"),
        **SETTINGS,
    )
    tracing.breaker.succeeded()
    await tracing.Tracer(settings, httpx.MockTransport(down)).send(call())
    assert tracing.breaker.failures == 1
    tracing.breaker.succeeded()


def test_a_breaker_opens_after_repeated_failures_and_tries_again_later() -> None:
    now = [0.0]
    breaker = Breaker(threshold=3, cooldown_seconds=60, clock=lambda: now[0])

    for _ in range(3):
        assert breaker.allows()
        breaker.failed()
    assert not breaker.allows()
    now[0] = 61.0
    assert breaker.allows()
    breaker.failed()
    assert not breaker.allows()
    now[0] = 130.0
    breaker.succeeded()
    assert breaker.allows()
    assert breaker.failures == 0
