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
OURS = {**AREA, "status": "active", "active_streamer": {"rid": "us"}}
BUSY = {**AREA, "status": "active", "active_streamer": {"rid": "sync-box"}}
OPTIONS = {"sync_bars": False, "turn_off_when_stopped": True, "auto_off_minutes": 0}


def _streamer():
    s = MagicMock()
    s.is_connected = True
    return s


class Mocks:
    """Handles on the patched bridge, entertainment API and streamers."""

    def __init__(self):
        self.streamers = []
        self.api = MagicMock()
        self.api.start_entertainment = AsyncMock()
        self.api.stop_entertainment = AsyncMock()
        self.api.close = AsyncMock()
        # What the bridge reports: "free", or "busy" with another app's stream
        self.bridge = "free"
        self.fire = None
        self.get_area = AsyncMock(side_effect=self._area)
        self.set_light = AsyncMock()
        self.lights_off = AsyncMock(return_value=[])
        # Each new stream gets a fresh streamer; tests can pre-load failing ones
        self.next_streamers = []

    async def _area(self, *_):
        if self.bridge == "busy":
            return BUSY
        # While our stream is open the bridge shows it as active and ours
        return OURS if self.fire and self.fire.streaming else AREA

    def new_streamer(self):
        s = self.next_streamers.pop(0) if self.next_streamers else _streamer()
        self.streamers.append(s)
        return s

    def light_calls(self):
        return [(c.args[3], c.args[4]) for c in self.set_light.await_args_list]


@pytest.fixture
def mocks():
    m = Mocks()
    base = "custom_components.hue_fireplace.fireplace"
    with (
        patch(f"{base}.bridge.get_area", m.get_area),
        patch(f"{base}.bridge.set_light", m.set_light),
        patch(f"{base}.bridge.lights_off", m.lights_off),
        patch(f"{base}.HueEntertainmentAPI", return_value=m.api),
        patch(f"{base}.HueDtlsStreamer", side_effect=m.new_streamer),
        patch(f"{base}.RETRY_SECONDS", (0.01, 0.01)),
        patch(f"{base}.WATCHDOG_SECONDS", 0.01),
    ):
        yield m


@pytest.fixture
def make_fire(hass, mocks):
    def make():
        mocks.fire = Fireplace(hass, "1.2.3.4", "key", "client", "area", OPTIONS)
        return mocks.fire

    return make


async def _until(check, timeout=1.0):
    for _ in range(int(timeout / 0.01)):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition never became true")


async def test_default_colour_matches_flame(make_fire, mocks):
    """The light reports the same default colour the flame uses."""
    assert make_fire().rgb == DEFAULT_COLOUR


async def test_send_failure_reconnects(make_fire, mocks):
    """If sending frames fails, the fire stays on and comes back by itself."""
    broken = _streamer()
    broken.send_colors.side_effect = OSError("network is down")
    mocks.next_streamers.append(broken)
    fire = make_fire()

    await fire.start()
    await _until(lambda: len(mocks.streamers) == 2 and fire.streaming)
    await asyncio.sleep(0.05)
    assert len(mocks.streamers) == 2  # and it stays up

    assert fire.is_on
    assert fire.last_error is None
    broken.disconnect.assert_called_once()
    # Our own stream broke, so the area is released before reconnecting
    mocks.api.stop_entertainment.assert_awaited_once()
    # The lights were never switched off
    assert ("l1", False) not in mocks.light_calls()
    await fire.stop()


async def test_keeps_retrying_while_bridge_is_down(make_fire, mocks):
    """While the bridge can't be reached the fire stays on, says why, and keeps trying."""
    dropped = _streamer()
    mocks.next_streamers.append(dropped)
    fire = make_fire()
    await fire.start()

    mocks.get_area.side_effect = OSError("no route to host")
    dropped.is_connected = False
    await _until(lambda: fire.last_error and "try 2" in fire.last_error)
    assert fire.is_on and not fire.streaming
    assert "no route to host" in fire.last_error

    mocks.get_area.side_effect = mocks._area
    await _until(lambda: fire.streaming)
    assert fire.last_error is None
    await fire.stop()


async def test_waits_for_other_app_then_resumes(make_fire, mocks):
    """When a Sync Box takes over, leave it alone and come back once it's done."""
    fire = make_fire()
    await fire.start()
    await asyncio.sleep(0.05)  # let the watchdog see our own stream first
    mocks.bridge = "busy"
    await _until(lambda: not fire.streaming)
    await asyncio.sleep(0.05)

    assert fire.is_on
    assert "Another app" in fire.last_error
    # Never stopped the other app's stream
    mocks.api.stop_entertainment.assert_not_awaited()
    assert len(mocks.streamers) == 1

    mocks.bridge = "free"
    await _until(lambda: fire.streaming)
    assert len(mocks.streamers) == 2
    await fire.stop()


async def test_turns_switched_off_bars_back_on(make_fire, mocks):
    """A bar switched off elsewhere is switched back on while the fire burns."""
    fire = make_fire()
    await fire.start()
    mocks.lights_off.return_value = ["l2"]
    await _until(lambda: mocks.light_calls().count(("l2", True)) >= 2)
    assert len(mocks.streamers) == 1  # without restarting the stream
    await fire.stop()


async def test_stop_while_reconnecting(make_fire, mocks):
    """Turning the fire off in HA ends the retries and turns the lights off."""
    fire = make_fire()
    await fire.start()
    await asyncio.sleep(0.05)  # let the watchdog see our own stream first
    mocks.bridge = "busy"
    await _until(lambda: not fire.streaming)

    await fire.stop()
    count = len(mocks.streamers)
    await asyncio.sleep(0.05)

    assert not fire.is_on
    assert fire._reconnect_task is None
    assert len(mocks.streamers) == count
    assert mocks.light_calls()[-2:] == [("l1", False), ("l2", False)]


async def test_resume_after_restart(make_fire, mocks):
    """resume() turns the fire on and keeps trying until the bridge answers."""
    booting = [OSError("bridge still booting")]
    real = mocks._area

    async def area(*args):
        if booting:
            raise booting.pop()
        return await real(*args)

    mocks.get_area.side_effect = area
    fire = make_fire()

    fire.resume()
    assert fire.is_on
    await _until(lambda: fire.streaming)
    await fire.stop()


async def test_connect_failure_keeps_real_error(make_fire, mocks):
    """A failing clean-up doesn't replace the reason the stream didn't open."""
    broken = _streamer()
    broken.connect.side_effect = OSError("handshake timed out")
    mocks.next_streamers.append(broken)
    mocks.api.stop_entertainment.side_effect = RuntimeError("bridge unreachable")
    fire = make_fire()

    with pytest.raises(HomeAssistantError, match="handshake timed out"):
        await fire.start()
    assert not fire.is_on
