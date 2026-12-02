"""Calculate cover positions from travel times.

The time-based tracking approach is based on the Becker component's calculator:
https://github.com/RainerStaude/hass-becker-component-plus-pybecker
"""

from __future__ import annotations

import time


class TravelCalculator:
    """Track a cover position while it is moving."""

    def __init__(self, travel_time_down: float, travel_time_up: float) -> None:
        """Initialize the calculator with travel times in seconds."""
        self.travel_time_down = travel_time_down
        self.travel_time_up = travel_time_up
        self._position: int | None = None
        self._target_position: int | None = None
        self._started_at: float | None = None
        self._travel_time = 0.0
        self._moving = False
        self._is_opening = False

    def update_position(self, position: int) -> None:
        """Set a confirmed position, for example from device feedback."""
        self._position = max(0, min(100, position))
        self._target_position = self._position
        self._started_at = None
        self._moving = False

    def start_travel(
        self, target_position: int, *, is_opening: bool
    ) -> None:
        """Start tracking movement to a target position."""
        target_position = max(0, min(100, target_position))
        current_position = self.current_position()
        if current_position == target_position:
            self.update_position(target_position)
            return

        self._position = current_position
        self._target_position = target_position
        self._started_at = time.monotonic()
        self._travel_time = (
            self.travel_time_up if is_opening else self.travel_time_down
        ) * (
            abs(target_position - current_position) / 100
            if current_position is not None
            else 1
        )
        self._moving = True
        self._is_opening = is_opening

    def stop(self) -> None:
        """Stop tracking at the current estimated position."""
        position = self.current_position()
        self._position = position
        self._target_position = position
        self._started_at = None
        self._moving = False

    def current_position(self) -> int | None:
        """Return the estimated position, or ``None`` if not yet known."""
        if not self._moving or self._started_at is None:
            return self._position

        elapsed = time.monotonic() - self._started_at
        if elapsed >= self._travel_time:
            self._position = self._target_position
            self._moving = False
            return self._position

        if self._position is None or self._target_position is None:
            return None

        progress = elapsed / self._travel_time
        return round(
            self._position + (self._target_position - self._position) * progress
        )

    def is_opening(self) -> bool:
        """Return whether the cover is currently opening."""
        return self.is_traveling() and self._is_opening

    def is_closing(self) -> bool:
        """Return whether the cover is currently closing."""
        return self.is_traveling() and not self._is_opening

    def is_traveling(self) -> bool:
        """Return whether the target position has not yet been reached."""
        return (
            self._moving
            and self._target_position is not None
            and self.current_position() != self._target_position
        )
