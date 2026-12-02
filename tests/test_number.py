"""Tests for per-cover travel-time configuration entities."""

from types import ModuleType, SimpleNamespace
import sys
from unittest.mock import AsyncMock


def _install_homeassistant_stubs() -> None:
    """Install the Home Assistant types needed to import the number platform."""
    homeassistant = ModuleType("homeassistant")
    components = ModuleType("homeassistant.components")
    number = ModuleType("homeassistant.components.number")
    config_entries = ModuleType("homeassistant.config_entries")
    const = ModuleType("homeassistant.const")
    core = ModuleType("homeassistant.core")
    helpers = ModuleType("homeassistant.helpers")
    device_registry = ModuleType("homeassistant.helpers.device_registry")
    entity_platform = ModuleType("homeassistant.helpers.entity_platform")

    class ConfigEntry:
        @classmethod
        def __class_getitem__(cls, item):
            return cls

    class DeviceInfo(dict):
        pass

    class NumberDeviceClass:
        DURATION = "duration"

    class NumberEntity:
        pass

    class NumberMode:
        BOX = "box"

    class EntityCategory:
        CONFIG = "config"

    class Platform:
        CLIMATE = "climate"
        COVER = "cover"
        LIGHT = "light"
        NUMBER = "number"
        SCENE = "scene"
        SENSOR = "sensor"

    class CoverDeviceClass:
        AWNING = "awning"
        DOOR = "door"
        WINDOW = "window"
        SHUTTER = "shutter"
        BLIND = "blind"
        SHADE = "shade"

    class UnitOfTime:
        SECONDS = "s"

    number.NumberDeviceClass = NumberDeviceClass
    number.NumberEntity = NumberEntity
    number.NumberMode = NumberMode
    config_entries.ConfigEntry = ConfigEntry
    const.EntityCategory = EntityCategory
    const.Platform = Platform
    const.UnitOfTime = UnitOfTime
    core.HomeAssistant = object
    device_registry.DeviceInfo = DeviceInfo
    entity_platform.AddEntitiesCallback = object

    cover = ModuleType("homeassistant.components.cover")
    cover.CoverDeviceClass = CoverDeviceClass
    sys.modules.update(
        {
            "homeassistant": homeassistant,
            "homeassistant.components": components,
            "homeassistant.components.cover": cover,
            "homeassistant.components.number": number,
            "homeassistant.config_entries": config_entries,
            "homeassistant.const": const,
            "homeassistant.core": core,
            "homeassistant.helpers": helpers,
            "homeassistant.helpers.device_registry": device_registry,
            "homeassistant.helpers.entity_platform": entity_platform,
        }
    )


_install_homeassistant_stubs()

from custom_components.becker_centralcontrol_has.number import (  # noqa: E402
    BeckerCoverTravelTimeNumber,
)


async def test_setting_travel_time_persists_and_reloads_entry() -> None:
    """Persist values in the existing per-cover options mapping."""
    entry = SimpleNamespace(
        entry_id="entry",
        options={"other_option": True, "travel_times": {"12": {"down": 26.5}}},
    )
    hass = SimpleNamespace(
        config_entries=SimpleNamespace(
            async_update_entry=lambda updated_entry, *, options: setattr(
                updated_entry, "options", options
            ),
            async_reload=AsyncMock(return_value=True),
        )
    )
    entity = BeckerCoverTravelTimeNumber(
        entry,
        {"id": 12, "name": "Living room"},
        "up",
    )
    entity.hass = hass

    await entity.async_set_native_value(30)

    assert entry.options == {
        "other_option": True,
        "travel_times": {"12": {"down": 26.5, "up": 30.0}},
    }
    hass.config_entries.async_reload.assert_awaited_once_with("entry")


async def test_zero_removes_one_direction_and_preserves_the_other() -> None:
    """Allow a direction to be disabled without losing the opposite duration."""
    entry = SimpleNamespace(
        entry_id="entry",
        options={"travel_times": {"12": {"up": 30, "down": 26.5}}},
    )
    hass = SimpleNamespace(
        config_entries=SimpleNamespace(
            async_update_entry=lambda updated_entry, *, options: setattr(
                updated_entry, "options", options
            ),
            async_reload=AsyncMock(return_value=True),
        )
    )
    entity = BeckerCoverTravelTimeNumber(
        entry,
        {"id": 12, "name": "Living room"},
        "up",
    )
    entity.hass = hass

    await entity.async_set_native_value(0)

    assert entry.options["travel_times"] == {"12": {"down": 26.5}}
    assert entity.native_value == 0
