"""Setup flow: bridge address, link-button pairing, then pick the entertainment area."""

from __future__ import annotations

import logging
from typing import Any

from hue_entertainment import HueEntertainmentAPI
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_APP_KEY,
    CONF_AREA_ID,
    CONF_AREA_NAME,
    CONF_AUTO_OFF,
    CONF_BRIGHTNESS,
    CONF_CLIENT_KEY,
    CONF_SYNC_BARS,
    CONF_TURN_OFF,
    DEFAULT_AUTO_OFF,
    DEFAULT_BRIGHTNESS,
    DEFAULT_SYNC_BARS,
    DEFAULT_TURN_OFF,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


class HueFireplaceConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle setup of a Hue Fireplace."""

    VERSION = 1

    def __init__(self) -> None:
        """Start a fresh flow."""
        self._host = ""
        self._creds: dict[str, str] = {}
        self._areas: dict[str, str] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Options: brightness, sync, auto-off."""
        return HueFireplaceOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the bridge address (prefilled from the Hue integration if present)."""
        if user_input is not None:
            self._host = user_input[CONF_HOST].strip()
            return await self.async_step_link()

        suggested = ""
        for entry in self.hass.config_entries.async_entries("hue"):
            if host := entry.data.get(CONF_HOST):
                suggested = host
                break
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_HOST, default=suggested): str}),
        )

    async def async_step_link(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask the user to press the link button, then pair."""
        errors: dict[str, str] = {}
        if user_input is not None:
            api = HueEntertainmentAPI(self._host)
            try:
                self._creds = await api.pair("hue_fireplace#home_assistant")
            except TimeoutError as err:
                _LOGGER.debug("Pairing failed: %s", err)
                errors["base"] = "link_not_pressed" if "button" in str(err).lower() else "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error while pairing")
                errors["base"] = "cannot_connect"
            finally:
                await api.close()
            if not errors:
                return await self.async_step_area()
        return self.async_show_form(
            step_id="link",
            errors=errors,
            description_placeholders={"host": self._host},
        )

    async def async_step_area(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pick which entertainment area is the fireplace."""
        errors: dict[str, str] = {}
        # An empty submit (after "no areas") just re-reads the bridge
        if user_input is not None and user_input.get(CONF_AREA_ID):
            area_id = user_input[CONF_AREA_ID]
            await self.async_set_unique_id(area_id)
            self._abort_if_unique_id_configured()
            name = self._areas.get(area_id, "Fireplace")
            return self.async_create_entry(
                title=name,
                data={
                    CONF_HOST: self._host,
                    CONF_APP_KEY: self._creds["username"],
                    CONF_CLIENT_KEY: self._creds["clientkey"],
                    CONF_AREA_ID: area_id,
                    CONF_AREA_NAME: name,
                },
            )

        api = HueEntertainmentAPI(self._host, self._creds["username"])
        try:
            areas = await api.get_entertainment_areas()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Could not list entertainment areas")
            areas = None
            errors["base"] = "cannot_connect"
        finally:
            await api.close()

        if areas is not None:
            self._areas = {a.id: a.name for a in areas if a.channels}
            if not self._areas:
                errors["base"] = "no_areas"

        options = [selector.SelectOptionDict(value=k, label=v) for k, v in self._areas.items()]
        schema = (
            vol.Schema(
                {
                    vol.Required(CONF_AREA_ID): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=options)
                    )
                }
            )
            if options
            else vol.Schema({})
        )
        return self.async_show_form(step_id="area", data_schema=schema, errors=errors)


class HueFireplaceOptionsFlow(OptionsFlow):
    """Change how the fire looks and behaves."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the options form."""
        if user_input is not None:
            user_input[CONF_BRIGHTNESS] = int(user_input[CONF_BRIGHTNESS])
            user_input[CONF_AUTO_OFF] = int(user_input[CONF_AUTO_OFF])
            return self.async_create_entry(data=user_input)

        o = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(CONF_BRIGHTNESS, default=o.get(CONF_BRIGHTNESS, DEFAULT_BRIGHTNESS)): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=10, max=250, step=10, unit_of_measurement="%", mode=selector.NumberSelectorMode.SLIDER)
                ),
                vol.Required(CONF_SYNC_BARS, default=o.get(CONF_SYNC_BARS, DEFAULT_SYNC_BARS)): bool,
                vol.Required(CONF_TURN_OFF, default=o.get(CONF_TURN_OFF, DEFAULT_TURN_OFF)): bool,
                vol.Required(CONF_AUTO_OFF, default=o.get(CONF_AUTO_OFF, DEFAULT_AUTO_OFF)): selector.NumberSelector(
                    selector.NumberSelectorConfig(min=0, max=1440, step=5, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX)
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
