"""Runs the fire: starts and stops the Hue entertainment stream and sends frames."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import suppress
import logging
from typing import Any

from hue_entertainment import HueDtlsStreamer, HueEntertainmentAPI, LightColorCommand

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later

from . import bridge
from .const import FRAME_RATE, RETRY_SECONDS, WATCHDOG_SECONDS
from .flame import DEFAULT_COLOUR, Flame, base_colour

_LOGGER = logging.getLogger(__name__)


class Fireplace:
    """One fireplace: an entertainment area on a Hue bridge."""

    def __init__(
        self,
        hass: HomeAssistant,
        host: str,
        app_key: str,
        client_key: str,
        area_id: str,
        options: dict[str, Any],
    ) -> None:
        """Set up the controller. Nothing touches the bridge until start()."""
        self.hass = hass
        self.host = host
        self.app_key = app_key
        self.client_key = client_key
        self.area_id = area_id
        # The look; changed live by the light and crackle entities
        self.brightness = 180  # 0-255, as Home Assistant lights use
        self.rgb: tuple[int, int, int] = DEFAULT_COLOUR
        self.crackle = 50  # 0-100
        self._base = base_colour(self.rgb)
        self.sync_bars = bool(options["sync_bars"])
        self.turn_off_when_stopped = bool(options["turn_off_when_stopped"])
        self.auto_off_minutes = int(options["auto_off_minutes"])

        # is_on is what you asked for: it stays True while a lost stream is being reconnected
        self.is_on = False
        self.last_error: str | None = None
        self._session = async_get_clientsession(hass, verify_ssl=False)
        self._api = HueEntertainmentAPI(host, app_key)
        self._streamer: HueDtlsStreamer | None = None
        self._lights: list[str] = []
        self._frame_task: asyncio.Task[None] | None = None
        self._watchdog_task: asyncio.Task[None] | None = None
        self._reconnect_task: asyncio.Task[None] | None = None
        self._cancel_auto_off: CALLBACK_TYPE | None = None
        self._lock = asyncio.Lock()
        self._listeners: list[Callable[[], None]] = []

    # ---- state listeners (the light and crackle entities) ----

    @callback
    def add_listener(self, update: Callable[[], None]) -> Callable[[], None]:
        """Call update() whenever the fire turns on or off or its look changes."""
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    # ---- public ----

    @callback
    def set_look(
        self,
        brightness: int | None = None,
        rgb: tuple[int, int, int] | None = None,
        crackle: float | None = None,
    ) -> None:
        """Change brightness, colour or crackle; a burning fire picks it up at once."""
        if brightness is not None:
            self.brightness = max(1, min(255, int(brightness)))
        if rgb is not None:
            self.rgb = tuple(int(c) for c in rgb)  # type: ignore[assignment]
            self._base = base_colour(self.rgb)
        if crackle is not None:
            self.crackle = max(0.0, min(100.0, float(crackle)))
        self._notify()

    @property
    def streaming(self) -> bool:
        """Whether frames are reaching the bridge right now (False while reconnecting)."""
        return self._streamer is not None

    async def start(self) -> None:
        """Light the fire. Raises if the stream can't be opened, and the fire stays off."""
        async with self._lock:
            if self.is_on:
                return
            await self._connect_locked()
            self._turned_on()
        self._notify()

    @callback
    def resume(self) -> None:
        """Turn the fire on and keep trying until the stream opens (used after a restart)."""
        if self.is_on:
            return
        self._turned_on()
        self._schedule_reconnect(first_delay=0)
        self._notify()

    async def stop(self) -> None:
        """Put the fire out. This is the only way it stays out, apart from auto-off."""
        # Mark it off first so a reconnect in progress gives up
        was_on, self.is_on = self.is_on, False
        if self._cancel_auto_off:
            self._cancel_auto_off()
            self._cancel_auto_off = None
        reconnect, self._reconnect_task = self._reconnect_task, None
        if reconnect and reconnect is not asyncio.current_task():
            reconnect.cancel()
        async with self._lock:
            await self._disconnect_locked(release=True)
            if was_on and self.turn_off_when_stopped:
                await self._set_lights(False)
        if was_on:
            _LOGGER.info("Fireplace off")
        self._notify()

    async def shutdown(self) -> None:
        """Stop and release resources (integration unload)."""
        await self.stop()
        await self._api.close()

    # ---- internals ----

    @callback
    def _turned_on(self) -> None:
        self.is_on = True
        if self.auto_off_minutes > 0 and not self._cancel_auto_off:
            self._cancel_auto_off = async_call_later(
                self.hass, self.auto_off_minutes * 60, self._auto_off
            )
        _LOGGER.info("Fireplace on")

    async def _set_lights(self, on: bool, lights: list[str] | None = None) -> None:
        await asyncio.gather(
            *(bridge.set_light(self._session, self.host, self.app_key, lid, on) for lid in lights or self._lights),
            return_exceptions=True,
        )

    async def _connect_locked(self) -> None:
        """Open the stream and start sending frames. Raises HomeAssistantError on failure."""
        try:
            area = await bridge.get_area(self._session, self.host, self.app_key, self.area_id)
        except Exception as err:
            raise HomeAssistantError(f"Can't reach the Hue bridge at {self.host}: {err}") from err
        if area is None:
            raise HomeAssistantError(
                "The entertainment area no longer exists. Remove and re-add the Hue Fireplace integration."
            )
        channels = bridge.area_channels(area)
        if not channels:
            raise HomeAssistantError("The entertainment area has no lights in it.")
        status, _ = bridge.area_status(area)
        if status == "active":
            raise HomeAssistantError(
                "Another app (such as a Hue Sync Box) is streaming to this area right now. "
                "If nothing else is, wait 30 seconds and try again."
            )
        self._lights = bridge.area_lights(area)

        # Turn the bars on first so the stream is visible
        await self._set_lights(True)

        streamer = HueDtlsStreamer()
        try:
            await self._api.start_entertainment(self.area_id)
        except Exception as err:
            raise HomeAssistantError(f"The bridge refused to start the stream: {err}") from err
        try:
            await self.hass.async_add_executor_job(
                streamer.connect, self.host, self.app_key, self.client_key, self.area_id
            )
        except Exception as err:
            # Don't let a failed clean-up hide the reason the stream didn't open
            try:
                await self._api.stop_entertainment(self.area_id)
            except Exception:
                _LOGGER.debug("Could not stop the entertainment area after a failed connect", exc_info=True)
            raise HomeAssistantError(f"Could not open the stream to the bridge: {err}") from err

        self._streamer = streamer
        self.last_error = None
        self._frame_task = self.hass.async_create_background_task(
            self._frame_loop(streamer, channels), "hue_fireplace frames"
        )
        self._watchdog_task = self.hass.async_create_background_task(
            self._watchdog(streamer), "hue_fireplace watchdog"
        )

    async def _disconnect_locked(self, *, release: bool) -> None:
        """Stop sending frames and close the stream. Leaves is_on and the lights alone.

        release: also tell the bridge the entertainment area is free. Skip it when
        another app has taken the area over, since it's theirs now.
        """
        current = asyncio.current_task()
        for task in (self._frame_task, self._watchdog_task):
            if task and task is not current:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
        self._frame_task = self._watchdog_task = None

        streamer, self._streamer = self._streamer, None
        if streamer:
            try:
                await self.hass.async_add_executor_job(streamer.disconnect)
            except Exception:
                _LOGGER.debug("Could not close the stream cleanly", exc_info=True)
            if release:
                try:
                    await self._api.stop_entertainment(self.area_id)
                except Exception:
                    _LOGGER.debug("Could not stop the entertainment area", exc_info=True)

    async def _frame_loop(self, streamer: HueDtlsStreamer, channels: list[int]) -> None:
        # The flame math runs at 50 steps per second; we send every 2nd step
        steps_per_frame = max(1, round(50 / FRAME_RATE))
        flames = [Flame(0 if self.sync_bars else i * 36) for i in range(len(channels))]
        interval = 1 / FRAME_RATE
        loop = asyncio.get_running_loop()
        next_tick = loop.time()
        while True:
            brightness = self.brightness / 255
            crackle = self.crackle / 100
            base = self._base
            for flame in flames:
                for _ in range(steps_per_frame):
                    flame.step(brightness, crackle, base)
            commands = []
            for i, channel in enumerate(channels):
                r, g, b = flames[0 if self.sync_bars else i].colour
                commands.append(LightColorCommand(channel_id=channel, red=r * 257, green=g * 257, blue=b * 257))
            try:
                streamer.send_colors(commands)
            except Exception as err:
                # Without this the task would die quietly and leave the fire "on" but frozen
                _LOGGER.debug("Sending frames failed", exc_info=True)
                await self._lost_stream(streamer, f"Sending to the bridge failed: {err}", release=True)
                return
            next_tick += interval
            await asyncio.sleep(max(0, next_tick - loop.time()))

    async def _watchdog(self, streamer: HueDtlsStreamer) -> None:
        """Notice when the stream dies, another app takes over, or a bar gets switched off."""
        baseline: str | None = None
        while True:
            await asyncio.sleep(WATCHDOG_SECONDS)
            if not streamer.is_connected:
                await self._lost_stream(streamer, "The connection to the bridge dropped.", release=True)
                return
            try:
                area = await bridge.get_area(self._session, self.host, self.app_key, self.area_id)
            except Exception:  # bridge briefly unreachable; check again next time
                continue
            if area is None:
                await self._lost_stream(streamer, "The entertainment area was deleted.", release=False)
                return
            status, rid = bridge.area_status(area)
            if baseline is None:
                baseline = rid
            if status != "active" or rid != baseline:
                await self._lost_stream(
                    streamer, "Another app (such as a Hue Sync Box) took over the stream.", release=False
                )
                return
            # Someone switched a bar off (Hue app, a wall switch, a power blip): turn it back on
            try:
                off = await bridge.lights_off(self._session, self.host, self.app_key, self._lights)
            except Exception:
                continue
            if off:
                _LOGGER.info("Turning %s fireplace light(s) back on", len(off))
                await self._set_lights(True, off)

    async def _lost_stream(self, streamer: HueDtlsStreamer, reason: str, *, release: bool) -> None:
        """The stream broke on its own: close it and keep trying to bring it back."""
        async with self._lock:
            # The fire may already have been stopped, or restarted with a new stream
            if self._streamer is not streamer:
                return
            _LOGGER.warning("Fireplace stream lost, will keep retrying: %s", reason)
            self.last_error = reason
            await self._disconnect_locked(release=release)
            if self.is_on:
                self._schedule_reconnect(first_delay=RETRY_SECONDS[0])
        self._notify()

    @callback
    def _schedule_reconnect(self, *, first_delay: float) -> None:
        if self._reconnect_task is None:
            self._reconnect_task = self.hass.async_create_background_task(
                self._reconnect_loop(first_delay), "hue_fireplace reconnect"
            )

    async def _reconnect_loop(self, first_delay: float) -> None:
        """Retry opening the stream until it works or the fire is turned off."""
        delays = [first_delay, *RETRY_SECONDS[1:]]
        attempt = 0
        try:
            while self.is_on:
                await asyncio.sleep(delays[min(attempt, len(delays) - 1)])
                attempt += 1
                async with self._lock:
                    if not self.is_on or self._streamer is not None:
                        return
                    try:
                        await self._connect_locked()
                    except Exception as err:
                        self.last_error = f"Reconnecting (try {attempt}): {err}"
                        _LOGGER.debug("Fireplace reconnect failed: %s", err)
                    else:
                        _LOGGER.warning("Fireplace stream back after %s tries", attempt)
                self._notify()
                if self._streamer is not None:
                    return
        finally:
            if self._reconnect_task is asyncio.current_task():
                self._reconnect_task = None

    @callback
    def _auto_off(self, _now: Any) -> None:
        self._cancel_auto_off = None
        _LOGGER.info("Fireplace auto-off after %s minutes", self.auto_off_minutes)
        self.hass.async_create_task(self.stop())
