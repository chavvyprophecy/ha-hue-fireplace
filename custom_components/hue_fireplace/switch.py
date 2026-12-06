"""The fireplace on/off switch."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FireplaceConfigEntry
from .const import CONF_AREA_ID, CONF_AREA_NAME, DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireplaceConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switch."""
    async_add_entities([FireplaceSwitch(entry)])


class FireplaceSwitch(SwitchEntity):
    """Turns the fire on and off."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_icon = "mdi:fireplace"
    _attr_should_poll = False

    def __init__(self, entry: FireplaceConfigEntry) -> None:
        """Create the switch for one fireplace."""
        self._fire = entry.runtime_data
        self._attr_unique_id = entry.data[CONF_AREA_ID]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.data[CONF_AREA_ID])},
            name=entry.data.get(CONF_AREA_NAME) or "Fireplace",
            manufacturer="Hue Fireplace",
            model="Hue entertainment area",
        )

    async def async_added_to_hass(self) -> None:
        """Follow the fire's state."""
        self.async_on_remove(self._fire.add_listener(self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        """Whether the fire is burning."""
        return self._fire.is_on

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Why the fire last stopped on its own, if it did."""
        return {"last_error": self._fire.last_error}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Light the fire."""
        await self._fire.start()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Put the fire out."""
        await self._fire.stop()
