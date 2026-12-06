"""Shared device info for the fireplace's entities."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from . import FireplaceConfigEntry
from .const import CONF_AREA_ID, CONF_AREA_NAME, DOMAIN


class FireplaceEntity(Entity):
    """Base for entities that belong to one fireplace."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: FireplaceConfigEntry, key: str | None) -> None:
        """Attach to the fireplace device."""
        self._fire = entry.runtime_data
        area_id = entry.data[CONF_AREA_ID]
        self._attr_unique_id = area_id if key is None else f"{area_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, area_id)},
            name=entry.data.get(CONF_AREA_NAME) or "Fireplace",
            manufacturer="Hue Fireplace",
            model="Hue entertainment area",
        )

    async def async_added_to_hass(self) -> None:
        """Follow the fire's state."""
        await super().async_added_to_hass()
        self.async_on_remove(self._fire.add_listener(self.async_write_ha_state))
