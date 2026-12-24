"""Predict each race from the ones before it, then compare with what happened."""

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from pitwall.data.schema import RaceTables
from pitwall.models.clean import annotate, clean_laps, practice_wear
from pitwall.models.fitted import FittedModels, NotEnoughDataError, fit_all
from pitwall.models.laptime import LapTimeModel, design, fit_laptime
from pitwall.models.pace import race_paces
from pitwall.models.view import TrainingView
from pitwall.optimize.candidates import candidates, field_plans
from pitwall.optimize.dynamic import clean_air_costs
from pitwall.optimize.ranking import Objective, rank_strategies
from pitwall.rules import regime
from pitwall.sim.engine import Simulator
from pitwall.sim.luck import BLOCK
from pitwall.sim.setup import Event, RaceSetup, actual_strategies, setup_from_race
from pitwall.sim.strategy import Strategy
from pitwall.validate.baselines import (
    GridForecast,
    classification,
    fixed_one_stop,
    usual_strategy,
)
from pitwall.validate.metrics import interval_hit

# Raise this when a change makes stored results out of date.
VERSION = 4
# Grid slots whose strategy is optimised. Fixed in advance, so results cannot be cherry-picked.
STUDIED_SLOTS = (1, 5, 10)
BLOCKS = 4
JUDGE_BLOCKS = 2
LEVELS = (0.8, 0.95)
# Race-day pace is known when judging after the race, up to about this.
KNOWN_PACE_SD = 0.1
MIN_SLOPE_LAPS = 80


@dataclass(frozen=True)
class Exclusion:
    race_id: str
    reason: str


def exclusion(race: RaceTables, quality: str) -> str | None:
    """Why a race cannot be used, decided by rules fixed before any result was seen."""
    if quality == "unusable":
        return "too much missing data"
    if race.stints["compound"].isin(["INTERMEDIATE", "WET"]).any():
        return "wet tyres used"
    return None


def backtest_race(
    races: Sequence[RaceTables],
    target: RaceTables,
    seed: int = 0,
    slots: Sequence[int] = STUDIED_SLOTS,
) -> dict[str, Any]:
    """All measurements for one race. `races` may hold later races: they are filtered out."""
    view = TrainingView.before_among(races, target)
    info = target.races.iloc[0]
    season, circuit = int(info["season"]), str(info["circuit"])
    base: dict[str, Any] = {
        "version": VERSION, "race_id": target.race_id, "name": str(info["name"]), "season": season,
        "circuit": circuit, "regime": regime(season), "laps": int(info["laps_completed"]),
        "red_flag": bool((target.track_status["status"] == "red").any()),
        "safety_car": bool((target.track_status["status"] == "sc").any()),
        "earlier_races": len(view.races),
        "earlier_here": sum(str(r.races["circuit"].iloc[0]) == circuit for r in view.races),
    }  # fmt: skip
    try:
        models = fit_all(view, season)
    except NotEnoughDataError as error:
        return {**base, "skipped": str(error)}
    setup = setup_from_race(target, models)
    truth = classification(target).set_index("driver_number")
    after = _hindsight_laptime(view, target, season)
    return {
        **base,
        "training": {"fingerprint": models.fingerprint, "races": len(models.laptime.races)},
        "laps_mae": _lap_errors(view, target, models.laptime, season),
        "wear": _wear_intervals(models.laptime, after, target, circuit, season),
        "forecast": _forecast(view, setup, truth, seed),
        "replay": _replay(target, setup, truth, seed),
        "strategy": _strategies(view, target, setup, after, seed, slots),
    }


def _hindsight_laptime(view: TrainingView, target: RaceTables, season: int) -> LapTimeModel:
    """The lap-time model with the target race added, to learn what its tyres really did."""
    same = [r for r in view.races if regime(int(r.races["season"].iloc[0])) == regime(season)]
    seen = TrainingView((*same, target), view.cutoff, None, hindsight=True)
    return fit_laptime(clean_laps(seen).laps)


def _lap_errors(
    view: TrainingView, target: RaceTables, model: LapTimeModel, season: int
) -> dict[str, float]:
    """Lap-time error on the race, with each driver's average pace taken from the race itself."""
    laps = clean_laps(TrainingView((target,), view.cutoff, None, hindsight=True)).laps
    same = [r for r in view.races if regime(int(r.races["season"].iloc[0])) == regime(season)]
    past = clean_laps(TrainingView(tuple(same), view.cutoff, target.race_id)).laps
    first = laps.iloc[0]
    theta, _ = model.predict(
        str(first["circuit"]),
        season,
        float(first["track_temp_c"]),
        float(first["practice_wear"]),
    )

    def error(x: np.ndarray, beta: np.ndarray) -> float:
        rest = laps["lap_time_s"] - x @ beta
        return float((rest - rest.groupby(laps["driver_number"]).transform("mean")).abs().mean())

    x = design(laps, "linear")
    return {
        "engine": error(design(laps, model.form), theta),
        "pooled_linear": error(x, _pooled(past)),
        "no_model": error(x, np.zeros(x.shape[1])),
        "laps": len(laps),
    }


def _pooled(laps: pd.DataFrame) -> np.ndarray:
    """One straight line per compound for all circuits: ordinary least squares."""
    x = pd.DataFrame(design(laps, "linear"))
    keys = [laps["race_id"].to_numpy(), laps["driver_number"].to_numpy()]
    y = laps["lap_time_s"].reset_index(drop=True)
    centred = (x - x.groupby(keys).transform("mean")).to_numpy()
    target = (y - y.groupby(keys).transform("mean")).to_numpy()
    return np.asarray(np.linalg.lstsq(centred, target, rcond=None)[0])


def _wear_intervals(
    before: LapTimeModel, after: LapTimeModel, target: RaceTables, circuit: str, season: int
) -> list[dict[str, Any]]:
    """Wear per lap: predicted before the race, and measured in it."""
    if target.race_id not in [r.race_id for r in after.races]:
        return []
    index = [r.race_id for r in after.races].index(target.race_id)
    mean, cov = before.predict(circuit, season, practice_wear=practice_wear(target))
    laps = annotate(target)
    rows = []
    for i, name in enumerate(before.names):
        if not name.startswith("slope"):
            continue
        compound = name.removeprefix("slope_")
        if (laps["compound"] == compound).sum() < MIN_SLOPE_LAPS:
            continue
        # The measurement has an error of its own, so the interval must allow for both.
        measured_var = float(after.race_cov[index][i, i])
        rows.append(
            {
                "compound": compound,
                "predicted": float(mean[i]),
                "sd": float(np.sqrt(cov[i, i])),
                "measured": float(after.race_mean[index][i]),
                "measured_sd": float(np.sqrt(measured_var)),
            }
        )
    return rows


def _forecast(
    view: TrainingView, setup: RaceSetup, truth: pd.DataFrame, seed: int
) -> list[dict[str, Any]]:
    """Before the race: nobody's plan is known, and neither are the Safety Cars."""
    plans = field_plans(setup, clean_air_costs(setup, seed))
    result = Simulator(setup, seed).run(plans, BLOCKS * BLOCK)
    ran = ~np.isnan(result.time)
    places = len(setup.rules.points)
    grid = np.array([c.grid for c in setup.cars], dtype=float)
    simple = GridForecast(view.races, places)
    podium, points = simple.probability("podium", grid), simple.probability("points", grid)
    finishes, completed = truth["finish"].to_dict(), truth["finished"].to_dict()
    rows = []
    for i, car in enumerate(setup.cars):
        finish = int(finishes[car.number])
        finished = bool(completed[car.number])
        rows.append(
            {
                "code": car.code, "grid": car.grid, "finish": finish,
                "finished": finished,
                "expected": float(result.position[i].mean()),
                "median": float(np.median(result.position[i])),
                "podium": float(((result.position[i] <= 3) & ran[i]).mean()),
                "points": float(((result.position[i] <= places) & ran[i]).mean()),
                "grid_podium": float(podium[i]), "grid_points": float(points[i]),
                "got_podium": bool(finish <= 3 and finished),
                "got_points": bool(finish <= places and finished),
                "hits": {str(q): interval_hit(result.position[i], finish, q) for q in LEVELS},
            }
        )  # fmt: skip
    return rows


def real_events(race: RaceTables, laps: int) -> tuple[Event, ...]:
    """The neutralisations that happened, for hindsight simulations."""
    found = []
    for p in race.track_status.to_dict("records"):
        if p["status"] not in ("sc", "vsc", "red"):
            continue
        start = min(int(p["lap_start"]), laps)
        found.append(Event(p["status"], start, max(1, int(p["lap_end"]) - int(p["lap_start"]))))
    return tuple(found)


def _replay(
    target: RaceTables, setup: RaceSetup, truth: pd.DataFrame, seed: int
) -> list[dict[str, Any]]:
    """The real plans and Safety Cars, driven by models that have not seen the race."""
    known = setup.with_changes(events=real_events(target, setup.laps), random_neutralisations=False)
    result = Simulator(known, seed).run(actual_strategies(target, setup), BLOCKS * BLOCK)
    finishes, completed = truth["finish"].to_dict(), truth["finished"].to_dict()
    rows = []
    for i, car in enumerate(setup.cars):
        finish = int(finishes[car.number])
        rows.append(
            {
                "code": car.code, "grid": car.grid, "finish": finish,
                "finished": bool(completed[car.number]),
                "median": float(np.median(result.position[i])),
                "hits": {str(q): interval_hit(result.position[i], finish, q) for q in LEVELS},
            }
        )  # fmt: skip
    return rows


def judge_setup(target: RaceTables, setup: RaceSetup, after: LapTimeModel) -> RaceSetup:
    """The race as it turned out: real tyre wear, real pace, real Safety Cars."""
    models: FittedModels = setup.models
    measured = race_paces(target, after)["pace"].to_dict()
    cars = tuple(replace(c, pace=float(measured.get(c.number, c.pace))) for c in setup.cars)
    middle = float(np.median([c.pace for c in cars]))
    known = replace(
        models,
        laptime=after.known_race(target.race_id),
        pace=replace(models.pace, residual_sd=KNOWN_PACE_SD),
        hindsight=True,
    )
    return setup.with_changes(
        models=known,
        cars=tuple(replace(c, pace=c.pace - middle) for c in cars),
        events=real_events(target, setup.laps),
        random_neutralisations=False,
    )


def _strategies(
    view: TrainingView,
    target: RaceTables,
    setup: RaceSetup,
    after: LapTimeModel,
    seed: int,
    slots: Sequence[int],
) -> list[dict[str, Any]]:
    """Plans chosen before the race, judged by what the tyres and Safety Cars really did."""
    if target.race_id not in [r.race_id for r in after.races]:
        return []
    costs = clean_air_costs(setup, seed)
    field = field_plans(setup, costs)
    options = candidates(setup, costs)
    before = Simulator(setup, seed)
    real = actual_strategies(target, setup)
    judge = Simulator(judge_setup(target, setup, after), seed)
    simple = {
        "one_stop": fixed_one_stop(setup.laps, setup.rules),
        "usual": usual_strategy(view.races, setup.circuit, setup.laps, setup.rules),
    }
    truth = classification(target).set_index("driver_number")
    rows = []
    for slot in slots:
        if slot > len(setup.cars):
            continue
        car = slot - 1
        ranking = rank_strategies(before, car, options, field, Objective("position"))
        plans: dict[str, Strategy] = {
            "engine": ranking.best.strategy, "team": real[car], **simple,
        }  # fmt: skip
        judged = {}
        for name, plan in plans.items():
            others = [*real[:car], plan, *real[car + 1 :]]
            result = judge.run(others, JUDGE_BLOCKS * BLOCK)
            time = result.time[car]
            judged[name] = {
                "plan": plan.label(),
                "stops": [s.lap for s in plan.stops],
                "position": float(result.position[car].mean()),
                "time": float(np.nanmean(time)),
            }
        number = setup.cars[car].number
        rows.append(
            {
                "code": setup.cars[car].code, "grid": slot,
                "finished": bool(truth.loc[number, "finished"]),
                "too_close": ranking.too_close,
                "plans": judged,
            }
        )  # fmt: skip
    return rows


def stored_result(folder: Path, race_id: str) -> dict[str, Any] | None:
    """An earlier result of the current version, if there is one."""
    path = folder / f"{race_id}.json"
    if not path.exists():
        return None
    result: dict[str, Any] = json.loads(path.read_text())
    return result if result.get("version") == VERSION else None


def save_result(folder: Path, result: dict[str, Any]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{result['race_id']}.json"
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps(result, indent=1))
    partial.replace(path)
