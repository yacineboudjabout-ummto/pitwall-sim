"""Pick the laps that say something about tyres, and count why the others were dropped."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from pitwall.data.schema import DRY_COMPOUNDS, RaceTables
from pitwall.models.view import TrainingView

OUTLIER_MADS = 5.0
TEMPERATURE_REFERENCE_C = 35.0
MIN_PRACTICE_RUNS = 5
# Gap reported when no car crossed the line shortly before.
CLEAR_AIR_S = 60.0


@dataclass(frozen=True)
class CleanLaps:
    laps: pd.DataFrame
    # Reason -> number of laps. "kept" is included, so the values add up to all laps.
    counts: dict[str, int]


def practice_wear(race: RaceTables) -> float:
    """Average wear of the weekend's long runs in practice, or NaN if there were too few.

    Fuel burn makes the cars faster at the same time, so this is wear minus fuel. The lap-time
    model learns how it translates to a race.
    """
    runs = race.practice_runs
    if len(runs) < MIN_PRACTICE_RUNS:
        return float("nan")
    return float(np.average(runs["seconds_per_lap"], weights=runs["weight"]))


def annotate(race: RaceTables) -> pd.DataFrame:
    """Every lap of a race with its tyre, its age, the gap ahead and the track temperature.

    `age` is the number of laps the tyre had done before this lap.
    """
    if "annotated" not in race.derived:
        race.derived["annotated"] = _annotate(race)
    laps: pd.DataFrame = race.derived["annotated"]
    return laps.copy(deep=False)


def _annotate(race: RaceTables) -> pd.DataFrame:
    info = race.races.iloc[0]
    laps = race.laps.astype({"driver_number": "int64", "lap": "int64"})
    stints = race.stints.astype(
        {"driver_number": "int64", "lap_start": "int64", "lap_end": "int64", "stint": "int64"}
    )
    # Zero-lap stints cover no lap.
    stints = stints[stints["lap_end"] >= stints["lap_start"]]
    merged = pd.merge_asof(
        laps.sort_values("lap"),
        stints[
            ["driver_number", "stint", "lap_start", "lap_end", "compound", "tyre_age_at_start"]
        ].sort_values("lap_start"),
        left_on="lap",
        right_on="lap_start",
        by="driver_number",
    )
    outside = merged["lap_start"].isna() | (merged["lap"] > merged["lap_end"])
    merged["compound"] = merged["compound"].astype(object).where(~outside, "UNKNOWN")
    merged["age"] = (merged["lap"] - merged["lap_start"] + merged["tyre_age_at_start"]).astype(
        "float64"
    )
    merged["season"] = int(info["season"])
    merged["circuit"] = str(info["circuit"])

    # Gap to the car that crossed the line just before, lapped cars included.
    order = merged.dropna(subset=["start_time"]).sort_values("start_time")
    gap = order["start_time"].diff().dt.total_seconds()
    merged["gap_ahead_s"] = gap.reindex(merged.index).fillna(CLEAR_AIR_S)

    weather = race.weather.dropna(subset=["track_temp_c"]).sort_values("time")
    merged["track_temp_c"] = (
        float(weather["track_temp_c"].median()) if len(weather) else TEMPERATURE_REFERENCE_C
    )
    merged["practice_wear"] = practice_wear(race)
    return merged.sort_values(["driver_number", "lap"]).reset_index(drop=True)


def clean_laps(view: TrainingView) -> CleanLaps:
    """Dry, green, representative laps. Each dropped lap gets the first reason that applies."""
    frames = [_with_reasons(race) for race in view.races]
    if not frames:
        raise ValueError("The training view has no races.")
    everything = pd.concat(frames, ignore_index=True)
    counts = {str(k): int(v) for k, v in everything["reason"].value_counts().items()}
    kept = everything[everything["reason"] == "kept"].drop(columns="reason")
    return CleanLaps(kept.reset_index(drop=True), counts)


def _with_reasons(race: RaceTables) -> pd.DataFrame:
    """All laps of a race, each marked "kept" or with the first reason to drop it."""
    if "reasons" in race.derived:
        known: pd.DataFrame = race.derived["reasons"]
        return known.copy(deep=False)
    laps = annotate(race)
    wet = race.stints["compound"].isin(["INTERMEDIATE", "WET"]).any()
    restart = laps.groupby("driver_number")["track_status"].shift().isin(["sc", "vsc", "red"])
    reasons = [
        ("wet_race", pd.Series(bool(wet), index=laps.index)),
        ("no_time_or_tyre", laps["lap_time_s"].isna() | ~laps["compound"].isin(DRY_COMPOUNDS)),
        ("first_lap", laps["lap"] == 1),
        ("in_lap", laps["is_in_lap"]),
        ("out_lap", laps["is_out_lap"]),
        ("not_green", laps["track_status"] != "green"),
        ("after_neutralisation", restart),
    ]
    reason = pd.Series("kept", index=laps.index, dtype=object)
    for name, mask in reversed(reasons):
        reason[mask.astype(bool)] = name
    kept = laps[reason == "kept"]
    reason[kept.index[_outliers(kept)]] = "outlier"
    race.derived["reasons"] = laps.assign(reason=reason)
    return laps.assign(reason=reason)


def _outliers(laps: pd.DataFrame) -> np.ndarray:
    """Laps far from the driver's own median, judged by the spread of the whole race."""
    if laps.empty:
        return np.zeros(0, dtype=bool)
    own = laps.groupby("driver_number")["lap_time_s"].transform("median")
    residual = (laps["lap_time_s"] - own).to_numpy()
    spread = 1.4826 * float(np.median(np.abs(residual)))
    return np.asarray(np.abs(residual) > OUTLIER_MADS * max(spread, 0.1))
