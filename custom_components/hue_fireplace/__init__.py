"""Hue Fireplace: a flickering fire on Hue lights via the Entertainment API."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_APP_KEY,
    CONF_AREA_ID,
    CONF_AUTO_OFF,
    CONF_CLIENT_KEY,
    CONF_SYNC_BARS,
    CONF_TURN_OFF,
    DEFAULT_AUTO_OFF,
    DEFAULT_SYNC_BARS,
    DEFAULT_TURN_OFF,
    DOMAIN,
)
from .fireplace import Fireplace

PLATFORMS = [Platform.LIGHT, Platform.NUMBER]

type FireplaceConfigEntry = ConfigEntry[Fireplace]


def options_with_defaults(entry: ConfigEntry) -> dict:
    """Entry options, filled in with defaults."""
    return {
        CONF_SYNC_BARS: DEFAULT_SYNC_BARS,
        CONF_TURN_OFF: DEFAULT_TURN_OFF,
        CONF_AUTO_OFF: DEFAULT_AUTO_OFF,
        **entry.options,
    }


async def async_setup_entry(hass: HomeAssistant, entry: FireplaceConfigEntry) -> bool:
    """Set up a fireplace from a config entry."""
    # Version 1.0 had a switch; the light replaces it
    registry = er.async_get(hass)
    if old := registry.async_get_entity_id("switch", DOMAIN, entry.data[CONF_AREA_ID]):
        registry.async_remove(old)

    entry.runtime_data = Fireplace(
        hass,
        entry.data[CONF_HOST],
        entry.data[CONF_APP_KEY],
        entry.data[CONF_CLIENT_KEY],
        entry.data[CONF_AREA_ID],
        options_with_defaults(entry),
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload_on_change))
    return True


async def _reload_on_change(hass: HomeAssistant, entry: FireplaceConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: FireplaceConfigEntry) -> bool:
    """Unload a config entry, putting the fire out first."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.shutdown()
    return unloaded
