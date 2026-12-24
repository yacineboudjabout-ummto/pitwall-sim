"""Fill gaps in one source's race with another's, and say exactly what was filled."""

from datetime import datetime

import pandas as pd

from pitwall.data.control import Period, leader_lap_at, status_between
from pitwall.data.schema import RaceTables

LAP_COMPLETENESS_NEEDED = 0.98
LANE_TIMES_NEEDED = 0.85
DISAGREEMENT_S = 0.1
KEY = ["driver_number", "lap"]


def lap_completeness(race: RaceTables) -> float:
    """Share of the officially completed laps that are present."""
    official = int(race.results["laps"].sum())
    return len(race.laps) / official if official else 0.0


def lane_time_share(race: RaceTables) -> float:
    """Share of tyre stops with a pit-lane time. Races without stops count as complete."""
    stops = race.pit_stops[race.pit_stops["kind"] == "stop"]
    return float(stops["lane_time_s"].notna().mean()) if len(stops) else 1.0


def has_gaps(race: RaceTables) -> bool:
    return (
        lap_completeness(race) < LAP_COMPLETENESS_NEEDED
        or lane_time_share(race) < LANE_TIMES_NEEDED
    )


def fill_gaps(primary: RaceTables, filler: RaceTables) -> RaceTables:
    primary = _correct_stints(primary, filler)
    laps, lap_notes = _fill_laps(primary, filler)
    stops, stop_notes = _fill_lane_times(primary, filler)
    return primary.with_tables(
        notes=(*lap_notes, *stop_notes),
        laps=laps,
        pit_stops=stops,
        track_status=_renumber_periods(primary.track_status, laps),
    )


def _correct_stints(primary: RaceTables, filler: RaceTables) -> RaceTables:
    """Move a stint whose stop lap is contradicted by both the pit records and the filler.

    Two sources must agree against the third. In Miami 2025 the stints are up to 8 laps late,
    but in Melbourne 2026 the stints are right and the pit rows are on the wrong laps, so
    neither table can be trusted over the other on its own. A move must also keep the driver's
    stops in order: a tyre change before the start is not the stop thirty laps later.
    """
    stints, stops = primary.stints.copy(), primary.pit_stops.copy()
    confirmed = filler.pit_stops.groupby("driver_number")["lap"].agg(set).to_dict()
    moved = 0
    for number, own in primary.stints[primary.stints["stint"] > 1].groupby("driver_number"):
        theirs = confirmed.get(number, set())
        by_stint = {int(start) - 1 for start in own["lap_start"]}
        visits = stops[
            (stops["driver_number"] == number)
            & (stops["kind"] == "transit")
            & stops["lane_time_s"].notna()
        ]
        contradicted = sorted(by_stint - theirs)
        agreed = sorted((theirs & set(visits["lap"])) - by_stint)
        if len(contradicted) != len(agreed) or not _keeps_order(by_stint, contradicted, agreed):
            continue
        for wrong, right in zip(contradicted, agreed, strict=True):
            mine = stints["driver_number"] == number
            stints.loc[mine & (stints["lap_end"] == wrong), "lap_end"] = right
            stints.loc[mine & (stints["lap_start"] == wrong + 1), "lap_start"] = right + 1
            its = stops["driver_number"] == number
            phantom = its & (stops["lap"] == wrong) & (stops["kind"] == "stop")
            stops = stops[~phantom]
            its = stops["driver_number"] == number
            stops.loc[its & (stops["lap"] == right), "kind"] = "stop"
            moved += 1
    if not moved:
        return primary
    laps = primary.laps.copy()
    visited = set(zip(stops["driver_number"], stops["lap"], strict=True))
    keys = list(zip(laps["driver_number"], laps["lap"], strict=True))
    laps["is_in_lap"] = [key in visited for key in keys]
    laps["is_out_lap"] = [(number, lap - 1) in visited for number, lap in keys]
    source = str(filler.races["source"].iloc[0])
    note = f"{moved} stints moved to the stop lap that {source} and the pit records agree on"
    return primary.with_tables(notes=(note,), stints=stints, pit_stops=stops, laps=laps)


def _keeps_order(stops: set[int], wrong: list[int], right: list[int]) -> bool:
    """Whether replacing `wrong` stop laps by `right` leaves every stop in its old rank."""
    moves = dict(zip(wrong, right, strict=True))
    moved = [moves.get(lap, lap) for lap in sorted(stops)]
    return moved == sorted(set(moved))


def _renumber_periods(periods: pd.DataFrame, laps: pd.DataFrame) -> pd.DataFrame:
    """Recompute race laps of each period, now that the leader's laps are complete."""
    starts = laps.dropna(subset=["start_time"]).groupby("lap")["start_time"].min().sort_index()
    if starts.empty:
        return periods
    return periods.assign(
        lap_start=[leader_lap_at(starts, t) for t in periods["start_time"]],
        lap_end=[leader_lap_at(starts, t) for t in periods["end_time"]],
    )


def _fill_start_times(laps: pd.DataFrame) -> pd.DataFrame:
    """Work out missing lap starts from the driver's neighbouring laps and lap times."""
    laps = laps.sort_values(KEY).reset_index(drop=True)
    starts: list[datetime | None] = [None if pd.isna(t) else t for t in laps["start_time"]]
    lengths = [None if pd.isna(s) else pd.Timedelta(seconds=float(s)) for s in laps["lap_time_s"]]
    keys = list(zip(laps["driver_number"], laps["lap"], strict=True))

    def follows(i: int) -> bool:
        return keys[i + 1] == (keys[i][0], keys[i][1] + 1) and lengths[i] is not None

    # Backwards first: a known later start is measured, while lap 1 may start before the lights.
    for i in range(len(keys) - 2, -1, -1):
        following, length = starts[i + 1], lengths[i]
        if starts[i] is None and following is not None and length is not None and follows(i):
            starts[i] = following - length
    for i in range(len(keys) - 1):
        current, length = starts[i], lengths[i]
        if starts[i + 1] is None and current is not None and length is not None and follows(i):
            starts[i + 1] = current + length
    return laps.assign(start_time=pd.Series(starts, index=laps.index, dtype="object"))


def _fill_laps(primary: RaceTables, filler: RaceTables) -> tuple[pd.DataFrame, list[str]]:
    source = str(filler.races["source"].iloc[0])
    have, other = primary.laps, filler.laps
    notes = []
    both = have.merge(other, on=KEY, suffixes=("", "_other"))
    disagree = (both["lap_time_s"] - both["lap_time_s_other"]).abs() > DISAGREEMENT_S
    # Without a clock time a lap cannot be placed in the race. In Miami 2025, lap 25 also
    # appears as lap 1 this way. The filler wins where the two disagree.
    misplaced = pd.MultiIndex.from_frame(both.loc[disagree & both["start_time"].isna(), KEY])
    if len(misplaced):
        have = have[~pd.MultiIndex.from_frame(have[KEY]).isin(misplaced)]
        both = have.merge(other, on=KEY, suffixes=("", "_other"))
        notes.append(f"{len(misplaced)} laps without a clock time replaced from {source}")
    differs = int(((both["lap_time_s"] - both["lap_time_s_other"]).abs() > DISAGREEMENT_S).sum())

    present = pd.MultiIndex.from_frame(have[KEY])
    extra = other[~pd.MultiIndex.from_frame(other[KEY]).isin(present)].copy()
    if len(extra):
        # The filler knows neither neutralisations nor tyre changes, so take both from here.
        stops = primary.pit_stops[primary.pit_stops["kind"] == "stop"]
        in_laps = set(zip(stops["driver_number"], stops["lap"], strict=True))
        keys = list(zip(extra["driver_number"], extra["lap"], strict=True))
        extra["race_id"] = primary.race_id
        extra["is_in_lap"] = [key in in_laps for key in keys]
        extra["is_out_lap"] = [(number, lap - 1) in in_laps for number, lap in keys]
        if len(extra) > len(misplaced):
            notes.append(f"{len(extra) - len(misplaced)} missing laps filled from {source}")
    if differs:
        notes.append(f"{differs} lap times differ from {source} by over {DISAGREEMENT_S} s")
    if not len(extra):
        return have.sort_values(KEY), notes
    merged = _fill_start_times(pd.concat([have, extra]))
    periods = [
        Period(p["status"], p["start_time"], p["end_time"])
        for p in primary.track_status.to_dict("records")
    ]
    merged["track_status"] = [
        status_between(periods, row["start_time"], row["start_time"] + _length(row["lap_time_s"]))
        if row["source"] == source and pd.notna(row["start_time"])
        else row["track_status"]
        for row in merged.to_dict("records")
    ]
    return merged, notes


def _length(lap_time_s: float) -> pd.Timedelta:
    return pd.Timedelta(seconds=0 if pd.isna(lap_time_s) else lap_time_s)


def _fill_lane_times(primary: RaceTables, filler: RaceTables) -> tuple[pd.DataFrame, list[str]]:
    source = str(filler.races["source"].iloc[0])
    stops = primary.pit_stops.copy()
    known = {
        (row["driver_number"], row["lap"]): row["lane_time_s"]
        for row in filler.pit_stops.to_dict("records")
        if pd.notna(row["lane_time_s"])
    }
    filled = 0
    for index, row in stops[stops["lane_time_s"].isna()].iterrows():
        value = known.get((row["driver_number"], row["lap"]))
        if value is not None:
            stops.loc[index, "lane_time_s"] = value
            stops.loc[index, "source"] = source
            filled += 1
    return stops, [f"{filled} pit-lane times filled from {source}"] if filled else []
