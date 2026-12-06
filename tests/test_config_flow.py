"""Config and options flow tests (bridge calls mocked)."""

from unittest.mock import AsyncMock, patch

from hue_entertainment import EntertainmentArea, LightChannel

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.hue_fireplace.const import DOMAIN

AREA = EntertainmentArea(id="12345678-1234-1234-1234-123456789abc", name="Fireplace",
                         channels=[LightChannel(0, "s0", "Left"), LightChannel(1, "s1", "Right")])
EMPTY = EntertainmentArea(id="aaaaaaaa-1234-1234-1234-123456789abc", name="Empty", channels=[])
API = "custom_components.hue_fireplace.config_flow.HueEntertainmentAPI"


async def test_full_flow(hass):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["step_id"] == "user"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": " 192.168.1.20 "})
    assert r["step_id"] == "link"
    with patch(API) as cls:
        api = cls.return_value
        api.pair = AsyncMock(return_value={"username": "u", "clientkey": "00" * 16})
        api.get_entertainment_areas = AsyncMock(return_value=[AREA, EMPTY])
        api.close = AsyncMock()
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
        assert r["step_id"] == "area"
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"area_id": AREA.id})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert r["title"] == "Fireplace"
    assert r["data"] == {"host": "192.168.1.20", "app_key": "u", "client_key": "00" * 16,
                         "area_id": AREA.id, "area_name": "Fireplace"}

    # Same area again is refused
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": "192.168.1.20"})
    with patch(API) as cls:
        api = cls.return_value
        api.pair = AsyncMock(return_value={"username": "u2", "clientkey": "11" * 16})
        api.get_entertainment_areas = AsyncMock(return_value=[AREA])
        api.close = AsyncMock()
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {"area_id": AREA.id})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "already_configured"


async def test_link_errors(hass):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": "1.2.3.4"})
    with patch(API) as cls:
        cls.return_value.close = AsyncMock()
        cls.return_value.pair = AsyncMock(side_effect=TimeoutError("Hue bridge pairing failed: Timeout waiting for bridge button press"))
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
        assert r["errors"] == {"base": "link_not_pressed"}
        cls.return_value.pair = AsyncMock(side_effect=TimeoutError("Hue bridge pairing failed: Cannot connect"))
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
        assert r["errors"] == {"base": "cannot_connect"}


async def test_no_areas(hass):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": "1.2.3.4"})
    with patch(API) as cls:
        api = cls.return_value
        api.close = AsyncMock()
        api.pair = AsyncMock(return_value={"username": "u", "clientkey": "00" * 16})
        api.get_entertainment_areas = AsyncMock(return_value=[EMPTY])
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
        assert r["step_id"] == "area" and r["errors"] == {"base": "no_areas"}
        # Area created in the Hue app, then Submit again
        api.get_entertainment_areas = AsyncMock(return_value=[AREA])
        r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
        assert r["step_id"] == "area" and not r["errors"]


async def test_options_flow(hass):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain=DOMAIN, unique_id=AREA.id, title="Fireplace",
                            data={"host": "1.2.3.4", "app_key": "u", "client_key": "00" * 16,
                                  "area_id": AREA.id, "area_name": "Fireplace"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert r["step_id"] == "init"
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"sync_bars": True, "turn_off_when_stopped": False, "auto_off_minutes": 90.0})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options == {"sync_bars": True, "turn_off_when_stopped": False, "auto_off_minutes": 90}
    fire = entry.runtime_data  # reloaded with the new options
    assert fire.sync_bars and fire.auto_off_minutes == 90 and not fire.turn_off_when_stopped
    # Entities exist; the old 1.0 switch does not
    assert hass.states.get("light.fireplace") is not None
    assert hass.states.get("number.fireplace_crackle").state == "50.0"
    assert hass.states.get("switch.fireplace") is None
