"""Choose the tyre-wear form by its error on stints the fit never saw."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from pitwall.models.laptime import DEFAULT_COVARIATES, FORMS, LapTimeModel, design, fit_laptime

KEYS = ["race_id", "driver_number"]
STINT = [*KEYS, "stint"]


@dataclass(frozen=True)
class FormScore:
    form: str
    # Mean absolute error in seconds, averaged over races.
    mae: float
    # Difference to the best form with its standard error, paired by race.
    worse_by: float
    worse_by_se: float


def assign_folds(laps: pd.DataFrame, folds: int, seed: int) -> "pd.Series[int]":
    """Fold per lap, constant within a stint. Fold -1 is never held out.

    A driver's only stint always stays in training, or nothing would tell the driver's pace.
    """
    stints = laps[STINT].drop_duplicates()
    rng = np.random.default_rng(seed)
    stints = stints.assign(fold=rng.integers(0, folds, size=len(stints)))
    only = stints.groupby(KEYS)["stint"].transform("size") == 1
    stints.loc[only, "fold"] = -1
    # Never hold out every stint of a driver at once.
    same = stints.groupby(KEYS)["fold"].transform("nunique") == 1
    first = ~stints.duplicated(KEYS)
    stints.loc[same & first, "fold"] = -1
    fold = laps[STINT].merge(stints, on=STINT, how="left")["fold"].to_numpy(dtype="int64")
    return pd.Series(fold, index=laps.index, dtype="int64")


def held_out_errors(
    laps: pd.DataFrame, form: str, fold: "pd.Series[int]", folds: int
) -> "pd.Series[float]":
    """Absolute error of each held-out lap, predicted from the rest of its race."""
    errors: list[pd.Series[float]] = []
    for k in range(folds):
        train, test = laps[fold != k], laps[fold == k]
        model = fit_laptime(train, form)
        errors.append(_errors(model, train, test))
    return pd.concat(errors)


def _errors(model: LapTimeModel, train: pd.DataFrame, test: pd.DataFrame) -> "pd.Series[float]":
    theta = {info.race_id: model.race_mean[i] for i, info in enumerate(model.races)}
    out: list[pd.Series[float]] = []
    for race_id, own_test in test.groupby("race_id"):
        if race_id not in theta:
            continue
        own_train = train[train["race_id"] == race_id]
        offset = own_train["lap_time_s"] - design(own_train, model.form) @ theta[str(race_id)]
        pace = offset.groupby(own_train["driver_number"]).mean()
        predicted = own_test["driver_number"].map(pace) + (
            design(own_test, model.form) @ theta[str(race_id)]
        )
        out.append((own_test["lap_time_s"] - predicted).abs())
    return pd.concat(out)


def compare_forms(
    laps: pd.DataFrame, forms: Sequence[str] = FORMS, folds: int = 3, seed: int = 0
) -> list[FormScore]:
    """Scores sorted from best to worst."""
    laps = laps.reset_index(drop=True)
    fold = assign_folds(laps, folds, seed)
    by_race = pd.DataFrame(
        {
            form: held_out_errors(laps, form, fold, folds).groupby(laps["race_id"]).mean()
            for form in forms
        }
    )
    best = str(by_race.mean().idxmin())
    scores = []
    for form in forms:
        difference = by_race[form] - by_race[best]
        scores.append(
            FormScore(
                form=form,
                mae=float(by_race[form].mean()),
                worse_by=float(difference.mean()),
                worse_by_se=float(difference.std(ddof=1) / np.sqrt(len(difference)))
                if len(difference) > 1
                else float("nan"),
            )
        )
    return sorted(scores, key=lambda s: s.mae)


def simplest_good_form(scores: Sequence[FormScore]) -> str:
    """The simplest form within one standard error of the best."""
    good = {s.form for s in scores if s.worse_by <= s.worse_by_se or s.worse_by == 0.0}
    return next(form for form in FORMS if form in good)


def next_race_errors(
    laps: pd.DataFrame,
    form: str = "linear",
    covariates: Sequence[str] = DEFAULT_COVARIATES,
    warm_up: int = 10,
) -> "pd.Series[float]":
    """Walk forward: error on each race, by race id, from a fit on the races before it.

    `laps` must be in date order. Only each driver's average pace is taken from the race itself,
    so the error measures how well wear, fuel and compound effects carry over to a new race.
    """
    order = list(dict.fromkeys(laps["race_id"]))
    errors: dict[str, float] = {}
    for i in range(warm_up, len(order)):
        model = fit_laptime(laps[laps["race_id"].isin(order[:i])], form, covariates)
        race = laps[laps["race_id"] == order[i]]
        first = race.iloc[0]
        theta, _ = model.predict(
            str(first["circuit"]),
            int(first["season"]),
            float(first["track_temp_c"]),
            float(first["practice_wear"]),
        )
        rest = race["lap_time_s"] - design(race, form) @ theta
        pace = rest.groupby(race["driver_number"]).transform("mean")
        errors[order[i]] = float((rest - pace).abs().mean())
    return pd.Series(errors)
