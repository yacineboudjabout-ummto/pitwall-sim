"""Everything the simulator needs to know about one race before it starts."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

import numpy as np
import pandas as pd

from pitwall.data.schema import DRY_COMPOUNDS, RaceTables
from pitwall.models.clean import practice_wear
from pitwall.models.fitted import FittedModels
from pitwall.rules import EventRules, rules_for
from pitwall.sim.strategy import COMPOUND_NAMES, PlannedStop, Strategy

EventKind = Literal["sc", "vsc", "red"]


@dataclass(frozen=True)
class Event:
    """A neutralisation put in the race: from `start_lap`, for `laps` laps.

    `laps=None` means nobody knows yet. Each simulation then draws an end from history, given
    that the neutralisation has already lasted `elapsed` laps.
    """

    kind: EventKind
    start_lap: int
    laps: int | None = 1
    elapsed: int = 0


@dataclass(frozen=True)
class Car:
    number: int
    code: str
    team: str
    grid: int
    # Seconds per lap against the median car. Negative is faster.
    pace: float


@dataclass(frozen=True)
class RaceSetup:
    race_id: str
    circuit: str
    season: int
    laps: int
    cars: tuple[Car, ...]
    models: FittedModels
    rules: EventRules
    events: tuple[Event, ...] = ()
    # False leaves only the user's own events.
    random_neutralisations: bool = True
    # Multiplies tyre wear of every compound. 1 is what the models expect.
    wear_factor: float = 1.0
    # Wear seen in this weekend's practice, or NaN. See models.clean.practice_wear.
    practice_wear: float = float("nan")
    # Extra seconds for chosen cars, by driver number.
    time_penalties: dict[int, float] = field(default_factory=dict)
    slow_first_stop: dict[int, float] = field(default_factory=dict)
    # Chance per stop of an unsafe release, which costs five seconds. Off by default.
    unsafe_release_risk: float = 0.0

    def __post_init__(self) -> None:
        if self.laps < 2 or len(self.cars) < 2:
            raise ValueError("A race needs at least two laps and two cars.")
        if sorted(c.grid for c in self.cars) != list(range(1, len(self.cars) + 1)):
            raise ValueError("Grid slots must be 1 to the number of cars, each used once.")
        for event in self.events:
            if not 1 <= event.start_lap <= self.laps or (event.laps is not None and event.laps < 1):
                raise ValueError(f"{event} is outside the {self.laps} laps of the race.")

    def index(self, code: str) -> int:
        for i, car in enumerate(self.cars):
            if car.code == code.upper():
                return i
        raise ValueError(f"No driver {code!r}. Choose from {', '.join(c.code for c in self.cars)}.")

    def with_changes(self, **changes: object) -> "RaceSetup":
        return replace(self, **changes)  # type: ignore[arg-type]

    def with_grid_slot(self, car: int, slot: int) -> "RaceSetup":
        """Move one car to another slot. The cars in between move up or down by one."""
        order = [c for i, c in enumerate(self.cars) if i != car]
        order.insert(slot - 1, self.cars[car])
        return self.with_changes(cars=tuple(replace(c, grid=i + 1) for i, c in enumerate(order)))


def setup_from_race(race: RaceTables, models: FittedModels) -> RaceSetup:
    """Set up a stored race from what was known on the grid: entries, slots and race length.

    The models must not have seen the race. Results, lap times and stops are not used.
    """
    if race.race_id in models.race_ids and not models.hindsight:
        raise ValueError(f"The models were fitted on {race.race_id} itself.")
    info = race.races.iloc[0]
    circuit, season = str(info["circuit"]), int(info["season"])
    entries = race.drivers.merge(race.results[["driver_number", "grid", "status"]])
    entries = entries[entries["status"] != "dns"]
    # Cars without a slot start from the pit lane, behind everyone else.
    entries = entries.assign(slot=entries["grid"].astype("float64").fillna(99.0))
    entries = entries.sort_values(["slot", "driver_number"]).reset_index(drop=True)
    grid = np.arange(1, len(entries) + 1, dtype=float)
    pace = models.pace.predict(entries["code"].tolist(), entries["team"].tolist(), grid)
    return RaceSetup(
        race_id=race.race_id,
        circuit=circuit,
        season=season,
        laps=int(info["laps_completed"]),
        cars=tuple(
            Car(int(e["driver_number"]), str(e["code"]), str(e["team"]), i + 1, float(pace[i]))
            for i, e in enumerate(entries.to_dict("records"))
        ),
        models=models,
        rules=rules_for(season, circuit),
        practice_wear=practice_wear(race),
    )


def actual_strategies(race: RaceTables, setup: RaceSetup) -> list[Strategy]:
    """What each car really did, for replaying a race. Hindsight by definition."""
    found = []
    for car in setup.cars:
        own = race.stints[race.stints["driver_number"] == car.number].sort_values("stint")
        own = own[own["lap_end"] >= own["lap_start"]]
        found.append(_as_strategy(own, setup.laps))
    return found


def _as_strategy(stints: pd.DataFrame, laps: int) -> Strategy:
    names = [str(c) if c in DRY_COMPOUNDS else "MEDIUM" for c in stints["compound"]]
    if not names:
        return Strategy(start="MEDIUM")
    compounds = [COMPOUND_NAMES[COMPOUND_NAMES.index(n)] for n in names]
    starts = [int(s) for s in stints["lap_start"]]
    return Strategy(
        start=compounds[0],
        start_age=int(stints["tyre_age_at_start"].iloc[0]),
        stops=tuple(
            PlannedStop(lap=lap - 1, compound=c)
            for lap, c in zip(starts[1:], compounds[1:], strict=True)
            if 1 <= lap - 1 < laps
        )[:6],
    )


def same_for_all(strategy: Strategy, cars: Sequence[Car]) -> list[Strategy]:
    return [strategy] * len(cars)
