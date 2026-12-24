"""Shared normalization of timing rows into the schema.

OpenF1 and FastF1 carry the same F1 timing feed. Both adapters hand over rows named the way
OpenF1 names them, so repairs are written and tested once.
"""

from collections import defaultdict
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Any

import pandas as pd

from pitwall.data.control import Period, leader_lap_at, status_between, track_periods
from pitwall.data.schema import COMPOUNDS, RaceRef, RaceTables

UNKNOWN_LAP_LENGTH = timedelta(seconds=90)

Row = dict[str, Any]


def _parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _count_note(count: int, text: str) -> list[str]:
    return [f"{count} {text}"] if count else []


def normalize(
    source: str,
    ref: RaceRef,
    raw: dict[str, list[Row]],
    grid: list[Row],
    practice: list[Row] | None = None,
) -> RaceTables:
    """Turn timing rows into the normalized schema, noting every repair."""
    base = {"race_id": ref.race_id, "source": source}
    notes: list[str] = []

    control = [
        {
            **base,
            "time": datetime.fromisoformat(m["date"]),
            "lap": m["lap_number"],
            "category": m["category"],
            "flag": m["flag"],
            "scope": m["scope"],
            "sector": m["sector"],
            "driver_number": m["driver_number"],
            "message": m["message"] or "",
        }
        for m in raw["race_control"]
    ]
    periods = track_periods(control)

    results, official = _results(base, raw, grid)
    if not grid:
        notes.append("no starting grid published")

    whole, joined = join_same_set(raw["stints"])
    aligned, moved = align_stint_starts(whole, raw["pit"], raw["laps"])
    stints, stint_notes = _stints(base, aligned, official)
    stint_notes += _count_note(joined, "stints joined: the car stayed on the same tyres")
    stint_notes += _count_note(moved, "stint starts moved one lap later to match the pit records")
    stops, stop_notes = _pit_stops(base, raw["pit"], stints, periods)
    laps, lap_notes = _laps(base, raw["laps"], official, stints, stops, periods)
    notes += stint_notes + stop_notes + lap_notes

    starts = pd.Series(
        [lap["start_time"] for lap in laps], index=[lap["lap"] for lap in laps], dtype="object"
    ).dropna()
    leader_starts = pd.to_datetime(starts, utc=True).groupby(level=0).min().sort_index()
    return RaceTables.build(
        {
            "races": [
                {
                    **base,
                    "season": ref.season,
                    "round": ref.round,
                    "name": ref.name,
                    "circuit": ref.circuit,
                    "country": ref.country,
                    "start_time": ref.start_time,
                    "laps_completed": max(r["laps"] for r in results),
                    "is_sprint_weekend": ref.is_sprint_weekend,
                    "is_synthetic": False,
                }
            ],
            "drivers": [
                {
                    **base,
                    "driver_number": d["driver_number"],
                    "code": d["name_acronym"],
                    "full_name": d["full_name"],
                    "team": d["team_name"] or "Unknown",
                    "team_colour": d["team_colour"],
                }
                for d in raw["drivers"]
            ],
            "laps": laps,
            "stints": stints,
            "pit_stops": stops,
            "track_status": [
                {
                    **base,
                    "status": p.status,
                    "start_time": p.start,
                    "end_time": p.end,
                    "lap_start": leader_lap_at(leader_starts, p.start),
                    "lap_end": leader_lap_at(leader_starts, p.end),
                }
                for p in periods
            ],
            "weather": [
                {
                    **base,
                    "time": w["date"],
                    "air_temp_c": w["air_temperature"],
                    "track_temp_c": w["track_temperature"],
                    "humidity_pct": w["humidity"],
                    "pressure_hpa": w["pressure"],
                    "is_raining": None if w["rainfall"] is None else w["rainfall"] > 0,
                    "wind_speed_ms": w["wind_speed"],
                    "wind_direction_deg": w["wind_direction"],
                }
                for w in raw["weather"]
            ],
            "race_control": control,
            "results": results,
            "practice_runs": practice or [],
        },
        notes=tuple(notes),
    )


def _results(
    base: Row, raw: dict[str, list[Row]], grid: list[Row]
) -> tuple[list[Row], dict[int, int]]:
    slots = {g["driver_number"]: g["position"] for g in grid}
    longest: dict[int, int] = defaultdict(int)
    for lap in raw["laps"]:
        longest[lap["driver_number"]] = max(longest[lap["driver_number"]], lap["lap_number"])
    rows = []
    official: dict[int, int] = {}
    for r in raw["session_result"]:
        number = r["driver_number"]
        # Disqualified drivers have no official lap count, so use the laps they drove.
        counted = r["number_of_laps"]
        laps = int(counted) if counted is not None else longest[number]
        official[number] = laps
        if r["dsq"]:
            status = "dsq"
        elif r["dns"]:
            status = "dns"
        elif r["dnf"]:
            status = "dnf"
        elif r["position"] is None:
            status = "unclassified"
        else:
            status = "finished"
        rows.append(
            {
                **base,
                "driver_number": number,
                "position": r["position"],
                "grid": slots.get(number),
                "laps": laps,
                "status": status,
                "race_time_s": r["duration"],
                "points": r["points"],
            }
        )
    return rows, official


def join_same_set(stints: list[Row]) -> tuple[list[Row], int]:
    """Join stints that carry on with the same tyres.

    The feed opens a new stint whenever a car drives through the pit lane, also to serve a
    penalty or to follow the Safety Car. The tyres give it away: same compound, and an age that
    simply continues.
    """
    rows: list[Row] = []
    joined = 0
    for s in sorted(stints, key=lambda s: (s["driver_number"], s["stint_number"])):
        last = rows[-1] if rows else None
        if last is not None and last["driver_number"] == s["driver_number"]:
            driven = last["lap_end"] - last["lap_start"] + 1
            age = (last["tyre_age_at_start"] or 0) + driven
            same = s["compound"] == last["compound"] and s["tyre_age_at_start"] == age
            if same and age > 0:
                last["lap_end"] = max(last["lap_end"], s["lap_end"])
                joined += 1
                continue
        rows.append(dict(s))
    return rows, joined


def align_stint_starts(stints: list[Row], pit: list[Row], laps: list[Row]) -> tuple[list[Row], int]:
    """Move stints that the source starts on the lap of the stop to the out-lap.

    At Melbourne, Montreal and Monaco the feed records new tyres one lap early, so the in-lap
    would count for the wrong set. Each stint is judged by its own pit record, then by the
    out-lap flag. Ambiguous ones follow the majority of the race.
    """
    pits = {(p["driver_number"], p["lap_number"]) for p in pit}
    outs = {(lap["driver_number"], lap["lap_number"]) for lap in laps if lap["is_pit_out_lap"]}

    def is_early(number: int, start: int) -> bool | None:
        for on_stop_lap, on_next in (
            ((number, start) in pits, (number, start - 1) in pits),
            ((number, start + 1) in outs, (number, start) in outs),
        ):
            if on_stop_lap != on_next:
                return on_stop_lap
        return None

    verdicts = [
        is_early(s["driver_number"], s["lap_start"]) if s["stint_number"] > 1 else False
        for s in stints
    ]
    votes = [v for v, s in zip(verdicts, stints, strict=True) if s["stint_number"] > 1]
    majority = votes.count(True) > votes.count(False)
    early = {
        (s["driver_number"], s["stint_number"])
        for s, verdict in zip(stints, verdicts, strict=True)
        if (majority if verdict is None else verdict)
    }
    rows = []
    for s in stints:
        number, stint = s["driver_number"], s["stint_number"]
        start = s["lap_start"] + ((number, stint) in early)
        end = s["lap_end"] + ((number, stint + 1) in early)
        rows.append({**s, "lap_start": start, "lap_end": end})
    return rows, len(early)


def _stints(base: Row, raw: list[Row], official: dict[int, int]) -> tuple[list[Row], list[str]]:
    by_driver: dict[int, list[Row]] = defaultdict(list)
    for stint in raw:
        by_driver[stint["driver_number"]].append(stint)
    rows: list[Row] = []
    impossible = beyond = resized = unknown = 0
    for number, group in sorted(by_driver.items()):
        kept: list[Row] = []
        for s in sorted(group, key=lambda s: s["stint_number"]):
            start, end = max(1, s["lap_start"]), s["lap_end"]
            if end < start - 1:
                impossible += 1
                continue
            last = official.get(number)
            if last is not None and start > max(1, last):
                # Tyres fitted before retiring in the garage or after the flag.
                beyond += 1
                continue
            compound = s["compound"] if s["compound"] in COMPOUNDS else "UNKNOWN"
            unknown += compound == "UNKNOWN"
            kept.append(
                {
                    **base,
                    "driver_number": number,
                    "lap_start": start,
                    "lap_end": end,
                    "compound": compound,
                    "tyre_age_at_start": s["tyre_age_at_start"] or 0,
                }
            )
        for current, following in pairwise(kept):
            if current["lap_end"] != following["lap_start"] - 1:
                current["lap_end"] = max(current["lap_start"], following["lap_start"]) - 1
                resized += 1
        if kept and number in official:
            kept[-1]["lap_end"] = max(kept[-1]["lap_start"] - 1, official[number])
        rows += [{**stint, "stint": index} for index, stint in enumerate(kept, start=1)]
    notes = [
        *_count_note(impossible, "stints dropped: they end before they start"),
        *_count_note(beyond, "stints dropped: they start after the driver's last lap"),
        *_count_note(resized, "stints resized to meet the next one"),
        *_count_note(unknown, "stints with an unknown compound"),
    ]
    return rows, notes


def _pit_stops(
    base: Row, raw: list[Row], stints: list[Row], periods: list[Period]
) -> tuple[list[Row], list[str]]:
    # A stop is a pit row that a new stint explains. Each stint explains at most one row.
    unmatched = {(s["driver_number"], s["lap_start"]) for s in stints if s["stint"] > 1}
    pending = sorted(raw, key=lambda p: p["date"])
    matched: dict[int, int] = {}
    for offset in (1, 0):
        for index, p in enumerate(pending):
            key = (p["driver_number"], p["lap_number"] + offset)
            if index not in matched and key in unmatched:
                unmatched.remove(key)
                matched[index] = key[1]
    rows = []
    for index, p in enumerate(pending):
        left = _parse(p["date"])
        lane = p["lane_duration"]
        status = "green"
        if left is not None:
            # The timestamp is the pit exit, so the visit covers the seconds before it.
            status = status_between(periods, left - timedelta(seconds=lane or 25), left)
        rows.append(
            {
                **base,
                "driver_number": p["driver_number"],
                "lap": max(1, matched[index] - 1) if index in matched else p["lap_number"],
                "kind": "stop" if index in matched else "transit",
                "lane_time_s": lane,
                "stationary_time_s": p["stop_duration"],
                "track_status": status,
                "time": left,
            }
        )
    for number, lap_start in sorted(unmatched):
        rows.append(
            {
                **base,
                "driver_number": number,
                "lap": max(1, lap_start - 1),
                "kind": "stop",
                "track_status": "green",
            }
        )
    return rows, _count_note(len(unmatched), "stops inferred from a new stint: no pit record")


def _laps(
    base: Row,
    raw: list[Row],
    official: dict[int, int],
    stints: list[Row],
    stops: list[Row],
    periods: list[Period],
) -> tuple[list[Row], list[str]]:
    in_laps = {(s["driver_number"], s["lap"]) for s in stops}
    out_laps = {(s["driver_number"], s["lap_start"]) for s in stints if s["stint"] > 1}
    out_laps |= {(number, lap + 1) for number, lap in in_laps}
    known = {(r["driver_number"], r["lap_number"]): r for r in raw}
    rows: list[Row] = []
    ends: dict[int, list[tuple[datetime, Row]]] = defaultdict(list)
    unfinished = 0
    for (number, lap), r in sorted(known.items()):
        if lap > official.get(number, lap):
            unfinished += 1
            continue
        start = _parse(r["date_start"])
        following = known.get((number, lap + 1))
        end = _parse(following["date_start"]) if following else None
        if end is None and start is not None and r["lap_duration"] is not None:
            end = start + timedelta(seconds=r["lap_duration"])
        status = "green"
        if start is not None:
            status = status_between(periods, start, end or start + UNKNOWN_LAP_LENGTH)
        row = {
            **base,
            "driver_number": number,
            "lap": lap,
            "lap_time_s": r["lap_duration"],
            "sector_1_s": r["duration_sector_1"],
            "sector_2_s": r["duration_sector_2"],
            "sector_3_s": r["duration_sector_3"],
            "start_time": start,
            "position": None,
            "is_in_lap": (number, lap) in in_laps,
            "is_out_lap": lap > 1 and ((number, lap) in out_laps or bool(r["is_pit_out_lap"])),
            "track_status": status,
        }
        rows.append(row)
        if end is not None:
            ends[lap].append((end, row))
    for crossing in ends.values():
        for position, (_, row) in enumerate(sorted(crossing, key=lambda c: c[0]), start=1):
            row["position"] = position
    return rows, _count_note(unfinished, "unfinished laps dropped")
