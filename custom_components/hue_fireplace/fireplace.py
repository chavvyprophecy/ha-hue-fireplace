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
from .const import FRAME_RATE, WATCHDOG_SECONDS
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

        self.is_on = False
        self.last_error: str | None = None
        self._session = async_get_clientsession(hass, verify_ssl=False)
        self._api = HueEntertainmentAPI(host, app_key)
        self._streamer: HueDtlsStreamer | None = None
        self._lights: list[str] = []
        self._frame_task: asyncio.Task[None] | None = None
        self._watchdog_task: asyncio.Task[None] | None = None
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

    async def start(self) -> None:
        """Light the fire."""
        async with self._lock:
            if self.is_on:
                return
            await self._start_locked()
        self._notify()

    async def stop(self) -> None:
        """Put the fire out."""
        async with self._lock:
            await self._stop_locked(taken_over=False)
        self._notify()

    async def shutdown(self) -> None:
        """Stop and release resources (integration unload)."""
        await self.stop()
        await self._api.close()

    # ---- internals ----

    async def _start_locked(self) -> None:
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
        await asyncio.gather(
            *(bridge.set_light(self._session, self.host, self.app_key, lid, True) for lid in self._lights),
            return_exceptions=True,
        )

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
        self.is_on = True
        self.last_error = None
        self._frame_task = self.hass.async_create_background_task(
            self._frame_loop(streamer, channels), "hue_fireplace frames"
        )
        self._watchdog_task = self.hass.async_create_background_task(
            self._watchdog(streamer), "hue_fireplace watchdog"
        )
        if self.auto_off_minutes > 0:
            self._cancel_auto_off = async_call_later(
                self.hass, self.auto_off_minutes * 60, self._auto_off
            )
        _LOGGER.info("Fireplace on")

    async def _stop_locked(self, *, taken_over: bool) -> None:
        if not self.is_on:
            return
        self.is_on = False
        if self._cancel_auto_off:
            self._cancel_auto_off()
            self._cancel_auto_off = None
        current = asyncio.current_task()
        for task in (self._frame_task, self._watchdog_task):
            if task and task is not current:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
        self._frame_task = self._watchdog_task = None

        streamer, self._streamer = self._streamer, None
        if streamer:
            await self.hass.async_add_executor_job(streamer.disconnect)

        # If another app took the stream over, leave the bridge and the lights alone
        if not taken_over:
            await self._api.stop_entertainment(self.area_id)
            if self.turn_off_when_stopped:
                await asyncio.gather(
                    *(bridge.set_light(self._session, self.host, self.app_key, lid, False) for lid in self._lights),
                    return_exceptions=True,
                )
        _LOGGER.info("Fireplace off")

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
                await self._stopped_on_its_own(
                    streamer, f"Sending to the bridge failed: {err}", taken_over=False
                )
                return
            next_tick += interval
            await asyncio.sleep(max(0, next_tick - loop.time()))

    async def _watchdog(self, streamer: HueDtlsStreamer) -> None:
        """Notice when the stream dies or another app takes the bridge over."""
        baseline: str | None = None
        while True:
            await asyncio.sleep(WATCHDOG_SECONDS)
            reason = None
            if not streamer.is_connected:
                reason = "The connection to the bridge dropped."
            else:
                try:
                    area = await bridge.get_area(self._session, self.host, self.app_key, self.area_id)
                except Exception:  # bridge briefly unreachable; check again next time
                    continue
                if area is None:
                    reason = "The entertainment area was deleted."
                else:
                    status, rid = bridge.area_status(area)
                    if baseline is None:
                        baseline = rid
                    if status != "active" or rid != baseline:
                        reason = "Another app (such as a Hue Sync Box) took over the stream."
            if reason:
                await self._stopped_on_its_own(streamer, reason, taken_over=True)
                return

    async def _stopped_on_its_own(self, streamer: HueDtlsStreamer, reason: str, *, taken_over: bool) -> None:
        """Put the fire out from inside a background task and record why."""
        _LOGGER.warning("Fireplace stopped: %s", reason)
        self.last_error = reason
        async with self._lock:
            # The fire may already have been stopped, or restarted with a new stream
            if self._streamer is streamer:
                try:
                    await self._stop_locked(taken_over=taken_over)
                except Exception:
                    _LOGGER.warning("Could not tidy up after the fire stopped", exc_info=True)
        self._notify()

    @callback
    def _auto_off(self, _now: Any) -> None:
        self._cancel_auto_off = None
        _LOGGER.info("Fireplace auto-off after %s minutes", self.auto_off_minutes)
        self.hass.async_create_task(self.stop())
