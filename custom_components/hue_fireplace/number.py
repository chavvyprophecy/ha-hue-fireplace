"""Crackle: how much the fire flickers."""

from __future__ import annotations

from homeassistant.components.number import NumberMode, RestoreNumber
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FireplaceConfigEntry
from .entity import FireplaceEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireplaceConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the crackle slider."""
    async_add_entities([CrackleNumber(entry)])


class CrackleNumber(FireplaceEntity, RestoreNumber):
    """0 = a steady glow, 50 = the original flicker, 100 = a wild fire."""

    _attr_translation_key = "crackle"
    _attr_icon = "mdi:fire"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 5
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(self, entry: FireplaceConfigEntry) -> None:
        """Create the slider for one fireplace."""
        super().__init__(entry, "crackle")

    async def async_added_to_hass(self) -> None:
        """Bring back the last setting after a restart."""
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            self._fire.set_look(crackle=last.native_value)

    @property
    def native_value(self) -> float:
        """Current crackle."""
        return self._fire.crackle

    async def async_set_native_value(self, value: float) -> None:
        """Change the crackle; a burning fire changes at once."""
        self._fire.set_look(crackle=value)
