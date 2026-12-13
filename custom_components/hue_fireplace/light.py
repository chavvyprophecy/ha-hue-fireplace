"""The fire itself: on/off, brightness and colour, like any colour light."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_RGB_COLOR, ColorMode, LightEntity
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import FireplaceConfigEntry
from .entity import FireplaceEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FireplaceConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the fire light."""
    async_add_entities([FireplaceLight(entry)])


class FireplaceLight(FireplaceEntity, LightEntity, RestoreEntity):
    """Turn the fire on and off and pick its brightness and colour."""

    _attr_name = None
    _attr_icon = "mdi:fireplace"
    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}

    def __init__(self, entry: FireplaceConfigEntry) -> None:
        """Create the light for one fireplace."""
        super().__init__(entry, None)

    async def async_added_to_hass(self) -> None:
        """Bring back the last brightness, colour and on/off state after a restart."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            rgb = last.attributes.get(ATTR_RGB_COLOR)
            # Brightness is only reported while on; off states fall back to the saved copy
            bri = last.attributes.get(ATTR_BRIGHTNESS) or last.attributes.get("fire_brightness")
            self._fire.set_look(
                brightness=bri,
                rgb=tuple(rgb) if rgb else None,
            )
            # If the fire was burning when Home Assistant stopped, light it again
            if last.state == STATE_ON:
                self._fire.resume()

    @property
    def is_on(self) -> bool:
        """Whether the fire is burning."""
        return self._fire.is_on

    @property
    def brightness(self) -> int:
        """Fire brightness, 1-255."""
        return self._fire.brightness

    @property
    def rgb_color(self) -> tuple[int, int, int]:
        """Fire colour."""
        return self._fire.rgb

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Whether frames are flowing, and why the stream last dropped, if it did."""
        return {
            "streaming": self._fire.streaming,
            "last_error": self._fire.last_error,
            "fire_brightness": self._fire.brightness,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Light the fire, or change its brightness or colour."""
        self._fire.set_look(
            brightness=kwargs.get(ATTR_BRIGHTNESS),
            rgb=kwargs.get(ATTR_RGB_COLOR),
        )
        await self._fire.start()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Put the fire out."""
        await self._fire.stop()
