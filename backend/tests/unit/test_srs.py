from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.services.srs import (
    INTERVAL_BOUNDS_SECONDS,
    apply_srs_rating,
    format_interval_seconds,
    initial_srs_state,
    is_due,
    roll_interval_seconds,
    roll_schedule_options,
)


def test_initial_srs_state_is_immediately_due() -> None:
    now = datetime(2027, 1, 1, 12, 0, tzinfo=UTC)
    srs = initial_srs_state(now)
    assert srs["next_due_at"] == now
    assert srs["last_rating"] is None
    assert srs["times_practiced"] == 0
    assert srs["last_practiced_at"] is None
    assert srs["last_interval_seconds"] is None
    assert srs["is_practiced"] is False
    assert is_due(srs["next_due_at"], now) is True


@pytest.mark.parametrize(
    ("rating", "low", "high", "expected_requeue"),
    [
        ("again", 30, 60, True),
        ("hard", 300, 600, True),
        ("medium", 43_200, 86_400, False),
        ("easy", 259_200, 432_000, False),
    ],
)
def test_randomized_bounds_and_requeue_rules(rating, low, high, expected_requeue) -> None:
    now = datetime(2027, 1, 1, 9, 0, tzinfo=UTC)
    rolled = set()
    for _ in range(40):
        secs = roll_interval_seconds(rating)
        assert low <= secs <= high
        rolled.add(secs)

        res = apply_srs_rating(
            {"last_rating": None, "times_practiced": 2},
            rating,
            now=now,
            preset_interval_seconds=secs,
        )
        assert res.interval_seconds == secs
        assert res.next_due_at == now + timedelta(seconds=secs)
        assert res.should_requeue is expected_requeue
        assert res.times_practiced == 3
        assert res.is_practiced is True
    # Confirm randomization varies across repeated draws
    assert len(rolled) > 5


def test_roll_schedule_options_shape_and_bounds() -> None:
    opts = roll_schedule_options()
    assert set(opts.keys()) == {"again", "hard", "medium", "easy"}
    for rating, (low, high) in INTERVAL_BOUNDS_SECONDS.items():
        assert low <= opts[rating]["seconds"] <= high
        assert opts[rating]["label"] == format_interval_seconds(opts[rating]["seconds"])


def test_apply_srs_rating_ignores_out_of_bounds_preset() -> None:
    now = datetime(2027, 1, 1, 9, 0, tzinfo=UTC)
    res = apply_srs_rating(initial_srs_state(now), "again", now=now, preset_interval_seconds=99999)
    assert 30 <= res.interval_seconds <= 60


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (42, "42s"),
        (300, "5m"),
        (435, "7m 15s"),
        (43_200, "12h"),
        (66_600, "18h 30m"),
        (259_200, "3d"),
        (352_800, "4d 2h"),
    ],
)
def test_format_interval_seconds(seconds: int, expected: str) -> None:
    assert format_interval_seconds(seconds) == expected


def test_invalid_rating_raises() -> None:
    with pytest.raises(ValueError, match="Unsupported rating"):
        roll_interval_seconds("super_easy")  # type: ignore[arg-type]


def test_is_due_handles_naive_timestamps() -> None:
    now = datetime(2027, 1, 1, 12, 0, tzinfo=UTC)
    assert is_due(datetime(2027, 1, 1, 11, 59), now) is True
    assert is_due(datetime(2027, 1, 1, 12, 1), now) is False
    assert is_due(None, now) is True
