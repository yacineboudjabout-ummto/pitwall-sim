"""One recommendation for one car: the plan, its window, and why."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np

from pitwall.optimize.candidates import after_event, candidates, field_plans
from pitwall.optimize.dynamic import CleanAirCosts, clean_air_costs
from pitwall.optimize.ranking import (
    Objective,
    PitWindow,
    Progress,
    Ranking,
    pit_windows,
    rank_strategies,
)
from pitwall.sim.engine import Simulator
from pitwall.sim.luck import BLOCK
from pitwall.sim.outcome import Outcome, summarise
from pitwall.sim.setup import RaceSetup
from pitwall.sim.strategy import COMPOUND_INDEX, Compound, Strategy

OUTCOME_BLOCKS = 4
UNITS = {"time": "s", "position": "positions", "points": "points", "podium": "podium chance"}


@dataclass(frozen=True)
class Advice:
    ranking: Ranking
    windows: tuple[PitWindow, ...]
    reasons: tuple[str, ...]
    field: tuple[Strategy, ...]

    @property
    def plan(self) -> Strategy:
        return self.ranking.best.strategy


def advise(
    setup: RaceSetup,
    car: int,
    *,
    objective: Objective | None = None,
    field: Sequence[Strategy] | None = None,
    start: Compound | None = None,
    seed: int = 0,
    progress: Progress | None = None,
) -> Advice:
    """Search the plans for one car. Without `field`, rivals drive sensible plans of their own."""
    objective = objective or Objective()
    costs = clean_air_costs(setup, seed)
    rivals = list(field) if field is not None else field_plans(setup, costs)
    simulator = Simulator(setup, seed)
    options = candidates(setup, costs, start)
    ranking = rank_strategies(simulator, car, options, rivals, objective, progress)
    windows = pit_windows(simulator, car, ranking.best.strategy, rivals, objective)
    reasons = explain(setup, simulator, car, ranking, rivals, costs)
    return Advice(ranking, tuple(windows), tuple(reasons), tuple(rivals))


@dataclass(frozen=True)
class Reaction:
    """The answer to an event, and how it turns out if the event goes as the user said."""

    ranking: Ranking
    outcome: Outcome

    @property
    def plan(self) -> Strategy:
        return self.ranking.best.strategy


def react(
    setup: RaceSetup,
    car: int,
    plan: Strategy,
    field: Sequence[Strategy],
    *,
    objective: Objective | None = None,
    seed: int = 0,
    progress: Progress | None = None,
) -> Reaction:
    """Best answer to the first event in `setup`, for a car already driving `plan`.

    Everything before the event stays as planned, and the choice is made without knowing how long
    a Safety Car or VSC will last. Otherwise the answer would exploit the scenario itself.
    """
    if not setup.events:
        raise ValueError("There is no event to react to.")
    lap = min(e.start_lap for e in setup.events)
    if lap >= setup.laps:
        raise ValueError("The event comes too late to react to.")
    options = after_event(setup, clean_air_costs(setup, seed), plan, max(lap, 2))
    open_ended = tuple(e if e.kind == "red" else replace(e, laps=None) for e in setup.events)
    unknown = Simulator(setup.with_changes(events=open_ended), seed)
    ranking = rank_strategies(unknown, car, options, field, objective, progress)
    plans = [*field[:car], ranking.best.strategy, *field[car + 1 :]]
    told = Simulator(setup, seed).run(plans, OUTCOME_BLOCKS * BLOCK)
    return Reaction(ranking, summarise(told, car, setup.rules))


def explain(
    setup: RaceSetup,
    simulator: Simulator,
    car: int,
    ranking: Ranking,
    field: Sequence[Strategy],
    costs: CleanAirCosts,
) -> list[str]:
    """Sentences filled with numbers from the models and the simulations. No free text."""
    best, unit = ranking.best, UNITS[ranking.objective.name]
    plan, reasons = best.strategy, []
    if ranking.too_close:
        tied = [r.strategy.label() for r in ranking.ranked[1:] if r.tied]
        reasons.append(f"Too close to call against {', '.join(tied)}.")
    elif len(ranking.ranked) > 1:
        second = ranking.ranked[1]
        reasons.append(
            f"Better than {second.strategy.label()} by {second.behind:.2f} "
            f"± {second.behind_se:.2f} {unit}."
        )
    if not plan.stops:
        return reasons
    loss = setup.models.pitloss.base(setup.circuit)[0]
    ratio = setup.models.pitloss.ratio
    text = f"A stop costs {loss:.1f} s here"
    if "sc" in ratio:
        text += f", and about {loss * ratio['sc'][0]:.1f} s under a Safety Car"
    reasons.append(text + ".")

    plans = [*field[:car], plan, *field[car + 1 :]]
    rejoin = simulator.run(plans, 2 * BLOCK).rejoin[car]
    if (rejoin > 0).any():
        low, middle, high = np.percentile(rejoin[rejoin > 0], [10, 50, 90], method="nearest")
        spread = f", or P{low} to P{high} in 80% of races" if low < high else ""
        reasons.append(f"The first stop drops the car to P{middle}{spread}.")

    first = plan.stops[0]
    begin = simulator.state.next_lap - 1 if simulator.state else 0
    old_age = plan.start_age + first.lap - begin
    old = costs.lap[COMPOUND_INDEX[plan.start], min(old_age, costs.oldest)]
    new = costs.lap[COMPOUND_INDEX[first.compound], 0]
    reasons.append(
        f"On lap {first.lap + 1}, new {first.compound.lower()} tyres are worth "
        f"{old - new:+.1f} s a lap against staying on {plan.start.lower()} aged {old_age} laps."
    )
    return reasons
