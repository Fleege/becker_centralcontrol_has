"""Tests for CentralControl cover entities."""

from __future__ import annotations

from enum import IntFlag
from types import ModuleType, SimpleNamespace
import sys
from unittest.mock import AsyncMock


def _install_homeassistant_stubs() -> None:
    """Install minimal Home Assistant stubs needed to import the cover."""

    homeassistant = ModuleType("homeassistant")
    components = ModuleType("homeassistant.components")
    cover = ModuleType("homeassistant.components.cover")
    config_entries = ModuleType("homeassistant.config_entries")
    const = ModuleType("homeassistant.const")
    core = ModuleType("homeassistant.core")
    helpers = ModuleType("homeassistant.helpers")
    device_registry = ModuleType("homeassistant.helpers.device_registry")
    entity_platform = ModuleType("homeassistant.helpers.entity_platform")
    event = ModuleType("homeassistant.helpers.event")
    restore_state = ModuleType("homeassistant.helpers.restore_state")

    class CoverEntity:
        hass = object()

        def async_write_ha_state(self):
            pass

    class RestoreEntity:
        async def async_get_last_state(self):
            return None

    class CoverEntityFeature(IntFlag):
        OPEN = 1
        CLOSE = 2
        STOP = 4
        SET_POSITION = 8

    class CoverDeviceClass:
        AWNING = "awning"
        DOOR = "door"
        WINDOW = "window"
        SHUTTER = "shutter"
        BLIND = "blind"
        SHADE = "shade"

    class ConfigEntry:
        @classmethod
        def __class_getitem__(cls, item):
            return cls

    class DeviceInfo(dict):
        pass

    class Platform:
        CLIMATE = "climate"
        COVER = "cover"
        LIGHT = "light"
        NUMBER = "number"
        SCENE = "scene"
        SENSOR = "sensor"

    cover.ATTR_CURRENT_POSITION = "current_position"
    cover.ATTR_POSITION = "position"
    cover.CoverDeviceClass = CoverDeviceClass
    cover.CoverEntity = CoverEntity
    cover.CoverEntityFeature = CoverEntityFeature
    config_entries.ConfigEntry = ConfigEntry
    const.Platform = Platform
    core.HomeAssistant = object
    core.callback = lambda func: func
    device_registry.DeviceInfo = DeviceInfo
    entity_platform.AddEntitiesCallback = object
    event.async_call_later = lambda hass, delay, action: lambda: None
    restore_state.RestoreEntity = RestoreEntity

    sys.modules.update(
        {
            "homeassistant": homeassistant,
            "homeassistant.components": components,
            "homeassistant.components.cover": cover,
            "homeassistant.config_entries": config_entries,
            "homeassistant.const": const,
            "homeassistant.core": core,
            "homeassistant.helpers": helpers,
            "homeassistant.helpers.device_registry": device_registry,
            "homeassistant.helpers.entity_platform": entity_platform,
            "homeassistant.helpers.event": event,
            "homeassistant.helpers.restore_state": restore_state,
        }
    )


_install_homeassistant_stubs()

from homeassistant.components.cover import CoverEntityFeature  # noqa: E402

from custom_components.becker_centralcontrol_has.cover import BeckerCover  # noqa: E402


def _cover(*, invert_position: bool, position: int) -> BeckerCover:
    central_control = SimpleNamespace(prefix="", invert_position=invert_position)
    cover = BeckerCover(
        central_control=central_control,
        item={"id": 1, "name": "Test", "backend": "btr"},
    )
    cover._attr_current_cover_position = position
    return cover


def test_intermediate_position_is_open() -> None:
    """Treat a cover between its end stops as open."""

    for position in (1, 50, 99):
        assert _cover(invert_position=False, position=position).is_closed is False


def test_intermediate_position_is_open_when_inverted() -> None:
    """Treat an inverted cover between its end stops as open."""

    for position in (1, 50, 99):
        assert _cover(invert_position=True, position=position).is_closed is False


def test_end_stops_keep_existing_state_mapping() -> None:
    """Keep the existing end-stop mapping in both orientation modes."""

    assert _cover(invert_position=False, position=0).is_closed is True
    assert _cover(invert_position=False, position=100).is_closed is False
    assert _cover(invert_position=True, position=0).is_closed is False
    assert _cover(invert_position=True, position=100).is_closed is True


async def test_cover_without_feedback_or_travel_time_keeps_initial_state_lookup() -> None:
    """Keep the original initial state lookup when no travel time is configured."""
    central_control = SimpleNamespace(
        prefix="",
        invert_position=False,
        get_state=AsyncMock(return_value={"value": 20}),
    )
    cover = BeckerCover(
        central_control=central_control,
        item={"id": 4, "name": "Untracked", "backend": "btr"},
    )

    await cover.async_update()

    central_control.get_state.assert_awaited_once_with(item_id=4)
    assert cover.current_cover_position == 80


async def test_travel_time_enables_position_control_and_tracks_opening() -> None:
    """Track movement and send a position command when times are configured."""
    central_control = SimpleNamespace(
        prefix="",
        invert_position=False,
        group_send_command=AsyncMock(),
    )
    cover = BeckerCover(
        central_control=central_control,
        item={"id": 2, "name": "Timed", "backend": "btr"},
        travel_times={"up": 20},
    )
    cover._travel_calculator.update_position(0)

    await cover.async_set_cover_position(position=60)

    assert cover.supported_features & CoverEntityFeature.SET_POSITION
    assert cover.is_opening is True
    assert cover.current_cover_position == 0
    central_control.group_send_command.assert_awaited_once_with(
        group_id=2,
        command="moveto",
        value=40,
    )


async def test_inverted_cover_tracks_opening_towards_zero() -> None:
    """Use the configured inverted position scale for timer tracking."""
    central_control = SimpleNamespace(
        prefix="",
        invert_position=True,
        group_send_command=AsyncMock(),
    )
    cover = BeckerCover(
        central_control=central_control,
        item={"id": 3, "name": "Inverted", "backend": "btr"},
        travel_times={"up": 20},
    )
    cover._travel_calculator.update_position(100)

    await cover.async_open_cover()

    assert cover.is_opening is True
    assert cover._travel_calculator.current_position() == 100
    central_control.group_send_command.assert_awaited_once_with(
        group_id=3,
        command="move",
        value=1,
    )
