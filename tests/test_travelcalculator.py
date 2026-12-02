"""Tests for time-based cover position tracking."""

from custom_components.becker_centralcontrol_has.travelcalculator import (
    TravelCalculator,
)


def test_position_is_interpolated_using_direction_travel_time(monkeypatch) -> None:
    """Estimate the position proportionally and use the opening duration."""
    now = [100.0]
    monkeypatch.setattr(
        "custom_components.becker_centralcontrol_has.travelcalculator.time.monotonic",
        lambda: now[0],
    )
    calculator = TravelCalculator(travel_time_down=30, travel_time_up=20)
    calculator.update_position(0)
    calculator.start_travel(100, is_opening=True)

    now[0] += 10
    assert calculator.current_position() == 50
    assert calculator.is_opening()
    assert not calculator.is_closing()

    now[0] += 10
    assert calculator.current_position() == 100
    assert not calculator.is_traveling()


def test_stop_freezes_the_estimated_position(monkeypatch) -> None:
    """Stopping keeps the current estimate as the next movement baseline."""
    now = [100.0]
    monkeypatch.setattr(
        "custom_components.becker_centralcontrol_has.travelcalculator.time.monotonic",
        lambda: now[0],
    )
    calculator = TravelCalculator(travel_time_down=20, travel_time_up=20)
    calculator.update_position(100)
    calculator.start_travel(0, is_opening=False)

    now[0] += 5
    calculator.stop()
    assert calculator.current_position() == 75
    assert not calculator.is_traveling()


def test_unknown_position_stays_unknown_until_full_travel_completes(
    monkeypatch,
) -> None:
    """Avoid claiming an estimated intermediate position without a baseline."""
    now = [100.0]
    monkeypatch.setattr(
        "custom_components.becker_centralcontrol_has.travelcalculator.time.monotonic",
        lambda: now[0],
    )
    calculator = TravelCalculator(travel_time_down=10, travel_time_up=10)
    calculator.start_travel(100, is_opening=True)

    now[0] += 5
    assert calculator.current_position() is None

    now[0] += 5
    assert calculator.current_position() == 100
