"""Grade a race's data so nobody trusts a hole by accident."""

from dataclasses import dataclass
from typing import Literal

import pandas as pd

from pitwall.data.merge import (
    LANE_TIMES_NEEDED,
    LAP_COMPLETENESS_NEEDED,
    lane_time_share,
    lap_completeness,
)
from pitwall.data.schema import RaceTables

Level = Literal["info", "ok", "degraded", "unusable"]
SEVERITY: dict[str, int] = {"info": 0, "ok": 1, "degraded": 2, "unusable": 3}


@dataclass(frozen=True)
class Check:
    name: str
    level: Level
    detail: str


@dataclass(frozen=True)
class QualityReport:
    race_id: str
    checks: tuple[Check, ...]

    @property
    def status(self) -> Level:
        worst = max(self.checks, key=lambda c: SEVERITY[c.level])
        return "ok" if worst.level == "info" else worst.level


def _grade(value: float, ok: float, degraded: float) -> Level:
    """Higher is better."""
    if value >= ok:
        return "ok"
    return "degraded" if value >= degraded else "unusable"


def assess(race: RaceTables) -> QualityReport:
    laps, stints, stops = race.laps, race.stints, race.pit_stops
    checks: list[Check] = []

    def add(name: str, level: Level, detail: str) -> None:
        checks.append(Check(name, level, detail))

    share = lap_completeness(race)
    official = int(race.results["laps"].sum())
    add(
        "laps_present",
        _grade(share, LAP_COMPLETENESS_NEEDED, 0.80),
        f"{len(laps)} of {official} official laps ({share:.1%})",
    )

    timed = float(laps["lap_time_s"].notna().mean()) if len(laps) else 0.0
    add("lap_times", _grade(timed, 0.97, 0.80), f"{timed:.1%} of laps have a time")

    covered = _compound_by_lap(laps, stints)
    in_stint = float(covered.notna().mean()) if len(covered) else 0.0
    add("stint_coverage", _grade(in_stint, 0.99, 0.90), f"{in_stint:.1%} of laps lie in a stint")
    known = float((covered.notna() & (covered != "UNKNOWN")).mean()) if len(covered) else 0.0
    add("compounds", _grade(known, 0.99, 0.75), f"{known:.1%} of laps have a known compound")

    lanes = lane_time_share(race)
    tyre_stops = stops[stops["kind"] == "stop"]
    add(
        "pit_lane_times",
        "ok" if lanes >= LANE_TIMES_NEEDED else "degraded",
        f"{lanes:.0%} of {len(tyre_stops)} stops have a pit-lane time",
    )
    still = float(tyre_stops["stationary_time_s"].notna().mean()) if len(tyre_stops) else 0.0
    add("stationary_times", "info", f"{still:.0%} of stops have a stationary time")

    if race.race_control.empty:
        add("track_status", "degraded", "no race-control messages: Safety Car laps are unknown")
    else:
        kinds = race.track_status["status"].value_counts()
        text = ", ".join(f"{kinds[k]} {k}" for k in ("sc", "vsc", "red") if k in kinds)
        add("track_status", "ok", text or "no Safety Car, VSC or red flag")

    gridless = int((race.results["grid"].isna() & (race.results["status"] != "dns")).sum())
    if gridless:
        add("grid", "info", f"{gridless} starters without a grid slot")
    wet = stints["compound"].isin(["INTERMEDIATE", "WET"])
    if wet.any():
        add("wet_tyres", "info", f"{stints.loc[wet, 'driver_number'].nunique()} drivers used them")
    out = int((race.results["status"] == "dnf").sum())
    add("retirements", "info", f"{out} retirements")
    filled = laps["source"].nunique() > 1 or stops["source"].nunique() > 1
    if filled:
        add("sources", "info", "rows from more than one source")
    for note in race.notes:
        add("note", "info", note)
    return QualityReport(race.race_id, tuple(checks))


def _compound_by_lap(laps: pd.DataFrame, stints: pd.DataFrame) -> "pd.Series[str]":
    """Compound for each lap, missing where no stint covers it."""
    lookup: dict[tuple[int, int], str] = {}
    for s in stints.to_dict("records"):
        for lap in range(s["lap_start"], s["lap_end"] + 1):
            lookup[s["driver_number"], lap] = s["compound"]
    values = [
        lookup.get((int(n), int(lap)))
        for n, lap in zip(laps["driver_number"], laps["lap"], strict=True)
    ]
    return pd.Series(values, index=laps.index, dtype="string")
