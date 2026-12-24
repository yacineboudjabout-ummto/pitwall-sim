"""Synthetic races with known parameters.

Nothing here is real. The race powers the offline demo and lets the tests check that a model
fit recovers the numbers a race was generated from. Every row has source "synthetic".
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from pitwall.data.control import Period, leader_lap_at, status_between
from pitwall.data.errors import RaceNotFoundError
from pitwall.data.schema import DRY_COMPOUNDS, RaceRef, RaceTables

START = datetime(2000, 1, 1, 13, tzinfo=UTC)


@dataclass(frozen=True)
class SyntheticTruth:
    """The parameters a synthetic race is generated from. Times are in seconds."""

    laps: int = 50
    drivers: int = 20
    base_pace: float = 90.0
    # Lap-time spread between the fastest and slowest driver.
    pace_spread: float = 1.6
    # Change per race lap from fuel burn and track evolution together.
    lap_trend: float = -0.05
    offsets: dict[str, float] = field(
        default_factory=lambda: {"SOFT": -0.6, "MEDIUM": 0.0, "HARD": 0.5}
    )
    # Time lost per lap of tyre age.
    degradation: dict[str, float] = field(
        default_factory=lambda: {"SOFT": 0.10, "MEDIUM": 0.06, "HARD": 0.035}
    )
    noise: float = 0.25
    pit_lane: float = 19.0
    stationary_median: float = 2.6
    # First lap and number of laps behind the Safety Car, or None.
    safety_car: tuple[int, int] | None = (24, 4)
    sc_pace_factor: float = 1.4


class SyntheticProvider:
    name = "synthetic"

    def __init__(self, truth: SyntheticTruth | None = None, seed: int = 1) -> None:
        self.truth = truth or SyntheticTruth()
        self.seed = seed

    def list_races(self, season: int) -> list[RaceRef]:
        del season
        return [self.ref]

    @property
    def ref(self) -> RaceRef:
        return RaceRef(
            race_id=f"synthetic-{self.seed}",
            season=START.year,
            circuit="synthetic-ring",
            name="Synthetic Grand Prix (not a real race)",
            country="Nowhere",
            start_time=START,
            end_time=START + timedelta(hours=2),
            round=1,
            is_sprint_weekend=False,
        )

    def load(self, ref: RaceRef) -> RaceTables:
        if ref.race_id != self.ref.race_id:
            raise RaceNotFoundError(
                f"No synthetic race {ref.race_id}.", "Use SyntheticProvider.ref."
            )
        return generate(self.truth, self.seed, self.ref)


def _plan(rng: np.random.Generator, laps: int) -> list[tuple[str, int, int]]:
    """Random one- or two-stop plan as (compound, first lap, last lap)."""
    count = int(rng.integers(2, 4))
    first, second = (str(c) for c in rng.choice(DRY_COMPOUNDS, size=2, replace=False))
    compounds = [first, second, str(rng.choice(DRY_COMPOUNDS))][:count]
    shares = np.arange(1, count) / count
    jitter = rng.integers(-laps // 10, laps // 10 + 1, size=count - 1)
    ends = [int(e) for e in np.round(shares * laps) + jitter]
    starts = [1, *(e + 1 for e in ends)]
    return list(zip(compounds, starts, [*ends, laps], strict=True))


def generate(truth: SyntheticTruth, seed: int, ref: RaceRef) -> RaceTables:
    rng = np.random.default_rng(seed)
    base = {"race_id": ref.race_id, "source": "synthetic"}
    numbers = list(range(1, truth.drivers + 1))
    pace = np.linspace(0.0, truth.pace_spread, truth.drivers)
    plans = [_plan(rng, truth.laps) for _ in numbers]
    sc_laps: set[int] = set()
    if truth.safety_car is not None:
        first, length = truth.safety_car
        sc_laps = set(range(first, first + length))

    clock = np.arange(truth.drivers) * 0.3  # grid stagger
    starts = np.empty((truth.laps, truth.drivers))
    durations = np.empty_like(starts)
    stops: list[dict[str, Any]] = []
    for lap in range(1, truth.laps + 1):
        starts[lap - 1] = clock
        for i, number in enumerate(numbers):
            stint = next(s for s, p in enumerate(plans[i]) if p[1] <= lap <= p[2])
            compound, begin, end = plans[i][stint]
            time = (
                truth.base_pace
                + pace[i]
                + truth.offsets[compound]
                + truth.degradation[compound] * (lap - begin)
                + truth.lap_trend * (lap - 1)
                + rng.normal(0.0, truth.noise)
            )
            if lap in sc_laps:
                time = truth.base_pace * truth.sc_pace_factor
            if lap == end and stint < len(plans[i]) - 1:
                still = truth.stationary_median * float(rng.lognormal(0.0, 0.15))
                lane = truth.pit_lane + still
                time += lane
                stops.append(
                    {
                        **base,
                        "driver_number": number,
                        "lap": lap,
                        "kind": "stop",
                        "lane_time_s": lane,
                        "stationary_time_s": still,
                        "time": clock[i] + time,
                    }
                )
            durations[lap - 1, i] = time
        clock = clock + durations[lap - 1]
        if lap in sc_laps:
            # The field queues up: gaps shrink to one second in running order.
            order = np.argsort(clock)
            queued = clock.copy()
            queued[order] = np.minimum(clock[order], clock[order[0]] + np.arange(len(order)))
            durations[lap - 1] += queued - clock
            clock = queued

    def when(seconds: float) -> datetime:
        return ref.start_time + timedelta(seconds=float(seconds))

    leader = pd.Series(
        pd.to_datetime([when(s) for s in starts.min(axis=1)], utc=True),
        index=range(1, truth.laps + 1),
    )
    periods = []
    if sc_laps:
        begin_s = starts[min(sc_laps) - 1].min()
        end_s = (starts + durations)[max(sc_laps) - 1].min()
        periods = [Period("sc", when(begin_s), when(end_s))]
    for stop in stops:
        left = when(stop["time"])
        visit = timedelta(seconds=stop["lane_time_s"])
        stop["track_status"] = status_between(periods, left - visit, left)
        stop["time"] = left

    in_laps = {(s["driver_number"], s["lap"]) for s in stops}
    crossing = (starts + durations).argsort(axis=1).argsort(axis=1) + 1
    laps = [
        {
            **base,
            "driver_number": number,
            "lap": lap,
            "lap_time_s": durations[lap - 1, i],
            "start_time": when(starts[lap - 1, i]),
            "position": int(crossing[lap - 1, i]),
            "is_in_lap": (number, lap) in in_laps,
            "is_out_lap": (number, lap - 1) in in_laps,
            "track_status": "sc" if lap in sc_laps else "green",
        }
        for lap in range(1, truth.laps + 1)
        for i, number in enumerate(numbers)
    ]
    final = crossing[-1]
    race = {
        **base,
        "season": ref.season,
        "round": ref.round,
        "name": ref.name,
        "circuit": ref.circuit,
        "country": ref.country,
        "start_time": ref.start_time,
        "laps_completed": truth.laps,
        "is_sprint_weekend": ref.is_sprint_weekend,
        "is_synthetic": True,
    }
    return RaceTables.build(
        {
            "races": [race],
            "drivers": [
                {
                    **base,
                    "driver_number": n,
                    "code": f"S{n:02}",
                    "full_name": f"Synthetic Driver {n}",
                    "team": f"Synthetic Team {(n + 1) // 2}",
                    "team_colour": None,
                }
                for n in numbers
            ],
            "laps": laps,
            "stints": [
                {
                    **base,
                    "driver_number": number,
                    "stint": s,
                    "lap_start": begin,
                    "lap_end": end,
                    "compound": compound,
                    "tyre_age_at_start": 0,
                }
                for number, plan in zip(numbers, plans, strict=True)
                for s, (compound, begin, end) in enumerate(plan, start=1)
            ],
            "pit_stops": stops,
            "track_status": [
                {
                    **base,
                    "status": p.status,
                    "start_time": p.start,
                    "end_time": p.end,
                    "lap_start": leader_lap_at(leader, p.start),
                    # The period ends as the leader starts the next lap.
                    "lap_end": max(sc_laps),
                }
                for p in periods
            ],
            "weather": [
                {
                    **base,
                    "time": when(minute * 60),
                    "air_temp_c": 25.0,
                    "track_temp_c": 35.0,
                    "humidity_pct": 50.0,
                    "pressure_hpa": 1010.0,
                    "is_raining": False,
                    "wind_speed_ms": 1.0,
                    "wind_direction_deg": 0.0,
                }
                for minute in range(0, 90, 5)
            ],
            "race_control": [
                {
                    **base,
                    "time": ref.start_time,
                    "category": "SessionStatus",
                    "message": "SESSION STARTED",
                }
            ],
            "results": [
                {
                    **base,
                    "driver_number": number,
                    "position": int(final[i]),
                    "grid": number,
                    "laps": truth.laps,
                    "status": "finished",
                    "race_time_s": float(clock[i]),
                    "points": 0.0,
                }
                for i, number in enumerate(numbers)
            ],
        },
        notes=("synthetic race, not real data",),
    )
