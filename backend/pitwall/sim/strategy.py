"""Strategies as data: planned stops plus rules that react to the race."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field

from pitwall.rules import EventRules

Compound = Literal["SOFT", "MEDIUM", "HARD"]
COMPOUND_INDEX: dict[str, int] = {"SOFT": 0, "MEDIUM": 1, "HARD": 2}
COMPOUND_NAMES: tuple[Compound, ...] = ("SOFT", "MEDIUM", "HARD")
MAX_STOPS = 6
NEVER = 10_000


class IllegalStrategyError(ValueError):
    """The strategy breaks a sporting rule or cannot be driven."""


class PlannedStop(BaseModel):
    """Pit at the end of `lap` and leave on `compound`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    lap: int = Field(ge=1)
    compound: Compound


class BoxRule(BaseModel):
    """Bring the next planned stop forward when the race is neutralised.

    Example: box if a Safety Car is out between laps 18 and 28 and the tyres have done 8 laps.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    on: Literal["sc", "vsc"]
    first_lap: int = Field(ge=1)
    last_lap: int = Field(ge=1)
    min_tyre_age: int = Field(default=0, ge=0)


class Strategy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    start: Compound
    stops: tuple[PlannedStop, ...] = Field(default=(), max_length=MAX_STOPS)
    # At most one rule per kind of neutralisation.
    rules: tuple[BoxRule, ...] = Field(default=(), max_length=2)
    # Laps already done on the starting set.
    start_age: int = Field(default=0, ge=0)
    # Pit the lap after a close car behind has pitted, if a stop was due soon anyway.
    covers_undercut: bool = False

    @property
    def compounds(self) -> tuple[Compound, ...]:
        return (self.start, *(s.compound for s in self.stops))

    def label(self) -> str:
        text = " ".join([self.start[0], *(f"{s.lap} {s.compound[0]}" for s in self.stops)])
        kinds = "/".join(r.on.upper() for r in self.rules)
        return f"{text} (reacts to {kinds})" if kinds else text


def parse_plan(text: str) -> Strategy:
    """Read a plan written like "M 25 H 40 S": start on medium, hard on lap 25, soft on 40."""
    parts = text.upper().split()
    letters = {name[0]: name for name in COMPOUND_NAMES}
    try:
        if len(parts) % 2 == 0:
            raise ValueError
        names = [letters[p[0]] if p in letters or p in COMPOUND_NAMES else "" for p in parts[::2]]
        if "" in names:
            raise ValueError
        laps = [int(p) for p in parts[1::2]]
        stops = tuple(
            PlannedStop(lap=lap, compound=letters[name[0]])
            for lap, name in zip(laps, names[1:], strict=True)
        )
        return Strategy(start=letters[names[0][0]], stops=stops)
    except (ValueError, KeyError, IndexError) as error:
        raise IllegalStrategyError(
            f'Cannot read the plan "{text}". Write it like "M 25 H" or "S 15 M 35 H".'
        ) from error


def stint_lengths(strategy: Strategy, laps: int) -> list[int]:
    ends = [*(s.lap for s in strategy.stops), laps]
    return [end - begin for begin, end in zip([0, *ends[:-1]], ends, strict=True)]


def check_legal(strategy: Strategy, rules: EventRules, laps: int) -> None:
    """Raise IllegalStrategyError if the plan breaks a rule in a dry race without red flags."""
    stops = [s.lap for s in strategy.stops]
    if stops != sorted(set(stops)) or (stops and stops[-1] >= laps):
        raise IllegalStrategyError(f"Stops must be on rising laps before lap {laps}, not {stops}.")
    if len({r.on for r in strategy.rules}) < len(strategy.rules):
        raise IllegalStrategyError("Use at most one rule per kind of neutralisation.")
    if len(set(strategy.compounds)) < rules.min_dry_compounds:
        raise IllegalStrategyError(
            f"A dry race needs {rules.min_dry_compounds} different compounds, "
            f"this plan uses {sorted(set(strategy.compounds))}."
        )
    if len(strategy.compounds) < rules.min_tyre_sets:
        raise IllegalStrategyError(
            f"This race needs {rules.min_tyre_sets} sets of tyres, "
            f"this plan uses {len(strategy.compounds)}."
        )
    if rules.max_laps_per_set is not None:
        lengths = stint_lengths(strategy, laps)
        lengths[0] += strategy.start_age
        if max(lengths) > rules.max_laps_per_set:
            raise IllegalStrategyError(
                f"A set may do {rules.max_laps_per_set} laps here, "
                f"this plan has a stint of {max(lengths)}."
            )


@dataclass(frozen=True)
class CompiledStrategies:
    """Strategies of all cars as arrays, one row per car."""

    start: NDArray[np.int64]
    start_age: NDArray[np.int64]
    # Padded with NEVER, one column more than any car needs.
    stop_lap: NDArray[np.int64]
    stop_compound: NDArray[np.int64]
    # Indexed by kind (0 VSC, 1 SC), then car: first lap, last lap, minimum age.
    rule_first: NDArray[np.int64]
    rule_last: NDArray[np.int64]
    rule_age: NDArray[np.int64]
    covers: NDArray[np.bool_]


def compile_strategies(strategies: Sequence[Strategy]) -> CompiledStrategies:
    cars, width = len(strategies), MAX_STOPS + 1
    lap = np.full((cars, width), NEVER, dtype=np.int64)
    compound = np.zeros((cars, width), dtype=np.int64)
    first = np.full((2, cars), NEVER, dtype=np.int64)
    last = np.zeros((2, cars), dtype=np.int64)
    age = np.zeros((2, cars), dtype=np.int64)
    for i, strategy in enumerate(strategies):
        for k, stop in enumerate(strategy.stops):
            lap[i, k], compound[i, k] = stop.lap, COMPOUND_INDEX[stop.compound]
        for rule in strategy.rules:
            kind = 0 if rule.on == "vsc" else 1
            first[kind, i], last[kind, i] = rule.first_lap, rule.last_lap
            age[kind, i] = rule.min_tyre_age
    return CompiledStrategies(
        start=np.array([COMPOUND_INDEX[s.start] for s in strategies]),
        start_age=np.array([s.start_age for s in strategies]),
        stop_lap=lap,
        stop_compound=compound,
        rule_first=first,
        rule_last=last,
        rule_age=age,
        covers=np.array([s.covers_undercut for s in strategies]),
    )
