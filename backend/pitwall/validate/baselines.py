"""Simple rivals for the engine. If it cannot beat these, it is not worth using."""

from collections import Counter
from collections.abc import Sequence

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from pitwall.data.schema import DRY_COMPOUNDS, RaceTables
from pitwall.rules import EventRules
from pitwall.sim.strategy import (
    COMPOUND_NAMES,
    Compound,
    IllegalStrategyError,
    PlannedStop,
    Strategy,
    check_legal,
)

F64 = NDArray[np.float64]
_KNOWN: dict[str, Compound] = {name: name for name in COMPOUND_NAMES}


def fixed_one_stop(laps: int, rules: EventRules) -> Strategy:
    """Medium, then hard at half distance. More equal stints where the rules demand them."""
    stints = max(2, rules.min_tyre_sets, -(-laps // (rules.max_laps_per_set or laps)))
    names = ("MEDIUM", "HARD", "MEDIUM", "HARD", "MEDIUM", "HARD")
    stops = tuple(
        PlannedStop(lap=round(laps * i / stints), compound=names[i])  # type: ignore[arg-type]
        for i in range(1, stints)
    )
    return Strategy(start="MEDIUM", stops=stops)


def usual_strategy(
    earlier: Sequence[RaceTables], circuit: str, laps: int, rules: EventRules
) -> Strategy:
    """The most common order of compounds at this circuit, at its median stop laps.

    Without a usable earlier race here, the most common one anywhere.
    """
    here = [r for r in earlier if str(r.races["circuit"].iloc[0]) == circuit]
    for races in (here, earlier):
        found: dict[tuple[str, ...], list[list[float]]] = {}
        for race in races:
            _collect(race, found)
        counts = Counter({k: len(v) for k, v in found.items()})
        for sequence, _ in counts.most_common():
            shares = np.median(np.array(found[sequence]), axis=0)
            stops = tuple(
                PlannedStop(
                    lap=int(np.clip(round(s * laps), 1, laps - 1)),
                    compound=_KNOWN[c],
                )
                for s, c in zip(shares, sequence[1:], strict=True)
            )
            plan = Strategy(start=_KNOWN[sequence[0]], stops=stops)
            try:
                check_legal(plan, rules, laps)
            except IllegalStrategyError:
                continue
            return plan
    return fixed_one_stop(laps, rules)


def _collect(race: RaceTables, found: dict[tuple[str, ...], list[list[float]]]) -> None:
    laps = int(race.races["laps_completed"].iloc[0])
    finished = race.results.loc[race.results["status"] == "finished", "driver_number"]
    for _, own in race.stints[race.stints["driver_number"].isin(finished)].groupby("driver_number"):
        own = own[own["lap_end"] >= own["lap_start"]].sort_values("stint")
        names = tuple(own["compound"])
        if len(names) < 2 or len(names) > 5 or not set(names) <= set(DRY_COMPOUNDS):
            continue
        ends = own["lap_end"].iloc[:-1].astype(float) / laps
        found.setdefault(names, []).append(ends.tolist())


class GridForecast:
    """Chance of a podium or points from the grid slot alone, learned from earlier races."""

    # Neighbouring slots share evidence with this spread, in grid places.
    WIDTH = 1.5

    def __init__(self, earlier: Sequence[RaceTables], points_places: int) -> None:
        frames = [classification(r).assign(cars=len(r.results)) for r in earlier]
        self._data = pd.concat(frames, ignore_index=True).dropna(subset=["grid"])
        self._places = {"podium": 3, "points": points_places}

    def probability(self, what: str, grid: F64) -> F64:
        slot = self._data["grid"].to_numpy(dtype=float)
        hit = (self._data["finish"] <= self._places[what]) & self._data["finished"]
        weight = np.exp(-0.5 * ((grid[:, None] - slot[None, :]) / self.WIDTH) ** 2)
        share = weight @ hit.to_numpy(dtype=float) / np.maximum(weight.sum(axis=1), 1e-9)
        return np.asarray(share)


def classification(race: RaceTables) -> pd.DataFrame:
    """Every starter with a finishing place from 1 to n. Retired cars follow, by distance."""
    results = race.results[race.results["status"] != "dns"].copy()
    results["order"] = results["position"].astype("float64").fillna(1000.0)
    results = results.sort_values(["order", "laps"], ascending=[True, False])
    return pd.DataFrame(
        {
            "driver_number": results["driver_number"].astype("int64").to_numpy(),
            "grid": results["grid"].astype("float64").to_numpy(),
            "finish": np.arange(1, len(results) + 1),
            "finished": (results["status"] == "finished").to_numpy(),
        }
    )
