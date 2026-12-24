"""What is known about each car before the lights go out: pace, start and reliability."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from pitwall.data.schema import RaceTables
from pitwall.models.clean import annotate
from pitwall.models.laptime import LapTimeModel

Array = NDArray[np.float64]
RECENT_RACES = 5
RIDGE = 1.0
MIN_ROWS = 40
# Used until enough races are known: slower by this much per grid slot, in seconds a lap.
DEFAULT_PER_SLOT = 0.05
DEFAULT_SD = 0.35


@dataclass(frozen=True)
class PaceModel:
    """Race pace relative to the median car, in seconds per lap. Negative is faster."""

    # Intercept, grid slot (centred, per 10), recent pace of the driver, recent pace of the team.
    coefficients: Array
    residual_sd: float
    drivers: dict[str, float]
    teams: dict[str, float]
    # Typical clear-air lap per circuit, only used to scale laps behind a Safety Car.
    base_lap: dict[str, float]

    def predict(self, codes: Sequence[str], teams: Sequence[str], grid: Array) -> Array:
        rows = [
            _features(slot, self.drivers.get(code), self.teams.get(team))
            for code, team, slot in zip(codes, teams, grid, strict=True)
        ]
        pace = np.array(rows) @ self.coefficients
        return np.asarray(pace - np.median(pace))

    def lap(self, circuit: str) -> float:
        return self.base_lap.get(circuit, float(np.median(list(self.base_lap.values()))))


@dataclass(frozen=True)
class StartModel:
    """Gap to the leader after lap 1: seconds per grid slot, and its spread."""

    per_slot: float
    sd: float


def _features(grid: float, driver: float | None, team: float | None) -> list[float]:
    # A new driver is judged by the team, a new team by the driver, and failing both by the grid.
    team_pace = team if team is not None else (driver or 0.0)
    return [1.0, (grid - 10.5) / 10.0, driver if driver is not None else team_pace, team_pace]


def race_paces(race: RaceTables, model: LapTimeModel) -> pd.DataFrame:
    """Each driver's measured pace in a training race, relative to the median driver."""
    laps = annotate(race)
    pace = model.driver_pace(laps)
    info = race.drivers.set_index("driver_number")[["code", "team"]]
    grid = race.results.set_index("driver_number")["grid"].astype("float64")
    frame = info.join(grid).join(pace.rename("pace"))
    frame["base"] = float(pace.median())
    frame["pace"] -= pace.median()
    # Cars more than 4 s a lap off were damaged or limping home.
    return frame[frame["pace"].abs() < 4.0].dropna(subset=["pace"])


def fit_pace(races: Sequence[RaceTables], model: LapTimeModel) -> PaceModel:
    """`races` in date order. Every row only uses what was known before its own race."""
    modelled = {r.race_id for r in model.races}
    history: dict[str, list[float]] = {}
    team_history: dict[str, list[float]] = {}
    base: dict[str, float] = {}
    x: list[list[float]] = []
    y: list[float] = []

    def recent(past: dict[str, list[float]], key: str) -> float | None:
        return float(np.mean(past[key][-RECENT_RACES:])) if past.get(key) else None

    for race in sorted(races, key=lambda r: r.races["start_time"].iloc[0]):
        if race.race_id not in modelled:
            continue
        frame = race_paces(race, model)
        base[str(race.races["circuit"].iloc[0])] = float(frame["base"].iloc[0])
        for row in frame.dropna(subset=["grid"]).to_dict("records"):
            driver, team = recent(history, row["code"]), recent(team_history, row["team"])
            if driver is None and team is None:
                continue
            x.append(_features(row["grid"], driver, team))
            y.append(row["pace"])
        for row in frame.to_dict("records"):
            history.setdefault(row["code"], []).append(row["pace"])
        for team_name, value in frame.groupby("team")["pace"].mean().items():
            team_history.setdefault(str(team_name), []).append(float(value))

    if len(y) >= MIN_ROWS:
        design, target = np.array(x), np.array(y)
        penalty = RIDGE * np.diag([0.0, 1.0, 1.0, 1.0])
        beta = np.linalg.solve(design.T @ design + penalty, design.T @ target)
        residual = target - design @ beta
        sd = 1.4826 * float(np.median(np.abs(residual - np.median(residual))))
    else:
        beta = np.array([0.0, 10.0 * DEFAULT_PER_SLOT, 0.0, 0.0])
        sd = DEFAULT_SD
    return PaceModel(
        coefficients=beta,
        residual_sd=sd,
        drivers={k: float(np.mean(v[-RECENT_RACES:])) for k, v in history.items()},
        teams={k: float(np.mean(v[-RECENT_RACES:])) for k, v in team_history.items()},
        base_lap=base,
    )


def fit_start(races: Sequence[RaceTables]) -> StartModel:
    slots: list[float] = []
    gaps: list[float] = []
    for race in races:
        grid = race.results.set_index("driver_number")["grid"].astype("float64")
        second = race.laps[race.laps["lap"] == 2].dropna(subset=["start_time"])
        gap = (second["start_time"] - second["start_time"].min()).dt.total_seconds()
        slot = second["driver_number"].map(grid)
        ok = slot.notna() & (gap < 30.0)
        slots += slot[ok].tolist()
        gaps += gap[ok].tolist()
    if len(gaps) < MIN_ROWS:
        return StartModel(0.4, 1.5)
    x, y = np.array(slots) - 1.0, np.array(gaps)
    # Least absolute error by reweighting: a first-lap crash should not set the slope.
    slope = float(x @ y / (x @ x))
    for _ in range(20):
        weight = 1.0 / np.maximum(np.abs(y - slope * x), 0.1)
        slope = float((weight * x) @ y / ((weight * x) @ x))
    residual = y - slope * x
    return StartModel(slope, 1.4826 * float(np.median(np.abs(residual - np.median(residual)))))


def fit_retirement_rate(races: Sequence[RaceTables]) -> float:
    """Chance per lap that a car retires. The first lap is not treated separately."""
    retired = sum(int((r.results["status"] == "dnf").sum()) for r in races)
    laps = sum(int(r.results["laps"].sum()) for r in races)
    return (retired + 1.0) / (laps + 500.0)
