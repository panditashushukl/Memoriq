"""Uniformly randomized ('fuzzed') spaced-repetition scheduling rules.

Exact bounds per rating:
- Again:  30 seconds to 1 minute   (30 .. 60 s)      -> stays in active session loop
- Hard:   5 minutes to 10 minutes  (300 .. 600 s)    -> stays in active session loop
- Medium: 12 hours to 1 day        (43,200 .. 86,400 s)
- Easy:   3 days to 5 days         (259,200 .. 432,000 s)
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from app.core.security import ensure_utc, utc_now
from app.schemas.common import SrsRating

INTERVAL_BOUNDS_SECONDS: dict[SrsRating, tuple[int, int]] = {
    "again": (30, 60),
    "hard": (300, 600),
    "medium": (43_200, 86_400),
    "easy": (259_200, 432_000),
}

RATING_ORDER: tuple[SrsRating, ...] = ("again", "hard", "medium", "easy")


@dataclass(frozen=True)
class SrsComputation:
    next_due_at: datetime
    last_rating: SrsRating
    times_practiced: int
    last_practiced_at: datetime
    is_practiced: bool
    interval_seconds: int
    should_requeue: bool


def initial_srs_state(now: datetime | None = None) -> dict[str, Any]:
    ts = ensure_utc(now) or utc_now()
    return {
        "next_due_at": ts,
        "last_rating": None,
        "times_practiced": 0,
        "last_practiced_at": None,
        "last_interval_seconds": None,
        "is_practiced": False,
    }


def format_interval_seconds(seconds: int) -> str:
    """Format an exact duration in seconds into a crisp human-readable label.

    Examples:
      42      -> "42s"
      435     -> "7m 15s"
      300     -> "5m"
      66600   -> "18h 30m"
      352800  -> "4d 2h"
    """
    total = max(0, int(seconds))
    if total < 60:
        return f"{total}s"
    if total < 3600:
        mins, secs = divmod(total, 60)
        return f"{mins}m" if secs == 0 else f"{mins}m {secs}s"
    if total < 86_400:
        hrs, rem = divmod(total, 3600)
        mins = rem // 60
        return f"{hrs}h" if mins == 0 else f"{hrs}h {mins}m"
    days, rem = divmod(total, 86_400)
    hrs = rem // 3600
    return f"{days}d" if hrs == 0 else f"{days}d {hrs}h"


def _rand_inclusive(low: int, high: int) -> int:
    """Return a uniformly distributed random integer in [low, high] using CSPRNG."""
    return low + secrets.randbelow(high - low + 1)


def roll_interval_seconds(rating: SrsRating) -> int:
    """Roll a single uniformly randomized interval within the rating's exact bounds."""
    bounds = INTERVAL_BOUNDS_SECONDS.get(rating)
    if bounds is None:
        raise ValueError(f"Unsupported rating: {rating!r}")
    return _rand_inclusive(bounds[0], bounds[1])


def roll_schedule_options() -> dict[str, dict[str, Any]]:
    """Roll server-authoritative randomized schedule options for all 4 SRS ratings."""
    options: dict[str, dict[str, Any]] = {}
    for rating in RATING_ORDER:
        secs = roll_interval_seconds(rating)
        options[rating] = {
            "seconds": secs,
            "label": format_interval_seconds(secs),
        }
    return options


def apply_srs_rating(
    current_srs: dict[str, Any] | None,
    rating: SrsRating,
    now: datetime | None = None,
    *,
    preset_interval_seconds: int | None = None,
) -> SrsComputation:
    """Apply an SRS rating using a server-precalculated interval (validated within bounds)."""
    low, high = INTERVAL_BOUNDS_SECONDS.get(rating, (0, -1))
    if high < low:
        raise ValueError(f"Unsupported rating: {rating!r}")

    if preset_interval_seconds is not None and low <= int(preset_interval_seconds) <= high:
        interval_seconds = int(preset_interval_seconds)
    else:
        interval_seconds = roll_interval_seconds(rating)

    ts = ensure_utc(now) or utc_now()
    srs = current_srs or {}
    prev_times = int(srs.get("times_practiced", 0))
    next_due = ts + timedelta(seconds=interval_seconds)
    should_requeue = rating in ("again", "hard")

    return SrsComputation(
        next_due_at=next_due,
        last_rating=rating,
        times_practiced=prev_times + 1,
        last_practiced_at=ts,
        is_practiced=True,
        interval_seconds=interval_seconds,
        should_requeue=should_requeue,
    )


def is_due(next_due_at: datetime | None, now: datetime | None = None) -> bool:
    if next_due_at is None:
        return True
    ts = ensure_utc(now) or utc_now()
    due_ts = ensure_utc(next_due_at)
    assert due_ts is not None
    return due_ts <= ts
