"""End-to-end test against a fake bridge on 127.0.0.1 (HTTPS :443 + DTLS :2100).

Skipped unless HUE_FAKE_BRIDGE=1; the fake bridge is started outside pytest.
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
    pytest.mark.skipif(os.environ.get("HUE_FAKE_BRIDGE") != "1", reason="needs fake bridge"),
    pytest.mark.enable_socket,
]
ID = "12345678-1234-1234-1234-123456789abc"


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
        options={"brightness": 150, "sync_bars": False, "turn_off_when_stopped": True, "auto_off_minutes": 0},
    )
    entry.add_to_hass(hass)
    with patch("custom_components.hue_fireplace.fireplace.WATCHDOG_SECONDS", 1):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        state = hass.states.get("switch.fireplace")
        assert state is not None and state.state == "off"

        await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.fireplace"}, blocking=True)
        assert hass.states.get("switch.fireplace").state == "on"
        await asyncio.sleep(2)
        assert hass.states.get("switch.fireplace").state == "on"

        await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.fireplace"}, blocking=True)
        assert hass.states.get("switch.fireplace").state == "off"
        await hass.async_add_executor_job(_restart_dtls)

        # Takeover: another app starts streaming while the fire is on
        await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.fireplace"}, blocking=True)
        await asyncio.sleep(1.5)
        await hass.async_add_executor_job(_bridge, "/takeover")
        await asyncio.sleep(2.5)
        await hass.async_block_till_done()
        st = hass.states.get("switch.fireplace")
        assert st.state == "off", st
        assert "took over" in st.attributes["last_error"]

        # While someone else streams, turning on is refused with a clear error
        with pytest.raises(Exception, match="streaming"):
            await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.fireplace"}, blocking=True)
        await hass.async_add_executor_job(_bridge, "/reset")
        await hass.async_add_executor_job(_restart_dtls)

        # Unload while burning puts the fire out
        await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.fireplace"}, blocking=True)
        await asyncio.sleep(0.5)
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
