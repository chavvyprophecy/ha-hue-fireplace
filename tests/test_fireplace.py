"""Fireplace engine tests with the bridge and the stream mocked out."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.hue_fireplace.fireplace import Fireplace
from custom_components.hue_fireplace.flame import DEFAULT_COLOUR

AREA = {
    "status": "inactive",
    "channels": [{"channel_id": 0}, {"channel_id": 1}],
    "light_services": [{"rtype": "light", "rid": "l1"}, {"rtype": "light", "rid": "l2"}],
}
OPTIONS = {"sync_bars": False, "turn_off_when_stopped": True, "auto_off_minutes": 0}


@pytest.fixture
def mocks():
    """Patch out the bridge REST helpers, the entertainment API and the DTLS streamer."""
    streamer = MagicMock()
    streamer.is_connected = True
    api = MagicMock()
    api.start_entertainment = AsyncMock()
    api.stop_entertainment = AsyncMock()
    api.close = AsyncMock()
    with (
        patch("custom_components.hue_fireplace.fireplace.bridge.get_area", AsyncMock(return_value=AREA)),
        patch("custom_components.hue_fireplace.fireplace.bridge.set_light", AsyncMock()) as set_light,
        patch("custom_components.hue_fireplace.fireplace.HueEntertainmentAPI", return_value=api),
        patch("custom_components.hue_fireplace.fireplace.HueDtlsStreamer", return_value=streamer),
    ):
        yield streamer, api, set_light


def _fireplace(hass):
    return Fireplace(hass, "1.2.3.4", "key", "client", "area", OPTIONS)


async def test_default_colour_matches_flame(hass, mocks):
    """The light reports the same default colour the flame uses."""
    assert _fireplace(hass).rgb == DEFAULT_COLOUR


async def test_send_failure_puts_fire_out(hass, mocks):
    """If sending frames fails, the fire turns off and says why instead of freezing."""
    streamer, api, set_light = mocks
    streamer.send_colors.side_effect = OSError("network is down")
    fire = _fireplace(hass)
    changes = []
    fire.add_listener(lambda: changes.append(fire.is_on))

    await fire.start()
    for _ in range(20):
        await asyncio.sleep(0.01)
        if not fire.is_on:
            break

    assert not fire.is_on
    assert "network is down" in fire.last_error
    assert changes[-1] is False
    streamer.disconnect.assert_called_once()
    api.stop_entertainment.assert_awaited_once()
    # Lights turned on at start, then off when the fire went out
    assert [c.args[-1] for c in set_light.await_args_list] == [True, True, False, False]


async def test_connect_failure_keeps_real_error(hass, mocks):
    """A failing clean-up doesn't replace the reason the stream didn't open."""
    streamer, api, _ = mocks
    streamer.connect.side_effect = OSError("handshake timed out")
    api.stop_entertainment.side_effect = RuntimeError("bridge unreachable")
    fire = _fireplace(hass)

    with pytest.raises(HomeAssistantError, match="handshake timed out"):
        await fire.start()
    assert not fire.is_on
