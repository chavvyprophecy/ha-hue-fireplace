"""Constants for Hue Fireplace."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "hue_fireplace"

CONF_APP_KEY: Final = "app_key"
CONF_CLIENT_KEY: Final = "client_key"
CONF_AREA_ID: Final = "area_id"
CONF_AREA_NAME: Final = "area_name"

CONF_SYNC_BARS: Final = "sync_bars"
CONF_TURN_OFF: Final = "turn_off_when_stopped"
CONF_AUTO_OFF: Final = "auto_off_minutes"

DEFAULT_SYNC_BARS: Final = False
DEFAULT_TURN_OFF: Final = True
DEFAULT_AUTO_OFF: Final = 0

# Frames per second sent to the bridge. The bridge passes about 25 per second
# on to the lights, so sending more gains nothing.
FRAME_RATE: Final = 25
# How often to check that our stream is still the active one
WATCHDOG_SECONDS: Final = 10
# After the stream is lost, wait this long between tries to bring it back.
# The last value repeats until the fire is back or someone turns it off.
RETRY_SECONDS: Final = (5, 10, 20, 30, 60)
