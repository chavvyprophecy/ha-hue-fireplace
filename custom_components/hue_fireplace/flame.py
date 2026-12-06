"""Flame animation.

Ported from hue-fireplace by Thijs Putman
(https://github.com/thijsputman/hue-fireplace, BSD-3-Clause), which draws on
https://cpldcpu.wordpress.com/2016/01/05/reverse-engineering-a-real-candle/
Changes: one independent flame per light, adjustable colour, brightness and
crackle. At crackle 50 the flicker matches the original exactly.
"""

from __future__ import annotations

import math
import random

DEFAULT_COLOUR = (254, 158, 82)

# The flame tops out at this level (as a fraction of full) when crackle is 0
PEAK = 0.44


def base_colour(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    """Scale a picked colour up to full strength; brightness is applied separately."""
    top = max(rgb)
    if top <= 0:
        return DEFAULT_COLOUR
    return tuple(254 * c / top for c in rgb)  # type: ignore[return-value]


class Flame:
    """One flickering flame. Call step() 50 times per second of animation."""

    def __init__(self, phase_offset: int = 0) -> None:
        """Start the flame at the given point in its cycle."""
        self.frame = phase_offset
        self.wind = random.random()
        self.colour: tuple[int, int, int] = (0, 0, 0)

    def step(
        self,
        brightness: float = 1.0,
        crackle: float = 0.5,
        base: tuple[float, float, float] = DEFAULT_COLOUR,
    ) -> tuple[int, int, int]:
        """Advance one 20 ms frame and return 8-bit RGB.

        brightness: 0 to 1 (1 = typical flare-ups reach the light's maximum)
        crackle: 0 to 1 (0 = steady glow, 0.5 = original, 1 = wild)
        base: the fire's colour at full strength
        """
        # A new gust of "wind" every full sine cycle (120 frames = 2.4 s)
        if self.frame % 120 == 0:
            self.wind = random.random()
        # The colour itself changes 12.5 times per second, as in the original
        if self.frame % 4 == 0:
            angle = (math.pi * 2 / 120) * self.frame
            amplitude = 0.5 * math.sin(angle) + 0.5
            flare = 0.32 * crackle          # how far above the embers it can flare
            floor = PEAK - flare            # the embers
            jitter_low = 1 - 0.7 * crackle  # how hard the fast flicker can dip
            jitter = jitter_low + random.random() * (1 - jitter_low)
            y = floor + amplitude * jitter * flare * (0.75 * self.wind + 0.25)
            # Scale so a typical flare-up (average wind, top of the sine) hits
            # the brightness setting; stronger gusts clip at full, like a flare
            typical = floor + flare * 0.625
            level = min(1.0, y * brightness / typical)
            self.colour = tuple(round(level * c) for c in base)  # type: ignore[assignment]
        self.frame += 1
        return self.colour
