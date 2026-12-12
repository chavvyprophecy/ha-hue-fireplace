"""End-to-end test against a fake bridge on 127.0.0.1 (HTTPS :443 + DTLS :2100).

Skipped unless HUE_FAKE_BRIDGE=1; the fake bridge is started outside pytest.
Set HUE_FAKE_BRIDGE_DTLS_OUT to the file the fake DTLS server writes what it receives to.
"""

import asyncio
import json
import os
import ssl
import urllib.request
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hue_fireplace.const import DOMAIN

pytestmark = [
    pytest.mark.skipif(
        os.environ.get("HUE_FAKE_BRIDGE") != "1" or not os.environ.get("HUE_FAKE_BRIDGE_DTLS_OUT"),
        reason="needs fake bridge (HUE_FAKE_BRIDGE=1 and HUE_FAKE_BRIDGE_DTLS_OUT)",
    ),
    pytest.mark.enable_socket,
]
ID = "12345678-1234-1234-1234-123456789abc"
DTLS_OUT = os.environ.get("HUE_FAKE_BRIDGE_DTLS_OUT", "")


def _frames(path, start):
    """Decode HueStream v2 frames written by the fake DTLS server: (channel, r, g, b) 8-bit."""
    data = open(path, "rb").read()[start:]
    out = []
    for i in range(0, len(data) - 65, 66):
        p = data[i:i + 66]
        if p[:9] != b"HueStream":
            continue
        for o in (52, 59):
            out.append((p[o], p[o + 1], p[o + 3], p[o + 5]))
    return out


def _restart_dtls():
    # openssl's test server doesn't notice a client went away; a real bridge does
    import subprocess, time
    subprocess.run(["pkill", "-f", "s_server"], check=False)
    time.sleep(0.7)


def _bridge(path):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    urllib.request.urlopen(f"https://127.0.0.1{path}", context=ctx).read()


@pytest.fixture
def expected_lingering_tasks():
    return True


@pytest.fixture
def expected_lingering_timers():
    return True


async def test_on_off_takeover_autooff(hass, socket_enabled):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=ID, title="Fireplace",
        data={"host": "127.0.0.1", "app_key": "testuser", "client_key": "00112233445566778899AABBCCDDEEFF",
              "area_id": ID, "area_name": "Fireplace"},
        options={"sync_bars": False, "turn_off_when_stopped": True, "auto_off_minutes": 0},
    )
    entry.add_to_hass(hass)
    with patch("custom_components.hue_fireplace.fireplace.WATCHDOG_SECONDS", 1):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        state = hass.states.get("light.fireplace")
        assert state is not None and state.state == "off"

        await hass.services.async_call("light", "turn_on", {"entity_id": "light.fireplace"}, blocking=True)
        assert hass.states.get("light.fireplace").state == "on"
        await asyncio.sleep(2)
        st = hass.states.get("light.fireplace")
        assert st.state == "on" and st.attributes["brightness"] == 180

        # Live changes while burning: pure red, full brightness, wild crackle
        mark = os.path.getsize(DTLS_OUT)
        await hass.services.async_call("light", "turn_on", {"entity_id": "light.fireplace", "rgb_color": [255, 0, 0], "brightness": 255}, blocking=True)
        await hass.services.async_call("number", "set_value", {"entity_id": "number.fireplace_crackle", "value": 100}, blocking=True)
        await asyncio.sleep(2)
        st = hass.states.get("light.fireplace")
        assert st.attributes["rgb_color"] == (255, 0, 0) and st.attributes["brightness"] == 255
        assert hass.states.get("number.fireplace_crackle").state == "100.0"
        frames = _frames(DTLS_OUT, mark)[10:]
        assert frames, "no frames after the change"
        assert all(g == 0 and b == 0 for _, r, g, b in frames), "colour change didn't reach the stream"
        reds = [r for _, r, g, b in frames]
        assert max(reds) > 180 and min(reds) < max(reds), reds[:20]

        await hass.services.async_call("light", "turn_off", {"entity_id": "light.fireplace"}, blocking=True)
        assert hass.states.get("light.fireplace").state == "off"
        await hass.async_add_executor_job(_restart_dtls)

        # Takeover: another app starts streaming while the fire is on
        await hass.services.async_call("light", "turn_on", {"entity_id": "light.fireplace"}, blocking=True)
        await asyncio.sleep(1.5)
        await hass.async_add_executor_job(_bridge, "/takeover")
        await asyncio.sleep(2.5)
        await hass.async_block_till_done()
        st = hass.states.get("light.fireplace")
        assert st.state == "off", st
        assert "took over" in st.attributes["last_error"]

        # While someone else streams, turning on is refused with a clear error
        with pytest.raises(Exception, match="streaming"):
            await hass.services.async_call("light", "turn_on", {"entity_id": "light.fireplace"}, blocking=True)
        await hass.async_add_executor_job(_bridge, "/reset")
        await hass.async_add_executor_job(_restart_dtls)

        # Unload while burning puts the fire out
        await hass.services.async_call("light", "turn_on", {"entity_id": "light.fireplace"}, blocking=True)
        await asyncio.sleep(0.5)
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
