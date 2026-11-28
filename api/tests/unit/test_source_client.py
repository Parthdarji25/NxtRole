"""Calls to job sources: polite, patient and clear about failure (FR-030, E-20). No network."""

import httpx
import pytest

from app.sources import http as source_http
from app.sources.base import (
    BadResponse,
    BoardNotFound,
    SourceRateLimited,
    SourceUnavailable,
)
from app.sources.http import SourceClient

URL = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"


class Time:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def client(*steps: httpx.Response | Exception) -> tuple[SourceClient, Time, list[httpx.Request]]:
    remaining = list(steps)
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        step = remaining.pop(0) if len(remaining) > 1 else remaining[0]
        if isinstance(step, Exception):
            raise step
        return step

    time = Time()
    made = SourceClient(httpx.MockTransport(handle), clock=time.clock, sleep=time.sleep)
    return made, time, requests


OK = httpx.Response(200, json={"jobs": []})


async def test_an_answer_is_read_with_an_honest_name() -> None:
    source, time, requests = client(OK)

    assert await source.get_json(URL) == {"jobs": []}
    assert requests[0].headers["user-agent"] == source_http.USER_AGENT
    assert "@" not in source_http.USER_AGENT, "no personal address is sent"
    assert time.sleeps == []


async def test_one_request_a_second_for_each_address() -> None:
    source, time, _ = client(OK)

    await source.get_json(URL)
    await source.get_json(URL)
    await source.get_json("https://api.lever.co/v0/postings/acme?mode=json")

    # Only the second call to the same address waited.
    assert time.sleeps == [1.0]


async def test_a_short_wait_is_respected_and_the_call_succeeds() -> None:
    source, time, requests = client(httpx.Response(429, headers={"retry-after": "5"}), OK)

    await source.get_json(URL)

    assert 5.0 in time.sleeps
    assert len(requests) == 2


@pytest.mark.parametrize("header", ["600", "soon"])
async def test_a_long_wait_is_reported_instead(header: str) -> None:
    source, time, requests = client(httpx.Response(429, headers={"retry-after": header}))

    with pytest.raises(SourceRateLimited) as limited:
        await source.get_json(URL)

    assert limited.value.retry_after_seconds >= source_http.LONGEST_WAIT_SECONDS
    assert len(requests) == 1
    assert time.sleeps == []


@pytest.mark.parametrize(
    "problem",
    [httpx.Response(503), httpx.ConnectError("down"), httpx.ReadTimeout("slow")],
    ids=["server-error", "unreachable", "timeout"],
)
async def test_a_passing_problem_is_tried_again(problem: httpx.Response | Exception) -> None:
    source, _, requests = client(problem, problem, OK)

    await source.get_json(URL)

    assert len(requests) == 3


async def test_a_lasting_problem_gives_up_after_three_tries() -> None:
    source, time, requests = client(httpx.Response(500))

    with pytest.raises(SourceUnavailable):
        await source.get_json(URL)

    assert len(requests) == 3
    # Longer waits each time.
    assert [wait for wait in time.sleeps if wait in (1.0, 2.0)][:2] == [1.0, 2.0]


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (httpx.Response(404), BoardNotFound),
        (httpx.Response(200, content=b"<html>not json"), BadResponse),
        (httpx.Response(302, headers={"location": "https://elsewhere.example"}), BadResponse),
        (httpx.Response(401), BadResponse),
    ],
    ids=["wrong-board", "not-json", "redirect", "refused"],
)
async def test_a_wrong_answer_is_not_retried(answer: httpx.Response, error: type) -> None:
    source, _, requests = client(answer)

    with pytest.raises(error):
        await source.get_json(URL)

    assert len(requests) == 1


async def test_an_enormous_answer_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(source_http, "MAX_BYTES", 10)
    source, _, _ = client(OK)

    with pytest.raises(BadResponse, match="too large"):
        await source.get_json(URL)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/jobs",
        "https://example.com/jobs",
        "http://boards-api.greenhouse.io/v1/boards/acme/jobs",
        "https://boards-api.greenhouse.io.example.com/jobs",
    ],
)
async def test_only_the_job_sources_are_called(url: str) -> None:
    source, _, requests = client(OK)

    with pytest.raises(ValueError, match="not a job source"):
        await source.get_json(url)

    assert requests == []
