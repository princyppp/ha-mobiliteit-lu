"""Client for the mobiliteit.lu (HAFAS REST) open data API."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import logging
from typing import Any
import unicodedata
from zoneinfo import ZoneInfo

import aiohttp

from .const import (
    ALL_STOPS_LAT,
    ALL_STOPS_LON,
    ALL_STOPS_MAX,
    ALL_STOPS_RADIUS_M,
    ALL_STOPS_TIMEOUT,
    API_BASE_URL,
    STOP_TYPE,
)

_LOGGER = logging.getLogger(__name__)

LUX_TZ = ZoneInfo("Europe/Luxembourg")
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=20)
SUPPORTED_LANGUAGES = ("de", "fr", "en")
NO_RESULT_CODES = {"SVC_NO_RESULT"}


class MobiliteitError(Exception):
    """Base error."""


class MobiliteitAuthError(MobiliteitError):
    """The access key is missing, invalid or not authorised."""


class MobiliteitConnectionError(MobiliteitError):
    """The API cannot be reached."""


class MobiliteitApiError(MobiliteitError):
    """The API answered with an error."""


def api_language(ha_language: str) -> str:
    """Map a Home Assistant language to a language supported by the API."""
    code = ha_language.split("-")[0].lower()
    return code if code in SUPPORTED_LANGUAGES else "en"


def _parse_dt(date: str | None, time: str | None) -> datetime | None:
    """Combine API date + time (local Luxembourg time) into an aware datetime."""
    if not date or not time:
        return None
    try:
        return datetime.fromisoformat(f"{date}T{time}").replace(tzinfo=LUX_TZ)
    except ValueError:
        return None


@dataclass(frozen=True)
class Stop:
    """A selectable stop (grouped by 'main mast' when available)."""

    stop_id: str
    name: str
    categories: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        """Human readable label for dropdowns."""
        if not self.categories:
            return self.name
        shown = ", ".join(self.categories[:4])
        if len(self.categories) > 4:
            shown += ", …"
        return f"{self.name} ({shown})"


def group_stops(raw_stops: list[dict[str, Any]]) -> list[Stop]:
    """Group platform-level StopLocations by their main mast, keeping order."""
    grouped: dict[str, dict[str, Any]] = {}
    for raw in raw_stops:
        stop_id = raw.get("mainMastExtId") or raw.get("extId")
        if not stop_id:
            continue
        name = (raw.get("mainMast") or {}).get("name") or raw.get("name") or stop_id
        entry = grouped.setdefault(stop_id, {"name": name, "cats": []})
        for product in raw.get("productAtStop", []):
            cat = product.get("catOut")
            if cat and cat not in entry["cats"]:
                entry["cats"].append(cat)
    return [
        Stop(stop_id=sid, name=val["name"], categories=tuple(val["cats"]))
        for sid, val in grouped.items()
    ]


def _normalise(text: str) -> str:
    """Lower-case and strip accents so that 'Pétange' matches 'petange'."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def filter_stops(stops: list[Stop], query: str, limit: int = 40) -> list[Stop]:
    """Keep the stops whose name contains every word of the query."""
    words = _normalise(query).replace(",", " ").split()
    if not words:
        return []
    matches = [s for s in stops if all(w in _normalise(s.name) for w in words)]
    matches.sort(key=lambda s: _normalise(s.name))
    return matches[:limit]


@dataclass
class Departure:
    """One departure, normalised from the API."""

    line: str
    category: str
    direction: str | None
    planned: datetime
    expected: datetime | None
    platform: str | None
    cancelled: bool = False
    partially_cancelled: bool = False
    redirected: bool = False
    notes: list[str] = field(default_factory=list)

    @classmethod
    def from_api(cls, raw: dict[str, Any]) -> Departure | None:
        """Build a Departure from an API item, or None if unusable."""
        planned = _parse_dt(raw.get("date"), raw.get("time"))
        if planned is None:
            return None
        expected = _parse_dt(raw.get("rtDate") or raw.get("date"), raw.get("rtTime"))
        product = raw.get("ProductAtStop") or {}
        platform = (
            raw.get("rtTrack")
            or raw.get("track")
            or (raw.get("rtPlatform") or raw.get("platform") or {}).get("text")
        )
        notes = [
            note.get("txtN") or note.get("value")
            for note in (raw.get("Notes") or {}).get("Note", [])
            if note.get("type") == "R" and (note.get("txtN") or note.get("value"))
        ]
        return cls(
            line=str(
                product.get("line")
                or product.get("displayNumber")
                or product.get("name")
                or raw.get("name")
                or "?"
            ),
            category=str(product.get("catOut") or product.get("catOutL") or ""),
            direction=raw.get("direction"),
            planned=planned,
            expected=expected,
            platform=str(platform) if platform else None,
            cancelled=bool(raw.get("cancelled")),
            partially_cancelled=bool(raw.get("partCancelled")),
            redirected=bool(raw.get("redirected")),
            notes=notes,
        )

    @property
    def effective(self) -> datetime:
        """Real-time departure if known, otherwise the planned one."""
        return self.expected or self.planned

    @property
    def delay_minutes(self) -> int | None:
        """Delay in minutes (None when no real-time data)."""
        if self.expected is None:
            return None
        return round((self.expected - self.planned).total_seconds() / 60)

    def as_dict(self) -> dict[str, Any]:
        """Serialisable form used in sensor attributes."""
        return {
            "line": self.line,
            "category": self.category,
            "direction": self.direction,
            "planned": self.planned.isoformat(),
            "expected": self.expected.isoformat() if self.expected else None,
            "departure_time": self.effective.isoformat(),
            "delay_minutes": self.delay_minutes,
            "realtime": self.expected is not None,
            "platform": self.platform,
            "cancelled": self.cancelled,
            "partially_cancelled": self.partially_cancelled,
            "redirected": self.redirected,
            "notes": self.notes,
        }


class MobiliteitClient:
    """Thin async client around the REST API."""

    def __init__(
        self, session: aiohttp.ClientSession, api_key: str, language: str = "en"
    ) -> None:
        self._session = session
        self._api_key = api_key
        self._language = language

    async def _get(
        self,
        endpoint: str,
        params: dict[str, Any],
        timeout: aiohttp.ClientTimeout = REQUEST_TIMEOUT,
    ) -> dict[str, Any]:
        query = {
            "accessId": self._api_key,
            "format": "json",
            "lang": self._language,
            **params,
        }
        # Never log the URL or the exception text: they contain the access key.
        try:
            async with self._session.get(
                f"{API_BASE_URL}/{endpoint}", params=query, timeout=timeout
            ) as resp:
                if resp.status in (401, 403):
                    _LOGGER.warning("%s: HTTP %s (access key rejected)", endpoint, resp.status)
                    raise MobiliteitAuthError("Access key rejected")
                if resp.status >= 400:
                    _LOGGER.warning("%s: HTTP %s", endpoint, resp.status)
                    raise MobiliteitApiError(f"HTTP error {resp.status}")
                data = await resp.json(content_type=None)
        except MobiliteitError:
            raise
        except (aiohttp.ClientError, TimeoutError):
            raise MobiliteitConnectionError("Unable to reach the API") from None
        except ValueError:
            _LOGGER.warning("%s: the answer is not valid JSON", endpoint)
            raise MobiliteitApiError("Invalid JSON received") from None

        if not isinstance(data, dict):
            return {}
        if code := data.get("errorCode"):
            # Safe to log: the API error never contains the access key.
            _LOGGER.warning(
                "%s: API error %s - %s", endpoint, code, data.get("errorText", "")
            )
            if code in NO_RESULT_CODES:
                return {}
            if "AUTH" in str(code).upper():
                raise MobiliteitAuthError(str(data.get("errorText", code)))
            raise MobiliteitApiError(f"{code}: {data.get('errorText', '')}")
        return data

    @staticmethod
    def _stop_locations(data: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            item["StopLocation"]
            for item in data.get("stopLocationOrCoordLocation", [])
            if "StopLocation" in item
        ]

    async def nearby_stops(
        self, lat: float, lon: float, radius: int = 1500, max_results: int = 60
    ) -> list[Stop]:
        """Find stops around a coordinate (location.nearbystops)."""
        data = await self._get(
            "location.nearbystops",
            {
                "originCoordLat": lat,
                "originCoordLong": lon,
                "r": radius,
                "maxNo": max_results,
                "type": STOP_TYPE,
            },
        )
        return group_stops(self._stop_locations(data))

    async def all_stops(self) -> list[Stop]:
        """Download every stop of the country (one big call, about 12 MB)."""
        data = await self._get(
            "location.nearbystops",
            {
                "originCoordLat": ALL_STOPS_LAT,
                "originCoordLong": ALL_STOPS_LON,
                "r": ALL_STOPS_RADIUS_M,
                "maxNo": ALL_STOPS_MAX,
                "type": STOP_TYPE,
            },
            timeout=aiohttp.ClientTimeout(total=ALL_STOPS_TIMEOUT),
        )
        return group_stops(self._stop_locations(data))

    async def departures(
        self, stop_id: str, duration: int = 240, max_journeys: int = -1
    ) -> list[Departure]:
        """Get the departure board of a stop."""
        data = await self._get(
            "departureBoard",
            {"id": stop_id, "duration": duration, "maxJourneys": max_journeys},
        )
        parsed = (Departure.from_api(raw) for raw in data.get("Departure", []))
        return sorted((d for d in parsed if d is not None), key=lambda d: d.effective)
