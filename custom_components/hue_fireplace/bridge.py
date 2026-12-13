"""Small Hue bridge helpers not covered by the hue-entertainment library."""

from __future__ import annotations

from typing import Any

import aiohttp


async def _request(
    session: aiohttp.ClientSession,
    host: str,
    app_key: str,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
) -> Any:
    async with session.request(
        method,
        f"https://{host}{path}",
        headers={"hue-application-key": app_key},
        json=body,
        ssl=False,
        timeout=aiohttp.ClientTimeout(total=10),
    ) as resp:
        resp.raise_for_status()
        return await resp.json()


async def get_area(session: aiohttp.ClientSession, host: str, app_key: str, area_id: str) -> dict[str, Any] | None:
    """Return the raw entertainment configuration, or None if it no longer exists."""
    try:
        res = await _request(session, host, app_key, "GET", f"/clip/v2/resource/entertainment_configuration/{area_id}")
    except aiohttp.ClientResponseError as err:
        if err.status == 404:
            return None
        raise
    data = res.get("data") if isinstance(res, dict) else None
    return data[0] if data else None


def area_lights(area: dict[str, Any]) -> list[str]:
    """Light ids in an entertainment configuration."""
    return [s.get("rid") for s in area.get("light_services", []) if s.get("rtype") == "light" and s.get("rid")]


def area_channels(area: dict[str, Any]) -> list[int]:
    """Channel ids in an entertainment configuration."""
    return [c.get("channel_id", 0) for c in area.get("channels", [])]


def area_status(area: dict[str, Any]) -> tuple[str, str]:
    """(status, rid of whoever is streaming) for an entertainment configuration."""
    streamer = area.get("active_streamer")
    rid = streamer.get("rid", "") if isinstance(streamer, dict) else ""
    return area.get("status", ""), rid


async def set_light(session: aiohttp.ClientSession, host: str, app_key: str, light_id: str, on: bool) -> None:
    """Switch one light on or off."""
    await _request(session, host, app_key, "PUT", f"/clip/v2/resource/light/{light_id}", {"on": {"on": on}})


async def lights_off(session: aiohttp.ClientSession, host: str, app_key: str, light_ids: list[str]) -> list[str]:
    """Which of these lights are switched off right now."""
    res = await _request(session, host, app_key, "GET", "/clip/v2/resource/light")
    wanted = set(light_ids)
    return [
        light["id"]
        for light in (res.get("data") or [] if isinstance(res, dict) else [])
        if light.get("id") in wanted and not light.get("on", {}).get("on", True)
    ]
