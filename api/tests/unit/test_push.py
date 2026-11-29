"""Web push: keys, allowed addresses, failures and quiet hours (FR-088 to FR-095)."""

import json
from datetime import datetime
from typing import Any

import pytest
from py_vapid import Vapid01
from pywebpush import WebPushException

from app.core.time import IST
from app.notify import push
from app.notify.push import Device, Gone, Message, NotSent, WebPusher, allowed_endpoint, new_keys
from app.notify.settings import AlertValues, is_quiet
from tests.conftest import make_settings

DEVICE = Device("https://updates.push.services.mozilla.com/wpush/v2/x", "p", "a")
MESSAGE = Message("New match 88: Developer", "Test company. High trust.", "/today/fresh")


def test_new_keys_work_with_the_push_library() -> None:
    public, private = new_keys()

    loaded = Vapid01.from_string(private)

    assert len(private) == 43 and len(public) == 87 and public.startswith("B")
    assert loaded.sign({"sub": "mailto:test@example.com", "aud": "https://fcm.googleapis.com"})


@pytest.mark.parametrize(
    "url",
    [
        "https://fcm.googleapis.com/fcm/send/x",
        "https://web.push.apple.com/x",
        "https://wns2-par02p.notify.windows.com/w/?token=x",
        DEVICE.endpoint,
    ],
)
def test_browser_push_services_are_allowed(url: str) -> None:
    assert allowed_endpoint(url)


@pytest.mark.parametrize(
    "url",
    ["", "ftp://fcm.googleapis.com/x", "https://[::1]/x", "https://notify.windows.com.x.io/a",
     "https://fcm.googleapis.com/" + "x" * 1_000, "https://fcm.googleapis.com:99999/x"],
)  # fmt: skip
def test_other_addresses_are_refused(url: str) -> None:
    assert not allowed_endpoint(url)


class Answer:
    def __init__(self, status: int) -> None:
        self.status_code = status
        self.text = "secret address"
        self.reason = "x"


@pytest.mark.parametrize(
    ("status", "raised"), [(404, Gone), (410, Gone), (429, NotSent), (500, NotSent)]
)
async def test_push_failures_are_told_apart(
    monkeypatch: pytest.MonkeyPatch, status: int, raised: type[Exception]
) -> None:
    def fail(*args: Any, **kwargs: Any) -> None:
        raise WebPushException("failed", response=Answer(status))

    monkeypatch.setattr(push, "webpush", fail)

    with pytest.raises(raised):
        await WebPusher("key", "mailto:x@example.com").send(DEVICE, MESSAGE)


async def test_a_message_carries_only_its_words_and_page(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def send(subscription: Any, **kwargs: Any) -> None:
        seen.update(kwargs, subscription=subscription)

    monkeypatch.setattr(push, "webpush", send)

    await WebPusher("key", "mailto:x@example.com").send(DEVICE, MESSAGE)

    assert json.loads(seen["data"]) == {
        "title": MESSAGE.title,
        "body": MESSAGE.body,
        "url": "/today/fresh",
    }
    assert seen["subscription"]["endpoint"] == DEVICE.endpoint
    assert seen["timeout"] == push.TIMEOUT_SECONDS


async def test_a_network_problem_is_tried_later(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> None:
        raise ConnectionError

    monkeypatch.setattr(push, "webpush", fail)

    with pytest.raises(NotSent):
        await WebPusher("key", "mailto:x@example.com").send(DEVICE, MESSAGE)


async def test_an_address_that_is_not_a_push_service_is_never_called(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(push, "webpush", lambda *a, **k: pytest.fail("called"))

    with pytest.raises(Gone):
        await WebPusher("key", "x").send(Device("https://example.com/x", "p", "a"), MESSAGE)


def test_alerts_are_off_without_keys() -> None:
    settings = make_settings("postgresql+psycopg://x", "redis://x")

    assert push.pusher_for(settings) is None


@pytest.mark.parametrize(
    ("start", "end", "at", "quiet"),
    [
        ("22:00", "07:00", "21:59", False),
        ("22:00", "07:00", "22:00", True),
        ("22:00", "07:00", "03:00", True),
        ("22:00", "07:00", "07:00", False),
        ("13:00", "14:00", "13:30", True),
        ("13:00", "14:00", "14:00", False),
        ("08:00", "08:00", "08:00", False),
    ],
)
def test_quiet_hours_may_pass_midnight(start: str, end: str, at: str, quiet: bool) -> None:
    hour, minute = map(int, at.split(":"))
    values = AlertValues(quiet_start=start, quiet_end=end)

    assert is_quiet(values, datetime(2026, 11, 30, hour, minute, tzinfo=IST)) is quiet


def test_quiet_hours_can_be_switched_off() -> None:
    night = datetime(2026, 11, 30, 23, 0, tzinfo=IST)

    assert is_quiet(AlertValues(quiet=False), night) is False
