"""Representation of a Cover in the CentralControl."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
import logging
from typing import Any

from homeassistant.components.cover import (
    ATTR_CURRENT_POSITION,
    ATTR_POSITION,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.restore_state import RestoreEntity

from .central_control import CentralControl
from .const import (
    BECKER_COVER_REVERSE_TYPES,
    CONF_TRAVEL_TIMES,
    COVER_MAPPING,
    DOMAIN,
    MANUFACTURER,
)
from .travelcalculator import TravelCalculator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Glue cover items to HASS entities."""

    central_control: CentralControl = entry.runtime_data
    try:
        item_list = await central_control.get_item_list(item_type="group")
        cover_list = []

        for item in item_list.get("result", {}).get("item_list", []):
            device_class = COVER_MAPPING.get(item.get("device_type"), None)
            if device_class is not None:
                cover_list.append(
                    BeckerCover(
                        central_control=central_control,
                        item=item,
                        travel_times=entry.options.get(CONF_TRAVEL_TIMES, {}).get(
                            str(item.get("id")), {}
                        ),
                    )
                )

        async_add_entities(cover_list)
    except TimeoutError:
        _LOGGER.error("Failed to get item list")


class BeckerCover(CoverEntity, RestoreEntity):
    """Representation of a Becker cover."""

    def __init__(
        self,
        central_control: CentralControl,
        item: dict[str, Any],
        travel_times: dict[str, float] | None = None,
    ) -> None:
        """Initialize the cover."""
        self._central_control: CentralControl = central_control
        self._item = item
        travel_times = travel_times or {}
        self._travel_calculator: TravelCalculator | None = None
        self._cancel_travel_update: Callable[[], None] | None = None
        self._attr_current_cover_position: int | None = None
        travel_time_up = travel_times.get("up") or travel_times.get("down")
        travel_time_down = travel_times.get("down") or travel_times.get("up")
        if travel_time_up is not None and travel_time_down is not None:
            self._travel_calculator = TravelCalculator(
                travel_time_down=travel_time_down,
                travel_time_up=travel_time_up,
            )

        self._attr_name = f"{central_control.prefix}{item.get('name', 'Unknown')}"
        self._attr_unique_id = f"{central_control.prefix}_{item.get('id')}"

    @property
    def device_info(self) -> DeviceInfo:
        """Return the device information."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.unique_id)},
            manufacturer=MANUFACTURER,
            name=self.name,
        )

    @property
    def device_class(self) -> CoverDeviceClass | None:
        """Return the class of this device, from component DEVICE_CLASSES."""
        return COVER_MAPPING.get(self._item.get("device_type"))

    @property
    def is_opening(self) -> bool | None:
        """Return if the cover is opening or not."""
        if self._travel_calculator is not None:
            return self._travel_calculator.is_opening()
        return None

    @property
    def is_closing(self) -> bool | None:
        """Return if the cover is closing or not."""
        if self._travel_calculator is not None:
            return self._travel_calculator.is_closing()
        return None

    @property
    def is_closed(self) -> bool | None:
        """Return if the cover is closed."""
        if (self._item.get("backend") == "centronic" and self._travel_calculator is None):
            return None
        position = self._current_position()
        if position == 0:
            if self._central_control.invert_position:
                return False
            return True
        if position == 100:
            if self._central_control.invert_position:
                return True
            return False
        # Any position between the end stops means that the cover is open.
        return False

    @property
    def unique_id(self) -> str:
        """The items unique id."""
        return str(self._item.get("id"))

    @property
    def name(self) -> str:
        """The items name, "Unknown" if None."""
        return f"{self._item.get('name', 'Unknown')}"

    @property
    def should_poll(self) -> bool:
        """Return whether the cover provides position feedback."""
        return self._item.get("feedback", False) is True

    @property
    def supported_features(self) -> CoverEntityFeature:
        """Flag supported features."""
        _supported_features = (
            CoverEntityFeature.OPEN | CoverEntityFeature.STOP | CoverEntityFeature.CLOSE
        )
        if self._item.get("feedback") is True or self._travel_calculator is not None:
            _supported_features |= CoverEntityFeature.SET_POSITION

        return _supported_features

    @property
    def reversed(self) -> bool:
        """Whether the conver is reversed (only awning)."""

        # exlude awning from invert_position
        if (
            self._central_control.invert_position
            and self._item.get("device_type") not in BECKER_COVER_REVERSE_TYPES
        ):
            return True

        return self._item.get("device_type") in BECKER_COVER_REVERSE_TYPES

    async def async_close_cover(self, **kwargs: Any) -> None:
        """Close the cover."""
        direction = -1 if self.reversed else 1

        await self._central_control.group_send_command(
            group_id=int(self.unique_id),
            command="move",
            value=direction,
        )
        if self._travel_calculator is not None:
            self._travel_calculator.start_travel(
                0 if self._central_control.invert_position else 100,
                is_opening=False,
            )
            self._schedule_travel_update()
            self.async_write_ha_state()

    async def async_open_cover(self, **kwargs: Any) -> None:
        """Open the cover."""
        direction = 1 if self.reversed else -1

        await self._central_control.group_send_command(
            group_id=int(self.unique_id),
            command="move",
            value=direction,
        )
        if self._travel_calculator is not None:
            self._travel_calculator.start_travel(
                100 if not self._central_control.invert_position else 0,
                is_opening=True,
            )
            self._schedule_travel_update()
            self.async_write_ha_state()

    async def async_stop_cover(self, **kwargs: Any) -> None:
        """Stop the cover."""
        await self._central_control.group_send_command(
            group_id=int(self.unique_id),
            command="move",
            value=0,
        )
        if self._travel_calculator is not None:
            self._travel_calculator.stop()
            self._cancel_scheduled_travel_update()
            self.async_write_ha_state()

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        """Set the covers position."""

        target_position = int(kwargs[ATTR_POSITION])
        value = target_position
        if not self.reversed:
            value = 100 - value

        await self._central_control.group_send_command(
            group_id=int(self.unique_id),
            command="moveto",
            value=value,
        )
        if self._travel_calculator is not None:
            current_position = self._current_position()
            if current_position is not None:
                is_opening = (
                    target_position < current_position
                    if self._central_control.invert_position
                    else target_position > current_position
                )
            else:
                is_opening = (
                    target_position < 50
                    if self._central_control.invert_position
                    else target_position > 50
                )
            self._travel_calculator.start_travel(
                target_position, is_opening=is_opening
            )
            self._schedule_travel_update()
            self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        """Complete the initialization."""
        last_state = await self.async_get_last_state()
        if self._travel_calculator is not None and last_state is not None:
            position = last_state.attributes.get(ATTR_CURRENT_POSITION)
            if position is not None:
                self._travel_calculator.update_position(int(position))
        await self.async_update()

    async def async_update(self) -> None:
        """Update the position from feedback or travel-time estimation."""
        if self._item.get("feedback") is not True:
            if self._travel_calculator is not None:
                self._attr_current_cover_position = self._current_position()
                return

        state = await self._central_control.get_state(item_id=int(self.unique_id))
        if state is not None and state.get("value", None) is not None:
            if self.reversed:
                position = int(state.get("value", "0"))
            else:
                position = 100 - int(state.get("value", "0"))
            if self._travel_calculator is not None:
                self._travel_calculator.update_position(position)
            self._attr_current_cover_position = position

    async def async_will_remove_from_hass(self) -> None:
        """Cancel the position update timer when the entity is removed."""
        self._cancel_scheduled_travel_update()

    def _schedule_travel_update(self) -> None:
        """Refresh state once per second while a cover is moving."""
        if (
            self._travel_calculator is None
            or self._item.get("feedback") is True
            or not self._travel_calculator.is_traveling()
        ):
            return
        self._cancel_scheduled_travel_update()
        self._cancel_travel_update = async_call_later(
            self.hass, 1, self._async_update_travel_position
        )

    def _cancel_scheduled_travel_update(self) -> None:
        """Cancel a pending position update."""
        if self._cancel_travel_update is not None:
            self._cancel_travel_update()
            self._cancel_travel_update = None

    @callback
    def _async_update_travel_position(self, _now: datetime) -> None:
        """Write the current estimate and schedule the next update if moving."""
        self._cancel_travel_update = None
        self._attr_current_cover_position = self._current_position()
        self.async_write_ha_state()
        self._schedule_travel_update()

    def _current_position(self) -> int | None:
        """Return the current position from the calculator or device feedback."""
        if self._travel_calculator is not None:
            return self._travel_calculator.current_position()
        return self._attr_current_cover_position

    @property
    def current_cover_position(self) -> int | None:
        """Return the current cover position."""
        return self._current_position()
