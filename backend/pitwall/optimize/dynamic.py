"""Fastest plan for a car alone on the track, by dynamic programming.

State: lap, compound, tyre age, set of compounds used, and number of sets used. Costs are
averages over the tyre model's uncertainty. Traffic and Safety Cars are left to the simulator.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray

from pitwall.data.schema import DRY_COMPOUNDS
from pitwall.rules import EventRules
from pitwall.sim.setup import RaceSetup
from pitwall.sim.strategy import (
    COMPOUND_INDEX,
    COMPOUND_NAMES,
    MAX_STOPS,
    Compound,
    PlannedStop,
    Strategy,
)

F64 = NDArray[np.float64]
INFEASIBLE = np.inf
COST_DRAWS = 4000


@dataclass(frozen=True)
class CleanAirCosts:
    """Seconds against a new medium: `lap[compound, age]`, and the loss of one stop."""

    lap: F64
    stop: float

    @property
    def oldest(self) -> int:
        return int(self.lap.shape[1]) - 1

    def stint(self, compound: int, laps: int, start_age: int = 0) -> float:
        return float(self.lap[compound, start_age : start_age + laps].sum())

    def total(self, strategy: Strategy, laps: int) -> float:
        """Time of a whole plan, without what is the same for every plan."""
        ends = [0, *(s.lap for s in strategy.stops), laps]
        cost = self.stop * len(strategy.stops)
        age = strategy.start_age
        for compound, (begin, end) in zip(strategy.compounds, pairwise(ends), strict=True):
            cost += self.stint(COMPOUND_INDEX[compound], end - begin, age)
            age = 0
        return cost


def clean_air_costs(setup: RaceSetup, seed: int = 0) -> CleanAirCosts:
    models = setup.models
    draws = models.laptime.draws(
        setup.circuit,
        setup.season,
        COST_DRAWS,
        np.random.default_rng(seed),
        practice_wear=setup.practice_wear,
    )
    oldest = setup.laps + 40
    lap = np.stack(
        [
            draws.get(f"offset_{c}").mean() + setup.wear_factor * draws.wear(c, oldest).mean(axis=0)
            for c in DRY_COMPOUNDS
        ]
    )
    delay = models.pitloss.sample_delay(COST_DRAWS, np.random.default_rng(seed + 1)).mean()
    return CleanAirCosts(lap, models.pitloss.base(setup.circuit)[0] + float(delay))


@dataclass(frozen=True)
class DynamicPlan:
    strategy: Strategy
    cost: float


def solve(
    costs: CleanAirCosts,
    laps: int,
    rules: EventRules,
    *,
    stops: int | None = None,
    first_lap: int = 1,
    compound: Compound | None = None,
    age: int = 0,
    used: Sequence[Compound] = (),
    sets_used: int = 1,
) -> DynamicPlan:
    """The fastest legal plan from the start of `first_lap` to the flag.

    Without `compound` the starting tyre is free. `stops` fixes the number of stops still to
    make. `used` and `sets_used` describe the race so far, including the current set.
    """
    budget = MAX_STOPS if stops is None else stops
    longest = rules.max_laps_per_set or laps + age
    most = max(laps, age + laps - first_lap + 1) + 1
    if most > costs.oldest + 1:
        raise ValueError("The tyre costs do not reach that far.")
    ages = np.arange(most + 1)
    usable = ages[:-1] < longest

    # value[c, a, mask, k]: best time from here with k stops left to make at most (or exactly).
    need = rules.min_dry_compounds
    enough = np.array([bin(m).count("1") >= need for m in range(8)])
    shape = (3, most + 1, 8, budget + 1)
    value = np.full(shape, INFEASIBLE)
    for k in range(budget + 1):
        made = budget - k
        sets_ok = sets_used + made >= rules.min_tyre_sets
        if (stops is None or k == 0) and sets_ok:
            value[:, :, enough, k] = 0.0
    choices: list[NDArray[np.int8]] = []
    drive = np.where(usable, costs.lap[:, :most], INFEASIBLE)[:, :, None, None]
    for lap in range(laps, first_lap - 1, -1):
        stay = np.full(shape, INFEASIBLE)
        stay[:, :-1] = value[:, 1:]
        best = stay.copy()
        choice = np.full(shape, -1, dtype=np.int8)
        if lap < laps:
            for new in range(3):
                fresh = np.full((8, budget + 1), INFEASIBLE)
                for mask in range(8):
                    fresh[mask, 1:] = value[new, 0, mask | (1 << new), :-1]
                pit = np.broadcast_to(costs.stop + fresh, shape)
                better = pit < best
                best = np.where(better, pit, best)
                choice[better] = new
        value = np.full(shape, INFEASIBLE)
        value[:, :-1] = drive + best[:, :-1]
        choices.append(choice)
    choices.reverse()

    mask = 0
    for name in used:
        mask |= 1 << COMPOUND_INDEX[name]
    starts = range(3) if compound is None else (COMPOUND_INDEX[compound],)
    c = min(starts, key=lambda i: value[i, age, mask | (1 << i), budget])
    cost = float(value[c, age, mask | (1 << c), budget])
    if not np.isfinite(cost):
        raise ValueError("No legal plan exists for this race with that number of stops.")
    begin, k, tyre, old = c, budget, c, age
    mask |= 1 << c
    found = []
    for lap, choice in enumerate(choices, start=first_lap):
        new = int(choice[tyre, old, mask, k])
        if new >= 0:
            found.append(PlannedStop(lap=lap, compound=COMPOUND_NAMES[new]))
            mask |= 1 << new
            tyre, old, k = new, 0, k - 1
        else:
            old += 1
    return DynamicPlan(
        Strategy(start=COMPOUND_NAMES[begin], start_age=age, stops=tuple(found)), cost
    )
