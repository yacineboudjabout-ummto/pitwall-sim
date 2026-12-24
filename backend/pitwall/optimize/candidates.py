"""Plans worth simulating: the best in clean air, their neighbours, and reactive versions."""

from collections.abc import Sequence
from contextlib import suppress
from itertools import product

import numpy as np

from pitwall.optimize.dynamic import CleanAirCosts, solve
from pitwall.rules import EventRules
from pitwall.sim.setup import RaceSetup
from pitwall.sim.strategy import (
    COMPOUND_INDEX,
    COMPOUND_NAMES,
    BoxRule,
    Compound,
    IllegalStrategyError,
    PlannedStop,
    Strategy,
    check_legal,
)

MOST_STOPS = 3
PLANS_PER_COUNT = 3
# Plans slower than the best by more than this in clean air are not simulated.
HOPELESS_S = 20.0
SHIFTS = (-6, -3, 3, 6)
# A rule may bring a stop forward by this much, once the tyres have done some work.
EARLIEST_BEFORE_PLAN = 15
MIN_AGE_TO_REACT = 8
# Later stop laps tried against stopping at once, when deciding in the middle of a race.
DELAYS = (0, 1, 2, 3, 5, 8, 12, 16, 20)
MOST_CONTINUATIONS = 12


def best_laps(
    costs: CleanAirCosts, sequence: Sequence[Compound], laps: int, rules: EventRules
) -> tuple[Strategy, float] | None:
    """Fastest stop laps for a fixed order of compounds, or None if no split is legal."""
    longest = min(rules.max_laps_per_set or laps, laps, costs.oldest)
    totals = np.concatenate([np.zeros((3, 1)), np.cumsum(costs.lap, axis=1)], axis=1)
    reach = np.full(laps + 1, np.inf)
    reach[0] = 0.0
    origins = []
    for compound in sequence:
        stint = totals[COMPOUND_INDEX[compound], : longest + 1]
        following = np.full(laps + 1, np.inf)
        origin = np.zeros(laps + 1, dtype=int)
        for end in range(1, laps + 1):
            begins = np.arange(max(0, end - longest), end)
            values = reach[begins] + stint[end - begins]
            pick = int(np.argmin(values))
            following[end], origin[end] = values[pick], begins[pick]
        reach = following
        origins.append(origin)
    if not np.isfinite(reach[laps]):
        return None
    stops, end = [], laps
    for compound, origin in zip(reversed(sequence), reversed(origins), strict=True):
        end = int(origin[end])
        if end > 0:
            stops.append(PlannedStop(lap=end, compound=compound))
    plan = Strategy(start=sequence[0], stops=tuple(reversed(stops)))
    return plan, float(reach[laps] + costs.stop * (len(sequence) - 1))


def ranked_plans(
    costs: CleanAirCosts, laps: int, rules: EventRules, start: Compound | None = None
) -> list[tuple[Strategy, float]]:
    """The best plans for one, two and three stops, fastest in clean air first."""
    found: list[tuple[Strategy, float]] = []
    for count in range(max(0, rules.min_tyre_sets - 1), MOST_STOPS + 1):
        own = []
        for sequence in product(COMPOUND_NAMES, repeat=count + 1):
            if len(set(sequence)) < rules.min_dry_compounds:
                continue
            if start is not None and sequence[0] != start:
                continue
            best = best_laps(costs, sequence, laps, rules)
            if best is not None:
                own.append(best)
        found += sorted(own, key=lambda p: p[1])[:PLANS_PER_COUNT]
    if not found:
        raise IllegalStrategyError("No legal plan exists for this race.")
    found.sort(key=lambda p: p[1])
    return [p for p in found if p[1] <= found[0][1] + HOPELESS_S]


def reactive(plan: Strategy) -> Strategy:
    """The same plan, ready to bring a stop forward under a Safety Car or VSC."""
    if not plan.stops:
        return plan
    first = max(1, plan.stops[0].lap - EARLIEST_BEFORE_PLAN)
    window = {
        "first_lap": first, "last_lap": plan.stops[-1].lap, "min_tyre_age": MIN_AGE_TO_REACT,
    }  # fmt: skip
    rules = (BoxRule(on="sc", **window), BoxRule(on="vsc", **window))
    return plan.model_copy(update={"rules": rules})


def shifted(plan: Strategy, by: int) -> Strategy:
    stops = tuple(s.model_copy(update={"lap": s.lap + by}) for s in plan.stops)
    return plan.model_copy(update={"stops": stops})


def candidates(
    setup: RaceSetup, costs: CleanAirCosts, start: Compound | None = None
) -> list[Strategy]:
    """Legal plans to put through the simulator, without duplicates."""
    plans = [p for p, _ in ranked_plans(costs, setup.laps, setup.rules, start)]
    nearby = [shifted(plan, by) for plan in plans[:2] for by in SHIFTS]
    # Being ready to react costs nothing, so a fixed plan is only kept as a check on the best one.
    pool = [plans[0], *(reactive(plan) for plan in [*plans, *nearby])]
    legal = []
    for plan in dict.fromkeys(pool):
        if any(s.lap < 1 for s in plan.stops):
            continue
        try:
            check_legal(plan, setup.rules, setup.laps)
        except IllegalStrategyError:
            continue
        legal.append(plan)
    return legal


def field_plans(setup: RaceSetup, costs: CleanAirCosts) -> list[Strategy]:
    """Sensible plans for rivals whose real plans are unknown.

    Teams split strategies, so the best few plans are dealt out along the grid. Everyone reacts
    to neutralisations, and covers an undercut.
    """
    plans = [p for p, _ in ranked_plans(costs, setup.laps, setup.rules)[:PLANS_PER_COUNT]]
    return [
        reactive(plans[i % len(plans)]).model_copy(update={"covers_undercut": True})
        for i in range(len(setup.cars))
    ]


def continuations(
    setup: RaceSetup,
    costs: CleanAirCosts,
    *,
    lap: int,
    compound: Compound,
    age: int,
    used: Sequence[Compound],
    sets_used: int,
    neutralised: bool,
) -> list[Strategy]:
    """Ways to finish the race from the start of `lap`: stop now or later, on any compound.

    Each plan starts from the tyres on the car. With a Safety Car already out, a plan that waits
    must not carry a rule that would box at once, or "stay out" would not mean staying out.
    """
    base = Strategy(start=compound, start_age=age)
    limit = setup.rules.max_laps_per_set
    found: list[tuple[Strategy, float]] = []

    def add(stops: tuple[PlannedStop, ...], waits: bool) -> None:
        plan = base.model_copy(update={"stops": stops})
        # Clean air decides which plans are worth simulating.
        early = tuple(s.model_copy(update={"lap": s.lap - lap + 1}) for s in stops)
        cost = costs.total(plan.model_copy(update={"stops": early}), setup.laps - lap + 1)
        found.append((reactive(plan) if waits and not neutralised else plan, cost))

    for delay in DELAYS:
        stop = lap + delay
        if stop >= setup.laps or (limit is not None and age + delay + 1 > limit):
            continue
        for new in COMPOUND_NAMES:
            # Raised when no legal finish exists after this stop.
            with suppress(ValueError):
                rest = solve(
                    costs, setup.laps, setup.rules, first_lap=stop + 1, compound=new,
                    used=[*used, new], sets_used=sets_used + 1,
                ).strategy  # fmt: skip
                add((PlannedStop(lap=stop, compound=new), *rest.stops)[:6], delay > 0)
    with suppress(ValueError):
        solve(
            costs, setup.laps, setup.rules, stops=0, first_lap=lap, compound=compound, age=age,
            used=used, sets_used=sets_used,
        )  # fmt: skip
        add((), waits=False)
    if not found:
        raise IllegalStrategyError("No legal way to finish the race from here.")
    found.sort(key=lambda p: p[1])
    now = [p for p, _ in found if p.stops and p.stops[0].lap == lap][:3]
    # Stopping at once is always simulated: clean air does not know that it may be cheap now.
    return list(dict.fromkeys([*now, *(p for p, _ in found)]))[:MOST_CONTINUATIONS]


def after_event(setup: RaceSetup, costs: CleanAirCosts, plan: Strategy, lap: int) -> list[Strategy]:
    """Whole-race plans that follow `plan` until `lap` and are free from then on."""
    past = tuple(s for s in plan.stops if s.lap < lap)
    current = past[-1].compound if past else plan.start
    age = lap - 1 - past[-1].lap if past else plan.start_age + lap - 1
    rest = continuations(
        setup, costs, lap=lap, compound=current, age=age,
        used=[plan.start, *(s.compound for s in past)], sets_used=1 + len(past), neutralised=True,
    )  # fmt: skip
    # Until the event every option reacts as planned. From then on the stops say what happens, so
    # the original plan stays in as "ignore the event".
    earlier = tuple(
        r.model_copy(update={"last_lap": min(r.last_lap, lap - 1)})
        for r in plan.rules
        if r.first_lap < lap
    )
    same_past = plan.model_copy(update={"rules": earlier})
    found = [same_past.model_copy(update={"stops": (*past, *r.stops)[:6]}) for r in rest]
    return list(dict.fromkeys([same_past, *found]))
