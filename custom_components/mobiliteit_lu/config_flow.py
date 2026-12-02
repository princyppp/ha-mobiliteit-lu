"""Config flow for Mobiliteit.lu."""

from __future__ import annotations

import re
import time
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_API_KEY, CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    Departure,
    MobiliteitApiError,
    MobiliteitAuthError,
    MobiliteitClient,
    MobiliteitConnectionError,
    MobiliteitError,
    Stop,
    api_language,
    filter_stops,
)
from .const import (
    CONF_CATEGORIES,
    CONF_COUNT,
    CONF_DIRECTIONS,
    CONF_LINES,
    CONF_QUERY,
    CONF_SCAN_INTERVAL,
    CONF_STOP_ID,
    CONF_STOP_NAME,
    DEFAULT_COUNT,
    DEFAULT_DURATION,
    DEFAULT_SCAN_INTERVAL,
    DISCOVERY_MAX_JOURNEYS,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MAX_STOP_RESULTS,
    MIN_SCAN_INTERVAL,
    NEARBY_RADIUS_M,
    STOPS_CACHE_TTL,
)


def _natural_key(value: str) -> list[Any]:
    """Sort '2', '10', 'T1' in a human order."""
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", value)]


def _choices(found: set[str], selected: list[str]) -> list[str]:
    """Options = what the API currently returns + what is already selected."""
    return sorted(found | set(selected), key=_natural_key)


def build_filter_schema(
    board: list[Departure],
    defaults: dict[str, Any],
    stop_name: str | None = None,
) -> vol.Schema:
    """Schema shared by the initial setup and the options flow.

    Optional multi-selects use `suggested_value` (not `default`) so that the
    user can really empty them.
    """
    fields: dict[Any, Any] = {}

    if stop_name is not None:
        fields[vol.Optional(CONF_NAME, description={"suggested_value": stop_name})] = (
            TextSelector()
        )

    def multi(key: str, found: set[str]) -> None:
        selected = list(defaults.get(key, []))
        options = _choices(found, selected)
        if not options:
            return
        fields[vol.Optional(key, description={"suggested_value": selected})] = (
            SelectSelector(
                SelectSelectorConfig(
                    options=options, multiple=True, mode=SelectSelectorMode.DROPDOWN
                )
            )
        )

    multi(CONF_CATEGORIES, {d.category for d in board if d.category})
    multi(CONF_LINES, {d.line for d in board})
    multi(CONF_DIRECTIONS, {d.direction for d in board if d.direction})

    fields[vol.Required(CONF_COUNT, default=defaults.get(CONF_COUNT, DEFAULT_COUNT))] = (
        NumberSelector(
            NumberSelectorConfig(min=1, max=15, step=1, mode=NumberSelectorMode.BOX)
        )
    )
    fields[
        vol.Required(
            CONF_SCAN_INTERVAL,
            default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )
    ] = NumberSelector(
        NumberSelectorConfig(
            min=MIN_SCAN_INTERVAL,
            max=MAX_SCAN_INTERVAL,
            step=10,
            mode=NumberSelectorMode.BOX,
            unit_of_measurement="s",
        )
    )
    return vol.Schema(fields)


def clean_options(user_input: dict[str, Any]) -> dict[str, Any]:
    """Extract the options from a submitted form."""
    return {
        CONF_CATEGORIES: list(user_input.get(CONF_CATEGORIES, [])),
        CONF_LINES: list(user_input.get(CONF_LINES, [])),
        CONF_DIRECTIONS: list(user_input.get(CONF_DIRECTIONS, [])),
        CONF_COUNT: int(user_input[CONF_COUNT]),
        CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
    }


class MobiliteitConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a stop: key + search -> choose stop -> filters."""

    VERSION = 1

    def __init__(self) -> None:
        self._api_key: str = ""
        self._stops: dict[str, Stop] = {}
        self._stop: Stop | None = None
        self._board: list[Departure] = []

    def _client(self, api_key: str) -> MobiliteitClient:
        return MobiliteitClient(
            async_get_clientsession(self.hass),
            api_key,
            api_language(self.hass.config.language),
        )

    async def _all_stops(self, client: MobiliteitClient) -> list[Stop]:
        """All stops of the country, cached for a day (the download is ~12 MB)."""
        cache = self.hass.data.setdefault(DOMAIN, {})
        cached = cache.get("stops")
        if cached and time.monotonic() - cached[0] < STOPS_CACHE_TTL:
            return cached[1]
        stops = await client.all_stops()
        cache["stops"] = (time.monotonic(), stops)
        return stops

    # --- Step 1: access key + search -------------------------------------
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            self._api_key = user_input[CONF_API_KEY].strip()
            query = (user_input.get(CONF_QUERY) or "").strip()
            client = self._client(self._api_key)
            try:
                if query:
                    stops = filter_stops(
                        await self._all_stops(client), query, MAX_STOP_RESULTS
                    )
                else:
                    stops = await client.nearby_stops(
                        self.hass.config.latitude,
                        self.hass.config.longitude,
                        NEARBY_RADIUS_M,
                    )
            except MobiliteitAuthError:
                errors["base"] = "invalid_auth"
            except MobiliteitConnectionError:
                errors["base"] = "cannot_connect"
            except MobiliteitApiError:
                errors["base"] = "unknown"
            else:
                if not stops:
                    errors["base"] = "no_stops"
                else:
                    self._stops = {s.stop_id: s for s in stops[:MAX_STOP_RESULTS]}
                    return await self.async_step_stop()

        # Re-use the key already stored by another stop, if any.
        existing = next(iter(self._async_current_entries()), None)
        suggested = user_input or (
            {CONF_API_KEY: existing.data[CONF_API_KEY]} if existing else {}
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Optional(CONF_QUERY): TextSelector(),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )

    # --- Step 2: choose the stop -----------------------------------------
    async def async_step_stop(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            self._stop = self._stops[user_input[CONF_STOP_ID]]
            try:
                self._board = await self._client(self._api_key).departures(
                    self._stop.stop_id,
                    duration=DEFAULT_DURATION,
                    max_journeys=DISCOVERY_MAX_JOURNEYS,
                )
            except MobiliteitAuthError:
                errors["base"] = "invalid_auth"
            except MobiliteitConnectionError:
                errors["base"] = "cannot_connect"
            except MobiliteitError:
                errors["base"] = "unknown"
            else:
                return await self.async_step_filters()

        options = [
            SelectOptionDict(value=s.stop_id, label=s.label)
            for s in self._stops.values()
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_STOP_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=options, mode=SelectSelectorMode.DROPDOWN
                    )
                )
            }
        )
        return self.async_show_form(step_id="stop", data_schema=schema, errors=errors)

    # --- Step 3: filters, count, refresh interval ------------------------
    async def async_step_filters(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._stop is not None

        if user_input is not None:
            title = (user_input.get(CONF_NAME) or "").strip() or self._stop.name
            return self.async_create_entry(
                title=title,
                data={
                    CONF_API_KEY: self._api_key,
                    CONF_STOP_ID: self._stop.stop_id,
                    CONF_STOP_NAME: self._stop.name,
                },
                options=clean_options(user_input),
            )

        return self.async_show_form(
            step_id="filters",
            data_schema=build_filter_schema(
                self._board, {}, stop_name=self._stop.name
            ),
        )

    # --- Re-authentication (invalid / replaced access key) ---------------
    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()

        if user_input is not None:
            key = user_input[CONF_API_KEY].strip()
            try:
                await self._client(key).departures(
                    entry.data[CONF_STOP_ID], duration=10, max_journeys=1
                )
            except MobiliteitAuthError:
                errors["base"] = "invalid_auth"
            except MobiliteitConnectionError:
                errors["base"] = "cannot_connect"
            except MobiliteitError:
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_API_KEY: key}
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                )
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=schema, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> MobiliteitOptionsFlow:
        return MobiliteitOptionsFlow()


class MobiliteitOptionsFlow(OptionsFlow):
    """Edit lines, directions, count and refresh interval of an existing stop."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self.config_entry

        if user_input is not None:
            return self.async_create_entry(data=clean_options(user_input))

        client = MobiliteitClient(
            async_get_clientsession(self.hass),
            entry.data[CONF_API_KEY],
            api_language(self.hass.config.language),
        )
        try:
            board = await client.departures(
                entry.data[CONF_STOP_ID],
                duration=DEFAULT_DURATION,
                max_journeys=DISCOVERY_MAX_JOURNEYS,
            )
        except MobiliteitError:
            board = []  # form still works, with the current selection only

        return self.async_show_form(
            step_id="init",
            data_schema=build_filter_schema(board, dict(entry.options)),
        )
