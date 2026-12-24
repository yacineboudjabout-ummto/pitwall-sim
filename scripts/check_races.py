"""Cross-check stored races against official facts the pipeline does not use.

    uv run python scripts/check_races.py

1. The winner's official race time should equal the sum of their laps.
2. Official gaps should differ from on-track gaps only by time penalties (multiples of 5 s).
3. Very slow green laps should be pit laps. If not, the in-lap and out-lap labels are wrong.
"""

from collections import Counter

import pandas as pd

from pitwall.config import data_dir
from pitwall.data.schema import RaceTables
from pitwall.data.store import RaceStore

SLOW_S = 12.0
PENALTY_TOLERANCE_S = 1.0


def winner_offset(race: RaceTables) -> float | None:
    won = race.results.loc[race.results["position"] == 1].iloc[0]
    laps = race.laps[race.laps["driver_number"] == won["driver_number"]]["lap_time_s"]
    if len(laps) != won["laps"] or laps.isna().any():
        return None
    return float(won["race_time_s"] - laps.sum())


def penalties(race: RaceTables) -> list[float]:
    """Official minus on-track gap to the winner, for lead-lap finishers, where it is not zero."""
    last = race.races["laps_completed"].item()
    results = race.results.set_index("driver_number")
    results = results[(results["status"] == "finished") & (results["laps"] == last)]
    final = race.laps[race.laps["lap"] == last].set_index("driver_number")
    crossed = final["start_time"] + pd.to_timedelta(final["lap_time_s"], unit="s")
    winner = results["position"].idxmin()
    if winner not in crossed.index:
        return []
    on_track = (crossed - crossed[winner]).dt.total_seconds()
    difference = (results["race_time_s"] - results["race_time_s"][winner]) - on_track
    return [float(d) for d in difference.dropna() if abs(d) > PENALTY_TOLERANCE_S]


def slow_laps(race: RaceTables) -> tuple[int, int]:
    laps = race.laps[(race.laps["track_status"] == "green") & (race.laps["lap"] > 1)]
    median = laps.groupby("driver_number")["lap_time_s"].transform("median")
    slow = laps[laps["lap_time_s"] - median > SLOW_S]
    return len(slow), int((slow["is_in_lap"] | slow["is_out_lap"]).sum())


def main() -> None:
    store = RaceStore(data_dir())
    offsets: dict[str, float] = {}
    differences: list[float] = []
    slow = explained = 0
    grades: Counter[tuple[int, str]] = Counter()
    for entry in store.list():
        if entry.is_synthetic:
            continue
        grades[entry.season, entry.quality] += 1
        race = store.load(entry.race_id)
        offset = winner_offset(race)
        if offset is not None:
            offsets[entry.race_id] = offset
        differences += penalties(race)
        if not race.stints["compound"].isin(["INTERMEDIATE", "WET"]).any():
            total, pit = slow_laps(race)
            slow, explained = slow + total, explained + pit
    if not offsets:
        raise SystemExit("No races stored. Run `uv run pitwall data fetch 2024` first.")

    for (season, grade), count in sorted(grades.items()):
        print(f"{season} {grade}: {count}")
    values = pd.Series(offsets)
    print(
        f"winner time minus sum of laps: {len(values)} races, "
        f"min {values.min():.2f} s, median {values.median():.2f} s, max {values.max():.2f} s"
    )
    odd = [d for d in differences if abs(d - 5 * round(d / 5)) > PENALTY_TOLERANCE_S]
    print(
        f"official gaps that differ from the track: {len(differences)}, "
        f"of which not a multiple of 5 s: {len(odd)} {[round(d, 1) for d in odd]}"
    )
    print(
        f"dry races, green laps over {SLOW_S:.0f} s slow: {slow}, pit laps: {explained / slow:.1%}"
    )


if __name__ == "__main__":
    main()
