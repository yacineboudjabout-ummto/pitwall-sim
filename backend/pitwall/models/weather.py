"""Track condition as a three-state Markov chain. Experimental: few races are wet."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from pitwall.data.schema import RaceTables
from pitwall.models.clean import annotate

Array = NDArray[np.float64]
CONDITIONS = ("dry", "intermediate", "wet")
# Pseudo-laps per row, mostly on staying in the same condition.
PRIOR = np.array([[9.8, 0.19, 0.01], [0.5, 9.0, 0.5], [0.05, 0.95, 9.0]])


@dataclass(frozen=True)
class WeatherModel:
    transitions: Array
    # Laps observed in each condition. Small numbers mean the prior dominates.
    laps_seen: Array
    wet_race_share: float


def conditions(race: RaceTables) -> NDArray[np.int64]:
    """Condition of each lap, judged by the tyre most cars are on."""
    laps = annotate(race)
    code = laps["compound"].map({"INTERMEDIATE": 1, "WET": 2}).fillna(0).astype(int)
    return np.asarray(
        code.groupby(laps["lap"]).agg(lambda c: int(c.mode().iloc[0])), dtype=np.int64
    )


def fit_weather(races: Sequence[RaceTables]) -> WeatherModel:
    counts = np.zeros((3, 3))
    wet = 0
    for race in races:
        state = conditions(race)
        np.add.at(counts, (state[:-1], state[1:]), 1.0)
        wet += bool((state > 0).any())
    total = counts + PRIOR
    return WeatherModel(
        transitions=total / total.sum(axis=1, keepdims=True),
        laps_seen=counts.sum(axis=1),
        wet_race_share=wet / len(races),
    )
