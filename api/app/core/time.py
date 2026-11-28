"""Times are stored in UTC; days are counted in India time (FR-219)."""

from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
