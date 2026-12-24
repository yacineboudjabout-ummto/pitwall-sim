"""Rank strategies in the full simulator, and say when the difference is just noise."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from pitwall.rules import EventRules
from pitwall.sim.engine import SimulationResult, Simulator
from pitwall.sim.luck import BLOCK
from pitwall.sim.outcome import Outcome, points_of, summarise
from pitwall.sim.strategy import Strategy, stint_lengths

F64 = NDArray[np.float64]
ObjectiveName = Literal["time", "position", "points", "podium"]
# Share of worst races that the risk-adjusted part of an objective looks at.
TAIL = 0.2
# Two-sided 95%.
Z = 1.96
FINALISTS = 4
# Paired differences settle to about 0.01 positions within these simulations.
FINAL_BLOCKS = 4
# Each round keeps one plan in this many, and doubles the simulations.
KEEP_ONE_IN = 3
# Losses below this do not matter in practice, in the unit of each objective.
TOLERANCE: dict[str, float] = {"time": 1.0, "position": 0.1, "points": 0.2, "podium": 0.01}


@dataclass(frozen=True)
class Objective:
    """What to minimise. `risk_aversion` moves from the average race (0) to the worst fifth (1)."""

    name: ObjectiveName = "position"
    risk_aversion: float = 0.0

    def __post_init__(self) -> None:
        if self.name not in TOLERANCE:
            raise ValueError(f"Unknown objective {self.name!r}. Choose from {list(TOLERANCE)}.")
        if not 0.0 <= self.risk_aversion <= 1.0:
            raise ValueError("Risk aversion lies between 0 and 1.")

    def loss(self, result: SimulationResult, car: int, rules: EventRules) -> F64:
        """Loss per simulation, lower is better. NaN where a time objective has no time."""
        position, time = result.position[car], result.time[car]
        if self.name == "time":
            return np.asarray(time, dtype=np.float64)
        if self.name == "position":
            return np.asarray(position, dtype=np.float64)
        if self.name == "points":
            return np.asarray(-points_of(position, time, rules))
        return np.asarray(-((position <= 3) & ~np.isnan(time)).astype(float))

    def adjust(self, loss: F64) -> F64:
        """Per-simulation values whose mean is the blend of the mean and the CVaR."""
        w = self.risk_aversion
        if w == 0.0:
            return loss
        threshold = np.nanquantile(loss, 1.0 - TAIL)
        tail = threshold + np.maximum(0.0, loss - threshold) / TAIL
        return np.asarray((1.0 - w) * loss + w * np.where(np.isnan(loss), np.nan, tail))


@dataclass(frozen=True)
class Ranked:
    strategy: Strategy
    outcome: Outcome
    # Objective value, and the paired difference to the best with its standard error.
    loss: float
    behind: float
    behind_se: float
    # Difference that matters in practice, in the unit of the objective.
    tolerance: float

    @property
    def tied(self) -> bool:
        """Whether the difference to the best could be too small to matter.

        Common random numbers can resolve a twentieth of a position. That is measurable, but no
        reason to prefer a plan, and far below what the models themselves are sure of.
        """
        return self.behind - Z * self.behind_se <= self.tolerance


@dataclass(frozen=True)
class Ranking:
    objective: Objective
    # Best first. All were compared on the same simulations.
    ranked: tuple[Ranked, ...]
    simulated: int
    dropped: int

    @property
    def best(self) -> Ranked:
        return self.ranked[0]

    @property
    def too_close(self) -> bool:
        return len(self.ranked) > 1 and self.ranked[1].tied


Progress = Callable[[float], None]


def rank_strategies(
    simulator: Simulator,
    car: int,
    options: Sequence[Strategy],
    field: Sequence[Strategy],
    objective: Objective | None = None,
    progress: Progress | None = None,
) -> Ranking:
    """Successive halving, then a final on fresh simulations.

    Every round doubles the simulations and drops the worst plans, so close contenders get most
    of the effort. The final uses new random numbers: judging the winner on the simulations that
    picked it would flatter it.
    """
    if not options:
        raise ValueError("No strategies to rank.")
    objective = objective or Objective()
    rules = simulator.setup.rules

    def run(plan: Strategy, blocks: int, first_block: int) -> SimulationResult:
        plans = [*field[:car], plan, *field[car + 1 :]]
        return simulator.run(plans, blocks * BLOCK, first_block)

    alive = list(options)
    losses: dict[Strategy, list[F64]] = {o: [] for o in alive}
    used, blocks, runs = 0, 1, 0
    expected = _expected_runs(len(alive))
    while len(alive) > FINALISTS:
        for option in alive:
            losses[option].append(objective.loss(run(option, blocks, used), car, rules))
            runs += blocks
            if progress:
                progress(min(0.99, runs / expected))
        used += blocks
        means = {o: float(np.nanmean(objective.adjust(np.concatenate(losses[o])))) for o in alive}
        alive = sorted(alive, key=means.__getitem__)[: _survivors(len(alive))]
        blocks *= 2

    final = {}
    for option in alive:
        final[option] = run(option, FINAL_BLOCKS, used)
        runs += FINAL_BLOCKS
        if progress:
            progress(min(0.99, runs / expected))
    adjusted = {o: objective.adjust(objective.loss(r, car, rules)) for o, r in final.items()}
    order = sorted(alive, key=lambda o: float(np.nanmean(adjusted[o])))
    tolerance = TOLERANCE[objective.name]
    ranked = [_against(o, order[0], final[o], adjusted, car, rules, tolerance) for o in order]
    if progress:
        progress(1.0)
    return Ranking(objective, tuple(ranked), runs * BLOCK, len(options) - len(ranked))


def _survivors(options: int) -> int:
    return max(FINALISTS, -(-options // KEEP_ONE_IN))


def _expected_runs(options: int) -> int:
    runs, blocks = 0, 1
    while options > FINALISTS:
        runs += options * blocks
        options, blocks = _survivors(options), blocks * 2
    return runs + options * FINAL_BLOCKS


def _against(
    option: Strategy,
    best: Strategy,
    result: SimulationResult,
    adjusted: dict[Strategy, F64],
    car: int,
    rules: EventRules,
    tolerance: float,
) -> Ranked:
    difference = adjusted[option] - adjusted[best]
    difference = difference[~np.isnan(difference)]
    se = float(difference.std(ddof=1) / np.sqrt(len(difference)))
    return Ranked(
        strategy=option,
        outcome=summarise(result, car, rules),
        loss=float(np.nanmean(adjusted[option])),
        behind=float(difference.mean()),
        behind_se=se,
        tolerance=tolerance,
    )


@dataclass(frozen=True)
class PitWindow:
    """Laps for one stop that cost at most the tolerance more than the best lap."""

    stop: int
    laps: tuple[int, ...]
    best_lap: int
    # Expected extra loss per lap that was tried.
    losses: dict[int, float]
    tolerance: float


def pit_windows(
    simulator: Simulator,
    car: int,
    plan: Strategy,
    field: Sequence[Strategy],
    objective: Objective | None = None,
    reach: int = 10,
    blocks: int = 1,
) -> list[PitWindow]:
    """Move each stop on its own, keep the others, and see what it costs."""
    objective = objective or Objective()
    rules, laps = simulator.setup.rules, simulator.setup.laps
    tolerance = TOLERANCE[objective.name]
    earliest = simulator.state.next_lap if simulator.state else 1
    windows = []
    for i, stop in enumerate(plan.stops):
        low = plan.stops[i - 1].lap + 1 if i else earliest
        high = plan.stops[i + 1].lap - 1 if i + 1 < len(plan.stops) else laps - 1
        means: dict[int, float] = {}
        for lap in range(max(low, stop.lap - reach), min(high, stop.lap + reach) + 1):
            moved = [*plan.stops]
            moved[i] = stop.model_copy(update={"lap": lap})
            option = plan.model_copy(update={"stops": tuple(moved)})
            if not _within_tyre_life(option, rules, laps):
                continue
            plans = [*field[:car], option, *field[car + 1 :]]
            loss = objective.loss(simulator.run(plans, blocks * BLOCK), car, rules)
            means[lap] = float(np.nanmean(objective.adjust(loss)))
        best = min(means, key=means.__getitem__)
        extra = {lap: value - means[best] for lap, value in means.items()}
        inside = tuple(lap for lap, value in extra.items() if value <= tolerance)
        windows.append(PitWindow(i + 1, inside, best, extra, tolerance))
    return windows


def _within_tyre_life(plan: Strategy, rules: EventRules, laps: int) -> bool:
    if rules.max_laps_per_set is None:
        return True
    return max(stint_lengths(plan, laps)) <= rules.max_laps_per_set
