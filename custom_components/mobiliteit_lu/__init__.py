"""The Mobiliteit.lu integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import MobiliteitClient, api_language
from .coordinator import MobiliteitCoordinator

PLATFORMS = [Platform.SENSOR]

type MobiliteitConfigEntry = ConfigEntry[MobiliteitCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: MobiliteitConfigEntry) -> bool:
    """Set up one stop from a config entry."""
    client = MobiliteitClient(
        async_get_clientsession(hass),
        entry.data[CONF_API_KEY],
        api_language(hass.config.language),
    )
    coordinator = MobiliteitCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_on_update))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MobiliteitConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload_on_update(
    hass: HomeAssistant, entry: MobiliteitConfigEntry
) -> None:
    """Reload when options change."""
    await hass.config_entries.async_reload(entry.entry_id)
