"""Hierarchical lap-time model with a closed-form Gaussian posterior. See docs/MODEL.md.

Within race r, for driver d on lap L with compound c at tyre age a:

    time = pace[r,d] + trend[r] * L + offset[r,c] + wear[r,c](a) + dirty_air[r] * closeness + noise

`pace` has a flat prior and is removed by centring each driver's laps. Every other parameter is
a race-level vector theta[r] = M[r] phi + circuit[k] + race[r], where phi holds global effects
and the two random effects have variances estimated from the data by EM.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from pitwall.config import nominations
from pitwall.data.schema import DRY_COMPOUNDS
from pitwall.models.clean import TEMPERATURE_REFERENCE_C

Array = NDArray[np.float64]

FORMS = ("none", "linear", "quadratic", "cliff")
# Age at which the "cliff" form changes slope. Chosen by held-out error, see selection.py.
KNOTS = {"SOFT": 12.0, "MEDIUM": 18.0, "HARD": 25.0}
DIRTY_AIR_RANGE_S = 3.0
# Optional shared effects on wear. Off by default: none clearly lowered the error on the next
# race (scripts/compare_models.py, docs/MODEL.md). Practice long runs came closest, in 2026.
AVAILABLE_COVARIATES = ("practice", "heat", "softness")
DEFAULT_COVARIATES: tuple[str, ...] = ()
# Stands in where a weekend has too few long runs, so that they change nothing.
USUAL_PRACTICE_WEAR = 0.05
# C-number each label has at a middle-of-the-range event.
USUAL_COMPOUND = {"HARD": 2, "MEDIUM": 3, "SOFT": 4}
EM_STEPS = 80
MIN_LAPS_PER_RACE = 100
# Prior scale of the global effects, in the units of each parameter. Deliberately wide.
GLOBAL_SCALE = {"trend": 0.1, "offset": 2.0, "slope": 0.2, "extra": 0.2, "dirty_air": 2.0}
# With few races the spread between them cannot be measured, and its estimate collapses to zero.
# It is therefore pulled toward this share of the global scale, with the weight of a few races.
# The share is close to what 2023 to 2025 shows.
USUAL_SPREAD = 0.1
SPREAD_WEIGHT = 4.0
# Prior scale of each effect on wear. Practice wear is itself in seconds per lap.
COVARIATE_SCALE = {"practice": 1.0, "heat": 0.05, "softness": 0.05}
# Extra one-sided slope uncertainty per lap beyond the oldest tyre seen, as a share of the slope.
BEYOND_DATA_SLOPE_SD = 0.5


def parameter_names(form: str) -> tuple[str, ...]:
    names = ["trend", "dirty_air", "offset_SOFT", "offset_HARD"]
    if form != "none":
        names += [f"slope_{c}" for c in DRY_COMPOUNDS]
    if form in ("quadratic", "cliff"):
        names += [f"extra_{c}" for c in DRY_COMPOUNDS]
    return tuple(names)


def extra_basis(form: str, compound: str, age: Array) -> Array:
    """Second wear term: curvature, or the part of the age beyond the knot."""
    if form == "quadratic":
        return age**2 / 20.0
    return np.maximum(0.0, age - KNOTS[compound])


def closeness(gap_s: Array) -> Array:
    """1 right behind another car, falling to 0 at DIRTY_AIR_RANGE_S."""
    return np.clip(1.0 - gap_s / DIRTY_AIR_RANGE_S, 0.0, 1.0)


def design(laps: pd.DataFrame, form: str) -> Array:
    age = laps["age"].to_numpy(dtype=float)
    compound = laps["compound"].to_numpy(dtype=object)
    columns = [
        laps["lap"].to_numpy(dtype=float),
        closeness(laps["gap_ahead_s"].to_numpy(dtype=float)),
        (compound == "SOFT").astype(float),
        (compound == "HARD").astype(float),
    ]
    if form != "none":
        columns += [age * (compound == c) for c in DRY_COMPOUNDS]
    if form in ("quadratic", "cliff"):
        columns += [extra_basis(form, c, age) * (compound == c) for c in DRY_COMPOUNDS]
    return np.column_stack(columns)


def _centre(values: Array, groups: NDArray[np.intp]) -> Array:
    counts = np.bincount(groups).astype(float)
    if values.ndim == 1:
        return np.asarray(values - (np.bincount(groups, values) / counts)[groups])
    return np.column_stack([_centre(column, groups) for column in values.T])


@dataclass(frozen=True)
class RaceInfo:
    race_id: str
    season: int
    circuit: str
    track_temp_c: float
    practice_wear: float = float("nan")


@dataclass(frozen=True)
class LapTimeModel:
    form: str
    covariates: tuple[str, ...]
    names: tuple[str, ...]
    races: tuple[RaceInfo, ...]
    circuits: tuple[str, ...]
    # Posterior of [phi, circuit effects].
    mean: Array
    cov: Array
    circuit_var: Array
    race_var: Array
    # Posterior of each race's own parameters, for describing races that were in the data.
    race_mean: Array
    race_cov: Array
    # Lap-to-lap noise and stint-to-stint spread, in seconds.
    noise_sd: float
    stint_sd: float
    max_age: dict[str, float]

    def known_race(self, race_id: str) -> "LapTimeModel":
        """A model that predicts the parameters measured in one race of the training data.

        This is hindsight. It serves to judge a plan after the race, never to choose one.
        """
        index = [r.race_id for r in self.races].index(race_id)
        p, q = len(self.names), len(self.names) + len(self.covariates)
        mean, cov = np.zeros(q), np.zeros((q, q))
        mean[:p], cov[:p, :p] = self.race_mean[index], self.race_cov[index]
        nothing = np.zeros(p)
        return replace(self, circuits=(), mean=mean, cov=cov, circuit_var=nothing, race_var=nothing)

    def predict(
        self,
        circuit: str,
        season: int,
        track_temp_c: float | None = None,
        practice_wear: float = float("nan"),
    ) -> tuple[Array, Array]:
        """Mean and covariance of the parameters of a new race at a circuit."""
        p = len(self.names)
        temp = self.circuit_temperature(circuit) if track_temp_c is None else track_temp_c
        race = RaceInfo("", season, circuit, temp, practice_wear)
        rows = _second_level(self.names, race, self.covariates)
        q = rows.shape[1]
        mapping = np.zeros((p, len(self.mean)))
        mapping[:, :q] = rows
        extra = self.race_var.copy()
        if circuit in self.circuits:
            start = q + p * self.circuits.index(circuit)
            mapping[:, start : start + p] = np.eye(p)
        else:
            extra = extra + self.circuit_var
        return mapping @ self.mean, mapping @ self.cov @ mapping.T + np.diag(extra)

    def _own_effects(self, laps: pd.DataFrame) -> tuple[Array, "pd.Series[float]"]:
        """A training race's parameters, and the lap time explained by everything but pace."""
        race_id = str(laps["race_id"].iloc[0])
        theta = self.race_mean[[r.race_id for r in self.races].index(race_id)]
        return theta, pd.Series(design(laps, self.form) @ theta, index=laps.index)

    def driver_pace(self, laps: pd.DataFrame) -> "pd.Series[float]":
        """Lap time of each driver before tyres, fuel and traffic, from the usable laps.

        `laps` is the output of `annotate` for a race in the training data. Drivers without a
        usable lap are missing.
        """
        usable = (
            (laps["track_status"] == "green")
            & ~laps["is_in_lap"].astype(bool)
            & ~laps["is_out_lap"].astype(bool)
            & (laps["lap"] > 1)
        )
        rest = (laps["lap_time_s"] - self._own_effects(laps)[1])[usable]
        pace: pd.Series[float] = rest.groupby(laps["driver_number"]).median().dropna()
        return pace

    def expected(self, laps: pd.DataFrame) -> "pd.Series[float]":
        """Expected clear-air time of each lap. NaN for drivers without a usable lap."""
        theta, effects = self._own_effects(laps)
        dirty = closeness(laps["gap_ahead_s"].to_numpy(dtype=float))
        clear: pd.Series[float] = (
            laps["driver_number"].map(self.driver_pace(laps)).astype("float64")
            + effects
            - theta[self.names.index("dirty_air")] * dirty
        )
        return clear

    def circuit_temperature(self, circuit: str) -> float:
        own = [r.track_temp_c for r in self.races if r.circuit == circuit]
        return float(np.mean(own or [r.track_temp_c for r in self.races]))

    def draws(
        self,
        circuit: str,
        season: int,
        size: int,
        rng: np.random.Generator,
        track_temp_c: float | None = None,
        practice_wear: float = float("nan"),
    ) -> "ParameterDraws":
        mean, cov = self.predict(circuit, season, track_temp_c, practice_wear)
        values = rng.multivariate_normal(mean, cov, size=size, method="eigh")
        stretch = np.abs(rng.normal(0.0, BEYOND_DATA_SLOPE_SD, size=size))
        return ParameterDraws(self.form, self.names, values, stretch, self.max_age)


@dataclass(frozen=True)
class ParameterDraws:
    """Plausible parameter sets for one race. Each row is one draw."""

    form: str
    names: tuple[str, ...]
    values: Array
    stretch: Array
    max_age: dict[str, float]

    def get(self, name: str) -> Array:
        if name == "offset_MEDIUM" or name not in self.names:
            return np.zeros(len(self.values))
        return np.asarray(self.values[:, self.names.index(name)])

    def wear(self, compound: str, max_age: int) -> Array:
        """Seconds lost to tyre age, shaped (draws, max_age + 1). Never falls with age.

        Teams stop before tyres fail, so ages beyond the data are only seen on tyres that
        lasted. There, wear is allowed to grow faster than the fit says, but not slower.
        """
        ages = np.arange(max_age + 1, dtype=float)
        loss = self.get(f"slope_{compound}")[:, None] * ages
        if self.form in ("quadratic", "cliff"):
            basis = extra_basis(self.form, compound, ages)
            loss = loss + self.get(f"extra_{compound}")[:, None] * basis
        steps = np.maximum(0.0, np.diff(loss, axis=1))
        seen = max(1, int(self.max_age.get(compound, max_age)))
        usual = max(1, min(seen, max_age))
        typical = steps[:, :usual].mean(axis=1, keepdims=True)
        beyond = np.maximum(0.0, ages[1:] - seen)
        steps = steps + self.stretch[:, None] * typical * np.minimum(beyond, 20.0) / 10.0
        start = np.zeros((len(loss), 1))
        return np.concatenate([start, np.cumsum(steps, axis=1)], axis=1)


def _second_level(names: Sequence[str], race: RaceInfo, covariates: Sequence[str]) -> Array:
    """Map global effects to race parameters: one mean each, plus the covariates' effect on wear."""
    columns = [np.eye(len(names))]
    compounds = nominations().get((race.season, race.circuit), USUAL_COMPOUND)
    for covariate in covariates:
        column = np.zeros((len(names), 1))
        for i, name in enumerate(names):
            if not name.startswith("slope"):
                continue
            if covariate == "practice":
                seen = race.practice_wear
                column[i] = seen - USUAL_PRACTICE_WEAR if np.isfinite(seen) else 0.0
            elif covariate == "heat":
                column[i] = (race.track_temp_c - TEMPERATURE_REFERENCE_C) / 10.0
            else:
                label = name.removeprefix("slope_")
                column[i] = compounds[label] - USUAL_COMPOUND[label]
        columns.append(column)
    return np.hstack(columns)


@dataclass(frozen=True)
class _RaceStats:
    info: RaceInfo
    precision: Array
    weighted: Array
    noise_var: float
    stint_var: float


def _race_statistics(laps: pd.DataFrame, form: str) -> _RaceStats:
    first = laps.iloc[0]
    drivers = np.unique(laps["driver_number"], return_inverse=True)[1]
    x = _centre(design(laps, form), drivers)
    y = _centre(laps["lap_time_s"].to_numpy(dtype=float), drivers)
    beta = np.linalg.lstsq(x, y, rcond=None)[0]
    residual = y - x @ beta
    used = int(drivers.max()) + 1 + int(np.linalg.matrix_rank(x))
    freedom = max(1, len(y) - used)
    total_var = float(residual @ residual) / freedom

    # Laps of a stint share a driver, a set and a plan, so they are not independent evidence.
    # The design effect shrinks their weight accordingly.
    stints = laps.groupby(["driver_number", "stint"]).ngroup().to_numpy()
    sizes = np.bincount(stints).astype(float)
    means = np.bincount(stints, residual) / sizes
    between = float(np.average(means**2, weights=sizes)) - total_var / float(sizes.mean())
    stint_var = float(np.clip(between, 0.0, 0.9 * total_var))
    typical = float((sizes**2).sum() / sizes.sum())
    effect = 1.0 + (typical - 1.0) * stint_var / total_var
    scale = total_var * effect
    info = RaceInfo(
        str(first["race_id"]),
        int(first["season"]),
        str(first["circuit"]),
        float(first["track_temp_c"]),
        float(first["practice_wear"]),
    )
    return _RaceStats(info, x.T @ x / scale, x.T @ y / scale, total_var - stint_var, stint_var)


def fit_laptime(
    laps: pd.DataFrame, form: str = "linear", covariates: Sequence[str] = DEFAULT_COVARIATES
) -> LapTimeModel:
    """Fit on the output of `clean_laps`."""
    if form not in FORMS:
        raise ValueError(f"Unknown form {form!r}. Choose from {FORMS}.")
    if unknown := set(covariates) - set(AVAILABLE_COVARIATES):
        raise ValueError(f"Unknown covariates {unknown}. Choose from {AVAILABLE_COVARIATES}.")
    names = parameter_names(form)
    p = len(names)
    stats = [
        _race_statistics(group, form)
        for _, group in laps.groupby("race_id", sort=True)
        if len(group) >= MIN_LAPS_PER_RACE
    ]
    if not stats:
        raise ValueError(f"No race has {MIN_LAPS_PER_RACE} usable laps.")
    circuits = tuple(sorted({s.info.circuit for s in stats}))
    q = p + len(covariates)
    size = q + p * len(circuits)
    maps = []
    for s in stats:
        b = np.zeros((p, size))
        b[:, :q] = _second_level(names, s.info, covariates)
        start = q + p * circuits.index(s.info.circuit)
        b[:, start : start + p] = np.eye(p)
        maps.append(b)

    scale = np.array([GLOBAL_SCALE[n.split("_")[0]] if n != "dirty_air" else 2.0 for n in names])
    prior_global = np.append(scale, np.array([COVARIATE_SCALE[c] for c in covariates])) ** 2
    usual_var = (USUAL_SPREAD * scale) ** 2
    race_var, circuit_var = (0.3 * scale) ** 2, (0.3 * scale) ** 2
    mean, cov = np.zeros(size), np.eye(size)
    race_mean = np.zeros((len(stats), p))
    race_cov = np.zeros((len(stats), p, p))
    for _ in range(EM_STEPS):
        prior = np.concatenate([prior_global, np.tile(circuit_var, len(circuits))])
        precision = np.diag(1.0 / prior)
        weighted = np.zeros(size)
        inner = []
        for s, b in zip(stats, maps, strict=True):
            # Integrate the race effect out of this race's evidence.
            c = np.linalg.inv(s.precision + np.diag(1.0 / race_var))
            inner.append(c)
            shrink = np.eye(p) - s.precision @ c
            precision += b.T @ (shrink @ s.precision) @ b
            weighted += b.T @ (shrink @ s.weighted)
        cov = np.linalg.inv(precision)
        cov = (cov + cov.T) / 2.0
        mean = cov @ weighted

        squares = np.zeros(p)
        for i, (s, b, c) in enumerate(zip(stats, maps, inner, strict=True)):
            centre = b @ mean
            effect = c @ (s.weighted - s.precision @ centre)
            race_mean[i] = centre + effect
            gain = c @ s.precision @ b
            race_cov[i] = (
                c + (np.eye(p) - c @ s.precision) @ b @ cov @ b.T @ (np.eye(p) - c @ s.precision).T
            )
            squares += effect**2 + np.diag(c) + ((gain @ cov) * gain).sum(axis=1)
        race_var = (squares + SPREAD_WEIGHT * usual_var) / (len(stats) + SPREAD_WEIGHT)
        if len(circuits) > 1:
            block = mean[q:].reshape(len(circuits), p)
            spread = np.diag(cov)[q:].reshape(len(circuits), p)
            total = (block**2 + spread).sum(axis=0) + SPREAD_WEIGHT * usual_var
            circuit_var = total / (len(circuits) + SPREAD_WEIGHT)

    return LapTimeModel(
        form=form,
        covariates=tuple(covariates),
        names=names,
        races=tuple(s.info for s in stats),
        circuits=circuits,
        mean=mean,
        cov=cov,
        circuit_var=circuit_var,
        race_var=race_var,
        race_mean=race_mean,
        race_cov=race_cov,
        noise_sd=float(np.sqrt(np.median([s.noise_var for s in stats]))),
        stint_sd=float(np.sqrt(np.median([s.stint_var for s in stats]))),
        max_age={str(c): float(np.percentile(g["age"], 98)) for c, g in laps.groupby("compound")},
    )
