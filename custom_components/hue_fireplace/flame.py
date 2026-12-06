"""Flame animation.

Ported from hue-fireplace by Thijs Putman
(https://github.com/thijsputman/hue-fireplace, BSD-3-Clause), which draws on
https://cpldcpu.wordpress.com/2016/01/05/reverse-engineering-a-real-candle/
Changes: one independent flame per light, adjustable brightness.
"""

from __future__ import annotations

import math
import random

BASE_COLOUR = (254, 158, 82)


class Flame:
    """One flickering flame. Call step() 50 times per second of animation."""

    def __init__(self, phase_offset: int = 0) -> None:
        """Start the flame at the given point in its cycle."""
        self.frame = phase_offset
        self.wind = random.random()
        self.colour: tuple[int, int, int] = (0, 0, 0)

    def step(self, brightness: float = 1.0) -> tuple[int, int, int]:
        """Advance one 20 ms frame and return 8-bit RGB."""
        # A new gust of "wind" every full sine cycle (120 frames = 2.4 s)
        if self.frame % 120 == 0:
            self.wind = random.random()
        # The colour itself changes 12.5 times per second, as in the original
        if self.frame % 4 == 0:
            angle = (math.pi * 2 / 120) * self.frame
            amplitude = 0.5 * math.sin(angle) + 0.5
            jitter = 0.65 + random.random() * 0.35
            y = 0.28 + amplitude * jitter * 0.16 * (0.75 * self.wind + 0.25)
            # Cap the overall level, not each colour, so high brightness stays orange
            level = min(1.0, y * brightness)
            self.colour = tuple(round(level * c) for c in BASE_COLOUR)  # type: ignore[assignment]
        self.frame += 1
        return self.colour
