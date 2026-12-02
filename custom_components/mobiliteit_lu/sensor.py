"""Sensors for Mobiliteit.lu."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import MobiliteitConfigEntry
from .api import Departure
from .const import CONF_STOP_NAME, DOMAIN
from .coordinator import MobiliteitCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MobiliteitConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of one stop."""
    async_add_entities([NextDepartureSensor(entry.runtime_data, entry)])


class NextDepartureSensor(CoordinatorEntity[MobiliteitCoordinator], SensorEntity):
    """Time of the next departure; the full list is in the attributes."""

    _attr_has_entity_name = True
    _attr_translation_key = "next_departure"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:bus-clock"
    # The list changes every minute: keep it out of the recorder database.
    _unrecorded_attributes = frozenset({"departures"})

    def __init__(
        self, coordinator: MobiliteitCoordinator, entry: MobiliteitConfigEntry
    ) -> None:
        super().__init__(coordinator)
        self._stop_name = entry.data[CONF_STOP_NAME]
        self._attr_unique_id = f"{entry.entry_id}_next_departure"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Mobiliteit.lu",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def _next(self) -> Departure | None:
        """First departure that is not cancelled."""
        return next((d for d in self.coordinator.data or [] if not d.cancelled), None)

    @property
    def native_value(self) -> datetime | None:
        nxt = self._next
        return nxt.effective if nxt else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        nxt = self._next
        return {
            "stop_name": self._stop_name,
            "next_line": nxt.line if nxt else None,
            "next_direction": nxt.direction if nxt else None,
            "next_delay_minutes": nxt.delay_minutes if nxt else None,
            "next_platform": nxt.platform if nxt else None,
            "departures": [d.as_dict() for d in self.coordinator.data or []],
        }
