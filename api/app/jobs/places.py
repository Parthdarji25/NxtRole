"""Where a job is, and whether it is one NxtRole shows: India, or remote work open to
India (D-006, E-15)."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.preferences.values import CITY_NAMES
from app.sources.base import Workplace

MORE_CITIES = (
    "Agra",
    "Amritsar",
    "Bhopal",
    "Bhubaneswar",
    "Chandigarh",
    "Coimbatore",
    "Dehradun",
    "Faridabad",
    "Gandhinagar",
    "Ghaziabad",
    "Greater Noida",
    "Guwahati",
    "Hubli",
    "Indore",
    "Jaipur",
    "Jamshedpur",
    "Jodhpur",
    "Kanpur",
    "Kozhikode",
    "Lucknow",
    "Ludhiana",
    "Madurai",
    "Mohali",
    "Nagpur",
    "Nashik",
    "Panchkula",
    "Patna",
    "Raipur",
    "Rajkot",
    "Ranchi",
    "Surat",
    "Thane",
    "Tiruchirappalli",
    "Udaipur",
    "Varanasi",
    "Vijayawada",
    "Visakhapatnam",
)
OTHER_NAMES = {
    "mangalore": "Mangaluru",
    "mangaluru": "Mangaluru",
    "trichy": "Tiruchirappalli",
    "vizag": "Visakhapatnam",
}
# Every spelling of a city -> the one name that is stored.
CITIES = (
    {key: name for key, name in CITY_NAMES.items() if not name.startswith("Remote")}
    | {name.casefold(): name for name in MORE_CITIES}
    | OTHER_NAMES
)
# Parts of India that are not one city.
REGIONS = (
    "andhra pradesh",
    "arunachal pradesh",
    "assam",
    "bihar",
    "chhattisgarh",
    "goa",
    "gujarat",
    "haryana",
    "himachal pradesh",
    "jharkhand",
    "karnataka",
    "kerala",
    "madhya pradesh",
    "maharashtra",
    "manipur",
    "meghalaya",
    "mizoram",
    "nagaland",
    "odisha",
    "punjab",
    "rajasthan",
    "sikkim",
    "tamil nadu",
    "telangana",
    "tripura",
    "uttar pradesh",
    "uttarakhand",
    "west bengal",
    "delhi ncr",
    "ncr",
)


def _any_of(names: Sequence[str]) -> re.Pattern[str]:
    # Longest first, so "navi mumbai" is found before "mumbai".
    ordered = sorted(names, key=len, reverse=True)
    return re.compile(rf"\b(?:{'|'.join(re.escape(name) for name in ordered)})\b")


CITY = _any_of(list(CITIES))
REGION = _any_of(REGIONS)
INDIA = re.compile(r"\b(?:india|bharat)\b")
REMOTE = re.compile(r"\bremote\b|\bwork[ -]from[ -]home\b|\bwfh\b|\bdistributed\b")
HYBRID = re.compile(r"\bhybrid\b")
ONSITE = re.compile(r"\bon[ -]?site\b|\bin[ -]office\b")
WORLD = re.compile(r"\b(?:global|globally|worldwide|anywhere|apac|asia|international)\b")
# A location that says only this means work from anywhere.
EVERYWHERE = re.compile(r"(?:global|worldwide|anywhere)(?: in the world)?")
# Words that say nothing about which country.
FILLER = re.compile(
    r"\b(?:remote|work|from|home|wfh|distributed|fully|first|friendly|hybrid|onsite|on|"
    r"site|in|office|or|and|based|location|flexible)\b"
)
INDIA_CODES = ("in", "ind", "india")


@dataclass(frozen=True)
class Place:
    city: str | None
    # "IN", or empty for remote work whose country is open or not stated.
    country: str | None
    remote_type: str


def _remote_type(text: str, workplace: Workplace | None) -> str:
    if workplace:
        return workplace
    if HYBRID.search(text):
        return "hybrid"
    if REMOTE.search(text):
        return "remote"
    return "onsite" if ONSITE.search(text) else "unknown"


def place_of(
    locations: Sequence[str],
    workplace: Workplace | None = None,
    country: str | None = None,
) -> Place | None:
    """None for a job outside what NxtRole shows."""
    texts = [" ".join(text.casefold().split()) for text in locations]
    all_text = " ; ".join(texts)
    remote_type = _remote_type(all_text, workplace)
    in_india = (country or "").strip().casefold() in INDIA_CODES

    city = next((CITIES[found.group(0)] for text in texts if (found := CITY.search(text))), None)
    if city or in_india or INDIA.search(all_text) or REGION.search(all_text):
        return Place(city, "IN", remote_type)

    if remote_type == "unknown" and any(EVERYWHERE.fullmatch(text) for text in texts):
        return Place(None, None, "remote")
    if remote_type != "remote":
        return None
    if WORLD.search(all_text):
        return Place(None, None, "remote")
    if country:
        # Remote, but within another country.
        return None
    # Plain "Remote", with nothing that names somewhere else.
    named_elsewhere = any(re.sub(r"[^a-z]+", "", FILLER.sub(" ", text)) for text in texts)
    return None if named_elsewhere else Place(None, None, "remote")
