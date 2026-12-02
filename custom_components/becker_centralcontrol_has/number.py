"""Travel-time configuration entities for Becker covers."""

from __future__ import annotations

import logging

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .central_control import CentralControl
from .const import (
    CONF_TRAVEL_TIMES,
    COVER_MAPPING,
    DOMAIN,
    MANUFACTURER,
)

_LOGGER = logging.getLogger(__name__)

_TRAVEL_TIME_DIRECTIONS = ("up", "down")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create travel-time controls for covers without position feedback."""
    central_control: CentralControl = entry.runtime_data
    try:
        response = await central_control.get_item_list(item_type="group")
    except TimeoutError:
        _LOGGER.error("Failed to get covers for travel-time configuration")
        return

    entities = [
        BeckerCoverTravelTimeNumber(entry, item, direction)
        for item in response.get("result", {}).get("item_list", [])
        if item.get("device_type") in COVER_MAPPING
        and item.get("feedback") is not True
        for direction in _TRAVEL_TIME_DIRECTIONS
    ]
    async_add_entities(entities)


class BeckerCoverTravelTimeNumber(NumberEntity):
    """Configure one direction's travel time for a cover."""

    _attr_device_class = NumberDeviceClass.DURATION
    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = True
    _attr_mode = NumberMode.BOX
    _attr_native_max_value = 36000
    _attr_native_min_value = 0
    _attr_native_step = 0.1
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_suggested_display_precision = 1

    def __init__(
        self, entry: ConfigEntry, item: dict, direction: str
    ) -> None:
        """Initialize the travel-time control."""
        self._entry = entry
        self._cover_id = str(item.get("id"))
        self._direction = direction
        self._item = item
        self._attr_unique_id = f"{self._cover_id}_travel_time_{direction}"
        self._attr_translation_key = f"travel_time_{direction}"

    @property
    def device_info(self) -> DeviceInfo:
        """Attach this control to the corresponding cover device."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._cover_id)},
            manufacturer=MANUFACTURER,
            name=self._item.get("name", "Unknown"),
        )

    @property
    def native_value(self) -> float:
        """Return the configured travel time, or zero when disabled."""
        travel_times = self._entry.options.get(CONF_TRAVEL_TIMES, {})
        return float(
            travel_times.get(self._cover_id, {}).get(self._direction, 0) or 0
        )

    async def async_set_native_value(self, value: float) -> None:
        """Save the time and reload the cover to apply it."""
        value = float(value)
        if value == self.native_value:
            return

        travel_times = {
            cover_id: dict(times)
            for cover_id, times in self._entry.options.get(
                CONF_TRAVEL_TIMES, {}
            ).items()
        }
        cover_times = travel_times.get(self._cover_id, {})
        if value == 0:
            cover_times.pop(self._direction, None)
        else:
            cover_times[self._direction] = value

        if cover_times:
            travel_times[self._cover_id] = cover_times
        else:
            travel_times.pop(self._cover_id, None)

        options = dict(self._entry.options)
        options[CONF_TRAVEL_TIMES] = travel_times
        self.hass.config_entries.async_update_entry(self._entry, options=options)
        await self.hass.config_entries.async_reload(self._entry.entry_id)
