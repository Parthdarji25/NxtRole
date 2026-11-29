"""Removes anything personal from what leaves NxtRole for error reports (SECURITY.md)."""

import re
from typing import Any

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w.])(?:\+\d{1,3}[\s-]?)?(?:\d[\s-]?){9,11}\d(?![\w.])")
SECRET = re.compile(
    r"\b(?:Bearer\s+[\w.~+/-]+=*|nxr_live_[\w-]+|gsk_[A-Za-z0-9]+|sk-[\w-]{10,}|"
    r"eyJ[\w-]+\.[\w-]+\.[\w-]+)"
)
# A database or Redis address carries a password.
ADDRESS = re.compile(r"\b(?:postgresql(?:\+\w+)?|rediss?)://[^\s'\"]+")
LONGEST = 300


def text(value: str) -> str:
    for pattern, label in (
        (ADDRESS, "[address]"),
        (SECRET, "[secret]"),
        (EMAIL, "[email]"),
        (PHONE, "[phone]"),
    ):
        value = pattern.sub(label, value)
    return value[:LONGEST]


def event(report: dict[str, Any], _hint: Any = None) -> dict[str, Any]:
    """Keeps where and what kind of error, never what a person sent or typed."""
    for name in ("user", "extra", "breadcrumbs", "server_name", "modules", "contexts"):
        report.pop(name, None)
    request = report.pop("request", None)
    if isinstance(request, dict):
        address = str(request.get("url", "")).split("?")[0]
        report["request"] = {"method": request.get("method"), "url": text(address)}
    if "message" in report:
        report["message"] = text(str(report["message"]))
    entry = report.get("logentry")
    if isinstance(entry, dict):
        report["logentry"] = {"message": text(str(entry.get("message", "")))}
    values = report.get("exception", {}).get("values", [])
    for exception in values:
        if "value" in exception:
            exception["value"] = text(str(exception["value"]))
        for frame in exception.get("stacktrace", {}).get("frames", []):
            frame.pop("vars", None)
    return report
