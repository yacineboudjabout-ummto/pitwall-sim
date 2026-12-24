"""Box now, or stay out? Uses only what was known when the lap began."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from pitwall.data.schema import DRY_COMPOUNDS, RaceTables
from pitwall.optimize.advise import explain
from pitwall.optimize.candidates import continuations, reactive
from pitwall.optimize.dynamic import CleanAirCosts, clean_air_costs, solve
from pitwall.optimize.ranking import Objective, Ranking, rank_strategies
from pitwall.sim.engine import RaceState, Simulator
from pitwall.sim.setup import Event, RaceSetup
from pitwall.sim.strategy import COMPOUND_INDEX, COMPOUND_NAMES, Compound, Strategy

# A best stop at least this far away is "extend" and not merely "stay out".
EXTEND_LAPS = 5


@dataclass(frozen=True)
class Snapshot:
    """What a pit wall can see at the start of a lap."""

    state: RaceState
    # Per car: compounds used so far, and the number of sets, including the current one.
    used: tuple[tuple[Compound, ...], ...]
    sets: tuple[int, ...]
    event: Event | None


def snapshot(race: RaceTables, setup: RaceSetup, lap: int) -> Snapshot:
    """The race at the start of `lap`. Later rows are cut off before anything is computed."""
    if not 2 <= lap < setup.laps:
        raise ValueError(f"Choose a lap from 2 to {setup.laps - 1}.")
    numbers = [c.number for c in setup.cars]
    begun = race.laps[race.laps["lap"] <= lap].dropna(subset=["start_time"])
    starts = begun[begun["lap"] == lap].set_index("driver_number")["start_time"]
    if starts.empty:
        raise ValueError(f"No car started lap {lap}.")
    now = starts.min()
    stints = race.stints[race.stints["lap_start"] <= lap]
    gap = np.full(len(numbers), 1.0e6)
    compound = np.full(len(numbers), COMPOUND_INDEX["MEDIUM"])
    age = np.zeros(len(numbers), dtype=np.int64)
    running = np.zeros(len(numbers), dtype=bool)
    used: list[tuple[Compound, ...]] = []
    sets = []
    for i, number in enumerate(numbers):
        own = stints[stints["driver_number"] == number].sort_values("stint")
        names = [COMPOUND_NAMES[COMPOUND_INDEX[c]] for c in own["compound"] if c in DRY_COMPOUNDS]
        used.append(tuple(dict.fromkeys(names)))
        sets.append(max(1, len(own)))
        if number in starts.index and len(own):
            last = own.iloc[-1]
            running[i] = True
            gap[i] = (starts[number] - now).total_seconds()
            compound[i] = COMPOUND_INDEX.get(str(last["compound"]), COMPOUND_INDEX["MEDIUM"])
            age[i] = int(lap - last["lap_start"] + last["tyre_age_at_start"])
    return Snapshot(
        RaceState(lap, gap, compound, age, running),
        tuple(used),
        tuple(sets),
        _event_in_force(race, lap, now),
    )


def _event_in_force(race: RaceTables, lap: int, now: pd.Timestamp) -> Event | None:
    """A Safety Car or VSC that is already out. When it will end is not known, so not told."""
    periods = race.track_status
    active = periods[
        periods["status"].isin(["sc", "vsc"])
        & (periods["start_time"] <= now)
        & (periods["end_time"] > now)
    ]
    if active.empty:
        return None
    row = active.iloc[0]
    kind = "sc" if row["status"] == "sc" else "vsc"
    elapsed = max(0, lap - int(row["lap_start"]))
    return Event(kind, lap, laps=None, elapsed=elapsed)  # type: ignore[arg-type]


@dataclass(frozen=True)
class LiveCall:
    lap: int
    # "box now", "stay out", "extend" or "no more stops".
    call: str
    next_stop: int | None
    ranking: Ranking
    reasons: tuple[str, ...]


def live_call(
    race: RaceTables,
    setup: RaceSetup,
    car: int,
    lap: int,
    objective: Objective | None = None,
    seed: int = 0,
) -> LiveCall:
    seen = snapshot(race, setup, lap)
    if not seen.state.running[car]:
        raise ValueError(f"{setup.cars[car].code} is out of the race on lap {lap}.")
    if seen.event is not None:
        setup = setup.with_changes(events=(*setup.events, seen.event))
    costs = clean_air_costs(setup, seed)
    field = [_rest_of_race(setup, costs, seen, i, lap) for i in range(len(setup.cars))]
    compound, age = _current(seen, car)
    options = continuations(
        setup, costs, lap=lap, compound=compound, age=age, used=seen.used[car],
        sets_used=seen.sets[car], neutralised=seen.event is not None,
    )  # fmt: skip
    simulator = Simulator(setup, seed, seen.state)
    ranking = rank_strategies(simulator, car, options, field, objective)
    plan = ranking.best.strategy
    upcoming = plan.stops[0].lap if plan.stops else None
    if upcoming is None:
        call = "no more stops"
    elif upcoming == lap:
        call = "box now"
    else:
        call = "stay out" if upcoming - lap < EXTEND_LAPS else "extend"
    reasons = explain(setup, simulator, car, ranking, field, costs)
    return LiveCall(lap, call, upcoming, ranking, tuple(reasons))


def _current(seen: Snapshot, car: int) -> tuple[Compound, int]:
    return COMPOUND_NAMES[int(seen.state.compound[car])], int(seen.state.age[car])


def _rest_of_race(
    setup: RaceSetup, costs: CleanAirCosts, seen: Snapshot, car: int, lap: int
) -> Strategy:
    """A rival's most sensible plan from here. Its real plan is not known."""
    compound, age = _current(seen, car)
    if not seen.state.running[car]:
        return Strategy(start=compound)

    try:
        plan = solve(
            costs, setup.laps, setup.rules, first_lap=lap, compound=compound, age=age,
            used=seen.used[car], sets_used=seen.sets[car],
        ).strategy  # fmt: skip
    except ValueError:
        # Already past a tyre-life limit, or beyond saving: carry on as is.
        return Strategy(start=compound, start_age=age)
    return reactive(plan).model_copy(update={"covers_undercut": True})
