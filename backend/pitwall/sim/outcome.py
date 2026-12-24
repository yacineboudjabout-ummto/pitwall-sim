"""Summaries of simulated races: distributions first, averages second."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from pitwall.rules import EventRules
from pitwall.sim.engine import SimulationResult

F64 = NDArray[np.float64]


@dataclass(frozen=True)
class Estimate:
    value: float
    # Monte Carlo standard error: how much the value would move with other random numbers.
    se: float


@dataclass(frozen=True)
class Outcome:
    simulations: int
    # Share of simulations per finishing position, first entry for position 1.
    positions: tuple[float, ...]
    position: Estimate
    position_p10: int
    position_p50: int
    position_p90: int
    points: Estimate
    win: Estimate
    podium: Estimate
    in_points: Estimate
    retired: float
    # Race time in seconds over the finishes, and its percentiles.
    time: Estimate
    time_p10: float
    time_p50: float
    time_p90: float


def estimate(values: F64) -> Estimate:
    n = len(values)
    if n < 2:
        return Estimate(float(values.mean()) if n else float("nan"), float("nan"))
    return Estimate(float(values.mean()), float(values.std(ddof=1) / np.sqrt(n)))


def points_of(position: NDArray[np.int64], time: F64, rules: EventRules) -> F64:
    """Points per simulation. Retired cars score nothing. Fastest-lap points are left out."""
    table = np.zeros(max(int(position.max()), len(rules.points)) + 1)
    table[1 : len(rules.points) + 1] = rules.points
    return np.where(np.isnan(time), 0.0, table[position])


def summarise(result: SimulationResult, car: int, rules: EventRules) -> Outcome:
    position, time = result.position[car], result.time[car]
    finished = ~np.isnan(time)
    ran = time[finished]
    cars = result.position.shape[0]
    low, middle, high = np.percentile(position, [10, 50, 90], method="nearest")
    times = np.percentile(ran, [10, 50, 90]) if len(ran) else np.full(3, np.nan)
    scoring = (position <= len(rules.points)) & finished
    return Outcome(
        simulations=result.simulations,
        positions=tuple((np.bincount(position, minlength=cars + 1)[1:] / len(position)).tolist()),
        position=estimate(position.astype(float)),
        position_p10=int(low),
        position_p50=int(middle),
        position_p90=int(high),
        points=estimate(points_of(position, time, rules)),
        win=estimate(((position == 1) & finished).astype(float)),
        podium=estimate(((position <= 3) & finished).astype(float)),
        in_points=estimate(scoring.astype(float)),
        retired=float(1.0 - finished.mean()),
        time=estimate(ran),
        time_p10=float(times[0]),
        time_p50=float(times[1]),
        time_p90=float(times[2]),
    )
