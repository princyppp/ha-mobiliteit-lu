"""Data update coordinator for Mobiliteit.lu."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    Departure,
    MobiliteitAuthError,
    MobiliteitClient,
    MobiliteitError,
)
from .const import (
    CONF_CATEGORIES,
    CONF_COUNT,
    CONF_DIRECTIONS,
    CONF_LINES,
    CONF_SCAN_INTERVAL,
    CONF_STOP_ID,
    DEFAULT_COUNT,
    DEFAULT_DURATION,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    FILTERED_MAX_JOURNEYS,
)

_LOGGER = logging.getLogger(__name__)


def filter_departures(
    departures: list[Departure],
    lines: list[str],
    directions: list[str],
    categories: list[str],
) -> list[Departure]:
    """Keep departures matching the selected lines/directions/categories.

    An empty selection means "no restriction".
    """
    return [
        dep
        for dep in departures
        if (not lines or dep.line in lines)
        and (not directions or (dep.direction in directions))
        and (not categories or dep.category in categories)
    ]


class MobiliteitCoordinator(DataUpdateCoordinator[list[Departure]]):
    """Fetch and filter the departures of one stop."""

    config_entry: ConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, client: MobiliteitClient
    ) -> None:
        interval = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=interval),
        )
        self._client = client

    async def _async_update_data(self) -> list[Departure]:
        opts = self.config_entry.options
        lines = list(opts.get(CONF_LINES, []))
        directions = list(opts.get(CONF_DIRECTIONS, []))
        categories = list(opts.get(CONF_CATEGORIES, []))
        count = int(opts.get(CONF_COUNT, DEFAULT_COUNT))

        has_filters = bool(lines or directions or categories)
        max_journeys = FILTERED_MAX_JOURNEYS if has_filters else count

        try:
            departures = await self._client.departures(
                self.config_entry.data[CONF_STOP_ID],
                duration=DEFAULT_DURATION,
                max_journeys=max_journeys,
            )
        except MobiliteitAuthError as err:
            raise ConfigEntryAuthFailed("Access key rejected") from err
        except MobiliteitError as err:
            raise UpdateFailed(str(err)) from err

        filtered = filter_departures(departures, lines, directions, categories)
        return filtered[:count]
