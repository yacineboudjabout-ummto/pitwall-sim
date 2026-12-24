"""Time lost by a pit stop, per circuit and track status, with a tail of slow stops."""

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from pitwall.data.schema import RaceTables
from pitwall.models.clean import annotate
from pitwall.models.laptime import LapTimeModel

Array = NDArray[np.float64]
STATUSES = ("green", "vsc", "sc")
# A stationary time above this is a slow stop: a stuck wheel, a new front wing, a queue.
SLOW_STOP_S = 4.5
PLAUSIBLE_LOSS_S = (3.0, 60.0)
LONGEST_STOP_S = 40.0
MIN_OTHERS = 4
MIN_TIMED_STOPS = 20
# Published stationary times are used alone once there are this many, about three races' worth.
ENOUGH_PUBLISHED = 80
# Stands in for the median stationary time where none was published. It cancels out: only the
# difference to a median stop is ever used.
NOMINAL_STOP_S = 2.5
_ISSUED = re.compile(r"\d+ SECOND TIME PENALTY FOR CAR (\d+)")


@dataclass(frozen=True)
class PitLossModel:
    # Green-flag loss with a stop of median length, in seconds: posterior mean and sd.
    circuits: dict[str, tuple[float, float]]
    overall: tuple[float, float]
    # Spread between races at one circuit, and between stops of one race.
    race_sd: float
    stop_sd: float
    # Loss relative to green, as (median, sd).
    ratio: dict[str, tuple[float, float]]
    # Stationary time: log-normal body, exponential excess for the slow share.
    stationary_median: float
    stationary_log_sd: float
    slow_share: float
    slow_excess_mean: float
    stops_used: int

    def base(self, circuit: str) -> tuple[float, float]:
        return self.circuits.get(circuit, self.overall)

    def sample_race_base(self, circuit: str, size: int, rng: np.random.Generator) -> Array:
        """One green-flag loss per simulated race, before the luck of single stops."""
        mean, sd = self.base(circuit)
        draw = rng.normal(mean, np.hypot(sd, self.race_sd), size=size)
        return np.asarray(np.maximum(draw, PLAUSIBLE_LOSS_S[0]))

    def sample_delay(self, size: int | tuple[int, ...], rng: np.random.Generator) -> Array:
        """Extra time of a stop compared with a median one. Mostly small, sometimes long."""
        body = self.stationary_median * np.exp(rng.normal(0.0, self.stationary_log_sd, size=size))
        slow = rng.random(size=size) < self.slow_share
        excess = rng.exponential(self.slow_excess_mean, size=size)
        total = np.where(slow, SLOW_STOP_S + excess, body)
        return np.asarray(np.minimum(total, LONGEST_STOP_S) - self.stationary_median)


def penalised_stops(race: RaceTables) -> set[tuple[int, int]]:
    """(driver, lap) of the first stop after each time penalty, where it was probably served."""
    found = set()
    stops = race.pit_stops[race.pit_stops["kind"] == "stop"].dropna(subset=["time"])
    for message in race.race_control.to_dict("records"):
        text = message["message"]
        issued = _ISSUED.search(text)
        if issued is None or "PENALTY SERVED" in text:
            continue
        own = stops[
            (stops["driver_number"] == int(issued[1])) & (stops["time"] > message["time"])
        ].sort_values("time")
        if len(own):
            found.add((int(issued[1]), int(own["lap"].iloc[0])))
    return found


def stop_losses(race: RaceTables, model: LapTimeModel) -> pd.DataFrame:
    """Time lost from the in-lap to the out-lap, compared with cars that did not stop.

    Both sides are first corrected for tyres, fuel and pace. Comparing with the rest of the field
    makes the number meaningful under a Safety Car too, when everybody is slow.

    Under a VSC the loss is read on the first lap back at racing speed. Gaps are stretched in
    seconds while everyone is slow, so stopping at the out-lap would overstate the cost.
    """
    laps = annotate(race)
    excess = (laps["lap_time_s"] - model.expected(laps)).rename("excess")
    table = laps.assign(excess=excess).pivot(index="driver_number", columns="lap", values="excess")
    state = laps.set_index(["driver_number", "lap"])["track_status"].to_dict()
    visits: dict[int, set[int]] = {}
    for visit in race.pit_stops.to_dict("records"):
        visits.setdefault(int(visit["driver_number"]), set()).add(int(visit["lap"]))
    served = penalised_stops(race)
    rows = []
    for stop in race.pit_stops[race.pit_stops["kind"] == "stop"].to_dict("records"):
        number, lap = int(stop["driver_number"]), int(stop["lap"])
        if lap < 2 or number not in table.index:
            continue
        if stop["track_status"] == "red" or (number, lap) in served:
            continue
        last = lap + 1
        while state.get((number, last)) == "vsc":
            last += 1
        window = list(range(lap, last + 1))
        if last not in table.columns:
            continue
        near = set(range(lap - 1, last + 1))
        if near & (visits[number] - {lap}):
            continue
        others = [d for d in table.index if not near & visits.get(int(d), set())]
        field = table.loc[others, window].dropna()
        if len(field) < MIN_OTHERS:
            continue
        loss = float(table.loc[number, window].sum(skipna=False) - field.sum(axis=1).median())
        status = stop["track_status"] if stop["track_status"] in STATUSES else "green"
        rows.append(
            {
                "race_id": race.race_id,
                "circuit": str(race.races["circuit"].iloc[0]),
                "status": status,
                "loss_s": loss,
                "stationary_s": stop["stationary_time_s"],
                "lane_s": stop["lane_time_s"],
            }
        )
    frame = pd.DataFrame(
        rows, columns=["race_id", "circuit", "status", "loss_s", "stationary_s", "lane_s"]
    ).astype({"loss_s": "float64", "stationary_s": "float64", "lane_s": "float64"})
    return frame[frame["loss_s"].between(*PLAUSIBLE_LOSS_S)].reset_index(drop=True)


def _stationary_times(losses: pd.DataFrame) -> Array:
    """Stationary times, or an estimate from the pit lane where too few were published.

    OpenF1 has them from Austin 2024 on. Before that, a stop is judged by how much longer the car
    spent in the lane than the median car of its race.
    """
    known = losses["stationary_s"].dropna()
    if len(known) >= ENOUGH_PUBLISHED:
        return np.asarray(known, dtype=np.float64)
    usual = losses.groupby("race_id")["lane_s"].transform("median")
    estimate = (NOMINAL_STOP_S + losses["lane_s"] - usual).dropna()
    return np.asarray(np.maximum(estimate, 1.0), dtype=np.float64)


def _robust_sd(values: Array) -> float:
    return 1.4826 * float(np.median(np.abs(values - np.median(values))))


def fit_pit_loss(losses: pd.DataFrame) -> PitLossModel:
    """Fit on the rows of `stop_losses` for all training races."""
    green = losses[losses["status"] == "green"]
    if green["race_id"].nunique() < 2:
        raise ValueError("Need green-flag pit stops from at least two races.")
    still = _stationary_times(losses)
    body = still[still <= SLOW_STOP_S]
    tail = still[still > SLOW_STOP_S]
    if len(body) >= MIN_TIMED_STOPS:
        median, log_sd = float(np.median(body)), _robust_sd(np.log(body))
        share = len(tail) / len(still)
        excess = float(np.minimum(tail - SLOW_STOP_S, LONGEST_STOP_S).mean()) if len(tail) else 0.0
    else:
        raise ValueError("Need at least 20 pit stops with a time.")

    # Remove the luck of the stop itself where it is known. Elsewhere the race median copes.
    usual = green["loss_s"] - (green["stationary_s"] - median).fillna(0.0)
    by_race = pd.DataFrame(
        {
            "circuit": green.groupby("race_id")["circuit"].first(),
            "loss": usual.groupby(green["race_id"]).median(),
        }
    )
    within = by_race["loss"] - by_race.groupby("circuit")["loss"].transform("mean")
    repeats = len(by_race) - by_race["circuit"].nunique()
    race_var = float((within**2).sum() / repeats) if repeats else 1.0
    race_var = max(race_var, 0.05)
    means = by_race.groupby("circuit")["loss"].agg(["mean", "size"])
    centre = float(means["mean"].mean())
    between = float(means["mean"].var(ddof=1)) if len(means) > 1 else 4.0
    circuit_var = max(between - race_var * float((1.0 / means["size"]).mean()), 0.25)

    fitted: dict[str, tuple[float, float]] = {}
    for circuit, row in means.iterrows():
        precision = row["size"] / race_var + 1.0 / circuit_var
        value = (row["mean"] * row["size"] / race_var + centre / circuit_var) / precision
        fitted[str(circuit)] = (float(value), float(np.sqrt(1.0 / precision)))
    overall = (centre, float(np.sqrt(circuit_var * (1.0 + 1.0 / len(means)))))

    spread = usual - usual.groupby(green["race_id"]).transform("median")
    ratio = {"green": (1.0, 0.0)}
    for status in ("vsc", "sc"):
        own = losses[losses["status"] == status]
        relative = np.array(
            [r["loss_s"] / fitted.get(r["circuit"], overall)[0] for r in own.to_dict("records")]
        )
        if len(relative) >= 10:
            ratio[status] = (float(np.median(relative)), _robust_sd(relative))
    return PitLossModel(
        circuits=fitted,
        overall=overall,
        race_sd=float(np.sqrt(race_var)),
        stop_sd=_robust_sd(spread.to_numpy(dtype=float)),
        ratio=ratio,
        stationary_median=median,
        stationary_log_sd=log_sd,
        slow_share=share,
        slow_excess_mean=excess,
        stops_used=len(losses),
    )
