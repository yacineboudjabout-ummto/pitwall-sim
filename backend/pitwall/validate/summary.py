"""Turn the results of single races into averages with honest error bars."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from pitwall.validate.metrics import Mean, mean_over_races

Result = dict[str, Any]
RIVALS = {"team": "the team's own plan", "one_stop": "one stop at half distance",
          "usual": "the usual plan at the circuit"}  # fmt: skip
Z95 = 1.96


def tested(results: Sequence[Result]) -> list[Result]:
    return [r for r in results if "skipped" not in r]


def verdict(difference: Mean, better_when_negative: bool = True) -> str:
    """One rule for every comparison: zero must lie outside the 95% interval."""
    if not np.isfinite(difference.se) or abs(difference.value) <= Z95 * difference.se:
        return "no clear difference"
    return "better" if (difference.value < 0) == better_when_negative else "worse"


def average(results: Sequence[Result], pick: Callable[[Result], float | None]) -> Mean:
    values = [pick(r) for r in results]
    return mean_over_races([v for v in values if v is not None])


def _cars(
    section: str, value: Callable[[Result], float], only_finished: bool = False
) -> Callable[[Result], float | None]:
    def pick(result: Result) -> float | None:
        rows = [c for c in result[section] if c["finished"] or not only_finished]
        return float(np.mean([value(c) for c in rows])) if rows else None

    return pick


@dataclass(frozen=True)
class Comparison:
    engine: Mean
    rival: Mean
    difference: Mean


def compare(
    results: Sequence[Result],
    engine: Callable[[Result], float | None],
    rival: Callable[[Result], float | None],
) -> Comparison:
    """Differences are taken race by race, which removes how hard each race was to predict."""

    def difference(result: Result) -> float | None:
        a, b = engine(result), rival(result)
        return None if a is None or b is None else a - b

    return Comparison(
        average(results, engine), average(results, rival), average(results, difference)
    )


def lap_time(results: Sequence[Result], rival: str) -> Comparison:
    return compare(results, lambda r: r["laps_mae"]["engine"], lambda r: r["laps_mae"][rival])


def position_error(results: Sequence[Result], section: str, only_finished: bool) -> Comparison:
    return compare(
        results,
        _cars(section, lambda c: abs(c["median"] - c["finish"]), only_finished),
        _cars(section, lambda c: abs(c["grid"] - c["finish"]), only_finished),
    )


def brier_scores(results: Sequence[Result], what: str) -> Comparison:
    return compare(
        results,
        _cars("forecast", lambda c: (c[what] - c[f"got_{what}"]) ** 2),
        _cars("forecast", lambda c: (c[f"grid_{what}"] - c[f"got_{what}"]) ** 2),
    )


def coverage(results: Sequence[Result], section: str, level: float) -> Mean:
    return average(results, _cars(section, lambda c: c["hits"][str(level)]))


def wear_coverage(results: Sequence[Result], z: float) -> Mean:
    """Share of measured wear inside its predicted interval, one average per race."""

    def pick(result: Result) -> float | None:
        rows = result["wear"]
        inside = [abs(w["measured"] - w["predicted"]) <= z * w["sd"] for w in rows]
        return float(np.mean(inside)) if rows else None

    return average(results, pick)


def wear_bias(results: Sequence[Result]) -> Mean:
    return average(
        results,
        lambda r: (
            float(np.mean([w["measured"] - w["predicted"] for w in r["wear"]]))
            if r["wear"]
            else None
        ),
    )


def wear_correlation(results: Sequence[Result]) -> tuple[float, float]:
    """Between predicted and measured wear over races, and its standard error.

    Wear is first averaged over a race's compounds, because a race wears them all alike.
    """
    pairs = [
        (np.mean([w["predicted"] for w in r["wear"]]), np.mean([w["measured"] for w in r["wear"]]))
        for r in results
        if r["wear"]
    ]
    if len(pairs) < 4:
        return float("nan"), float("nan")
    x, y = np.array(pairs).T
    value = float(np.corrcoef(x, y)[0, 1])
    return value, float((1.0 - value**2) / np.sqrt(len(pairs) - 3))


def strategy_gain(results: Sequence[Result], rival: str, unit: str) -> Mean:
    """Engine minus rival, judged after the race. Negative means the engine's plan was better."""

    def pick(result: Result) -> float | None:
        rows = [
            c["plans"]["engine"][unit] - c["plans"][rival][unit]
            for c in result["strategy"]
            if rival != "team" or c["finished"]
        ]
        return float(np.mean(rows)) if rows else None

    return average(results, pick)


@dataclass(frozen=True)
class StopLaps:
    cars: int
    same_count: float
    engine_stops: float
    team_stops: float
    # First stop, engine minus team, over all cars that stopped, and its typical size.
    first_stop_shift: Mean
    first_stop_error: float
    baseline_first_stop_error: float
    too_close: float


def stop_laps(results: Sequence[Result]) -> StopLaps:
    rows = [(r, c) for r in results for c in r["strategy"] if c["finished"]]
    pairs = [(c["plans"]["engine"]["stops"], c["plans"]["team"]["stops"]) for _, c in rows]
    simple = [c["plans"]["one_stop"]["stops"] for _, c in rows]
    both = [(e[0], t[0], s[0]) for (e, t), s in zip(pairs, simple, strict=True) if e and t and s]

    def shift(result: Result) -> float | None:
        own = [
            c["plans"]["engine"]["stops"][0] - c["plans"]["team"]["stops"][0]
            for c in result["strategy"]
            if c["finished"] and c["plans"]["engine"]["stops"] and c["plans"]["team"]["stops"]
        ]
        return float(np.mean(own)) if own else None

    return StopLaps(
        cars=len(rows),
        same_count=float(np.mean([len(e) == len(t) for e, t in pairs])),
        engine_stops=float(np.mean([len(e) for e, _ in pairs])),
        team_stops=float(np.mean([len(t) for _, t in pairs])),
        first_stop_shift=average(results, shift),
        first_stop_error=float(np.mean([abs(e - t) for e, t, _ in both])),
        baseline_first_stop_error=float(np.mean([abs(s - t) for _, t, s in both])),
        too_close=float(np.mean([c["too_close"] for _, c in rows])),
    )
