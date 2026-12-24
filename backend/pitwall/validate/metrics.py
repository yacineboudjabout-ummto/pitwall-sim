"""Scores for probabilistic forecasts of finishing positions."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

F64 = NDArray[np.float64]


def brier(probability: F64, happened: F64) -> float:
    """Mean squared error of probabilities. 0 is perfect, lower is better."""
    return float(np.mean((probability - happened) ** 2))


def interval_hit(simulated: NDArray[np.int64], actual: int, level: float) -> float:
    """How far the central interval at `level` covers a whole-number outcome, from 0 to 1.

    Positions are whole numbers, so an outcome can straddle the edge of an interval. It then
    counts in part. With honest forecasts the average equals `level` exactly.
    """
    below = float((simulated < actual).mean())
    upto = float((simulated <= actual).mean())
    low, high = (1.0 - level) / 2.0, (1.0 + level) / 2.0
    if upto == below:
        return float(low <= below <= high)
    return max(0.0, min(upto, high) - max(below, low)) / (upto - below)


@dataclass(frozen=True)
class Mean:
    """An average over races with its standard error. Races, not cars, are independent."""

    value: float
    se: float
    races: int

    def __str__(self) -> str:
        return f"{self.value:.3f} ± {self.se:.3f}"


def mean_over_races(values: Sequence[float]) -> Mean:
    v = np.array([x for x in values if np.isfinite(x)], dtype=float)
    if not len(v):
        return Mean(float("nan"), float("nan"), 0)
    se = float(v.std(ddof=1) / np.sqrt(len(v))) if len(v) > 1 else float("nan")
    return Mean(float(v.mean()), se, len(v))
