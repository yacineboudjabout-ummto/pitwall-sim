"""Long runs in practice: how much slower the cars got per lap on one set of tyres."""

from collections import defaultdict
from datetime import datetime
from typing import Any

import numpy as np

from pitwall.data.schema import DRY_COMPOUNDS

Row = dict[str, Any]
# A run needs this many laps at pace to say anything about wear.
MIN_LAPS = 6
# Laps this much slower than the run's median were cool-down laps or traffic.
SLOW_LAP_S = 2.5
# Steeper runs are push laps followed by slow ones, not wear.
STEEPEST = 1.0


def long_runs(
    base: Row, session: str, ended: datetime, laps: list[Row], stints: list[Row]
) -> list[Row]:
    """One row per long run, from rows named the way OpenF1 names them."""
    times: dict[int, dict[int, float]] = defaultdict(dict)
    for lap in laps:
        if lap["lap_duration"] is not None:
            times[lap["driver_number"]][lap["lap_number"]] = lap["lap_duration"]
    found = []
    for stint in stints:
        start, end = stint["lap_start"], stint["lap_end"]
        if stint["compound"] not in DRY_COMPOUNDS or start is None or end is None:
            continue
        own = times[stint["driver_number"]]
        # The first and last lap of a run include the pit lane.
        numbers = np.array([n for n in range(start + 1, end) if n in own], dtype=float)
        if len(numbers) < MIN_LAPS:
            continue
        seconds = np.array([own[int(n)] for n in numbers])
        keep = seconds < np.median(seconds) + SLOW_LAP_S
        if keep.sum() < MIN_LAPS:
            continue
        x = numbers[keep] - numbers[keep].mean()
        weight = float(x @ x)
        slope = float(x @ seconds[keep]) / weight
        if abs(slope) >= STEEPEST:
            continue
        found.append(
            {
                **base,
                "session": session,
                "end_time": ended,
                "driver_number": stint["driver_number"],
                "compound": stint["compound"],
                "laps": int(keep.sum()),
                "seconds_per_lap": slope,
                "weight": weight,
            }
        )
    return found
