from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import pytest

from pitwall.data.jolpica import JolpicaProvider, parse_duration
from pitwall.data.merge import fill_gaps, has_gaps, lane_time_share, lap_completeness
from pitwall.data.quality import assess
from pitwall.data.schema import RaceTables
from pitwall.data.synthetic import SyntheticProvider
from tests.unit.helpers import no_wait

DRIVERS = [("alpha", "1"), ("beta", "2"), ("gamma", "3")]


def driver_result(ident: str, number: str, text: str, laps: int) -> dict[str, Any]:
    return {
        "number": number, "positionText": text, "position": number, "points": "0", "grid": number,
        "laps": str(laps), "status": "Finished",
        "Driver": {"driverId": ident, "givenName": "Test", "familyName": ident.title()},
        "Constructor": {"name": "Team"},
    }  # fmt: skip


class FakeJolpica:
    """Serves 60 laps for three drivers, never more than 100 rows a page."""

    def __init__(self) -> None:
        self.offsets: list[int] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        table = request.url.path.rsplit("/", 1)[-1].removesuffix(".json")
        offset = int(request.url.params["offset"])
        race: dict[str, Any] = {
            "round": "9", "raceName": "Test Grand Prix", "date": "2024-06-02", "time": "13:00:00Z",
            "Circuit": {"circuitId": "yas_marina", "Location": {"country": "UAE"}},
        }  # fmt: skip
        total = 1
        if table == "results":
            race["Results"] = [
                driver_result("alpha", "1", "1", 60), driver_result("beta", "2", "R", 60),
                driver_result("gamma", "3", "D", 60),
            ]  # fmt: skip
        elif table == "laps":
            self.offsets.append(offset)
            total = 180
            rows = [(lap, i) for lap in range(1, 61) for i in range(3)][offset : offset + 100]
            race["Laps"] = [
                {
                    "number": str(lap),
                    "Timings": [
                        {"driverId": DRIVERS[i][0], "position": str(i + 1), "time": "1:30.500"}
                        for number, i in rows if number == lap
                    ],
                }
                for lap in dict.fromkeys(lap for lap, _ in rows)
            ]  # fmt: skip
        elif table == "pitstops":
            race["PitStops"] = [
                {"driverId": "alpha", "lap": "20", "stop": "1", "duration": "24.941"}
            ]
        body = {
            "limit": "100",
            "offset": str(offset),
            "total": str(total),
            "RaceTable": {"Races": [race]},
        }
        return httpx.Response(200, json={"MRData": body})


@pytest.fixture
def fake() -> FakeJolpica:
    return FakeJolpica()


@pytest.fixture
def jolpica_race(tmp_path: Path, fake: FakeJolpica) -> RaceTables:
    provider = JolpicaProvider(tmp_path, limiter=no_wait(), transport=httpx.MockTransport(fake))
    return provider.load(provider.list_races(2024)[0])


def test_parse_duration() -> None:
    assert parse_duration("24.941") == pytest.approx(24.941)
    assert parse_duration("1:31.142") == pytest.approx(91.142)
    assert parse_duration("1:26:33.291") == pytest.approx(5193.291)
    assert parse_duration(None) is None


def test_reads_every_page(jolpica_race: RaceTables, fake: FakeJolpica) -> None:
    assert fake.offsets == [0, 100]
    assert len(jolpica_race.laps) == 180
    assert not jolpica_race.laps.duplicated(["driver_number", "lap"]).any()


def test_statuses_and_unknown_compounds(jolpica_race: RaceTables) -> None:
    assert jolpica_race.results["status"].tolist() == ["finished", "dnf", "dsq"]
    assert set(jolpica_race.stints["compound"]) == {"UNKNOWN"}
    assert assess(jolpica_race).status == "unusable"


@pytest.fixture
def full() -> RaceTables:
    provider = SyntheticProvider(seed=5)
    return provider.load(provider.ref)


def as_jolpica(race: RaceTables) -> RaceTables:
    relabelled = {}
    for name in ("races", "laps", "pit_stops"):
        relabelled[name] = getattr(race, name).assign(source="jolpica")
    # Jolpica has no clock times.
    relabelled["laps"] = relabelled["laps"].assign(start_time=pd.NaT)
    return race.with_tables(**relabelled)


def test_only_missing_laps_are_filled_and_the_fill_is_noted(full: RaceTables) -> None:
    hole = full.laps["lap"].between(2, 24)
    broken = replace(full, laps=full.laps[~hole])
    assert has_gaps(broken)
    assert assess(broken).status == "unusable"
    fixed = fill_gaps(broken, as_jolpica(full))
    assert lap_completeness(fixed) == 1.0
    assert (fixed.laps["source"] == "jolpica").sum() == hole.sum()
    assert f"{hole.sum()} missing laps filled from jolpica" in fixed.notes
    # Labels come from the primary source, which knows about the Safety Car on lap 24.
    assert set(fixed.laps.loc[fixed.laps["lap"] == 24, "track_status"]) == {"sc"}
    expected = full.laps.sort_values(["driver_number", "lap"])
    assert fixed.laps["is_in_lap"].tolist() == expected["is_in_lap"].tolist()


def test_missing_lane_times_are_filled(full: RaceTables) -> None:
    blank = replace(full, pit_stops=full.pit_stops.assign(lane_time_s=float("nan")))
    assert has_gaps(blank)
    assert lane_time_share(fill_gaps(blank, as_jolpica(full))) == 1.0


def test_disagreements_are_reported_not_overwritten(full: RaceTables) -> None:
    other = as_jolpica(full)
    laps = other.laps.copy()
    laps.loc[0, "lap_time_s"] += 5
    merged = fill_gaps(full, replace(other, laps=laps))
    assert merged.laps["lap_time_s"].iloc[0] == full.laps["lap_time_s"].iloc[0]
    assert "1 lap times differ from jolpica by over 0.1 s" in merged.notes


def with_wrong_lap(race: RaceTables, table: str, late: int) -> tuple[RaceTables, int, int]:
    """Date one stop of one driver `late` laps too late, in the stints or in the pit rows.

    Either way the pit row no longer meets a new stint, so it is seen as a transit, and a stop
    without a pit time is inferred from the stint. That is what OpenF1 data looks like.
    """
    first = race.pit_stops.iloc[0]
    number, lap = int(first["driver_number"]), int(first["lap"])
    stints, stops = race.stints.copy(), race.pit_stops.copy()
    stint_lap = lap
    row = (stops["driver_number"] == number) & (stops["lap"] == lap)
    stops.loc[row, "kind"] = "transit"
    if table == "stints":
        stint_lap = lap + late
        own = stints["driver_number"] == number
        stints.loc[own & (stints["lap_end"] == lap), "lap_end"] = stint_lap
        stints.loc[own & (stints["lap_start"] == lap + 1), "lap_start"] = stint_lap + 1
    else:
        stops.loc[row, "lap"] = lap + late
    phantom = stops[row].assign(lap=stint_lap, kind="stop", lane_time_s=float("nan"), time=None)
    phantom["stationary_time_s"] = float("nan")
    broken = race.with_tables(stints=stints, pit_stops=pd.concat([stops, phantom]))
    return broken, number, lap


def test_stint_is_moved_when_both_other_records_disagree_with_it(full: RaceTables) -> None:
    """Miami 2025: stints up to 8 laps late, pit rows and Jolpica agree."""
    broken, number, _ = with_wrong_lap(full, "stints", 4)
    fixed = fill_gaps(broken, as_jolpica(full))
    pd.testing.assert_frame_equal(fixed.stints, full.stints)
    own = fixed.pit_stops[fixed.pit_stops["driver_number"] == number]
    expected = full.pit_stops[full.pit_stops["driver_number"] == number]
    assert own["lap"].tolist() == expected["lap"].tolist()
    assert set(own["kind"]) == {"stop"}
    assert own["lane_time_s"].notna().all()
    laps = fixed.laps[fixed.laps["driver_number"] == number].set_index("lap")
    assert laps.index[laps["is_in_lap"]].tolist() == expected["lap"].tolist()
    assert laps.index[laps["is_out_lap"]].tolist() == [x + 1 for x in expected["lap"]]
    assert "1 stints moved to the stop lap that jolpica and the pit records agree on" in fixed.notes


def test_stint_is_kept_when_only_the_pit_row_disagrees(full: RaceTables) -> None:
    """Melbourne 2026: pit rows on the wrong lap, stints and Jolpica agree."""
    broken, _, _ = with_wrong_lap(full, "pit_stops", 4)
    fixed = fill_gaps(broken, as_jolpica(full))
    pd.testing.assert_frame_equal(fixed.stints, full.stints)
    assert not any("moved" in note for note in fixed.notes)
    assert lane_time_share(fixed) == 1.0


def test_stint_is_not_moved_past_its_neighbours(full: RaceTables) -> None:
    """Sepang 2026: a tyre change before the start is not the stop 30 laps later."""
    number, start = full.stints.loc[full.stints["stint"] == 2, ["driver_number", "lap_start"]].iloc[
        0
    ]
    stints = full.stints.copy()
    own = stints["driver_number"] == number
    stints.loc[own, "stint"] += 1
    stints.loc[own & (stints["stint"] == 2), "lap_start"] = 2
    before = stints[own].iloc[[0]].assign(stint=1, lap_start=1, lap_end=1)
    # The pit record of the later, real stop exists, but this driver has one stint too many.
    broken = full.with_tables(
        stints=pd.concat([stints, before]).sort_values(["driver_number", "stint"])
    )
    other = as_jolpica(full)
    visit = full.pit_stops[full.pit_stops["driver_number"] == number].iloc[[0]]
    late = visit.assign(lap=start + 8, kind="transit")
    broken = broken.with_tables(pit_stops=pd.concat([broken.pit_stops, late]))
    other = other.with_tables(
        pit_stops=pd.concat([other.pit_stops, late.assign(kind="stop", source="jolpica")])
    )
    fixed = fill_gaps(broken, other)
    pd.testing.assert_frame_equal(fixed.stints, broken.stints)


def test_lap_without_a_clock_time_gives_way_to_the_filler(full: RaceTables) -> None:
    """Miami 2025: OpenF1 repeats lap 25 as lap 1, without a start time."""
    laps = full.laps.copy()
    first = laps["lap"] == 1
    laps.loc[first, "lap_time_s"] = laps.loc[laps["lap"] == 25, "lap_time_s"].to_numpy()
    laps.loc[first, "start_time"] = pd.NaT
    fixed = fill_gaps(full.with_tables(laps=laps), as_jolpica(full))
    got = fixed.laps[fixed.laps["lap"] == 1]
    assert got["lap_time_s"].tolist() == full.laps.loc[first, "lap_time_s"].tolist()
    assert f"{first.sum()} laps without a clock time replaced from jolpica" in fixed.notes


def test_filled_laps_are_labelled_by_clock_time(full: RaceTables) -> None:
    hole = full.laps["lap"].between(2, 26)
    second = pd.Timedelta(seconds=1)
    periods = full.track_status.assign(
        start_time=full.track_status["start_time"] + second,
        end_time=full.track_status["end_time"] - second,
        # Lap numbers as derived while the laps are missing.
        lap_start=1,
        lap_end=1,
    )
    broken = full.with_tables(laps=full.laps[~hole], track_status=periods)
    fixed = fill_gaps(broken, as_jolpica(full))
    merged = fixed.laps.merge(full.laps, on=["driver_number", "lap"])
    error = (merged["start_time_x"] - merged["start_time_y"]).dt.total_seconds().abs()
    assert error.max() < 0.001
    assert set(fixed.laps.loc[fixed.laps["lap"].between(24, 26), "track_status"]) == {"sc"}
    assert set(fixed.laps.loc[fixed.laps["lap"].between(2, 22), "track_status"]) == {"green"}
    assert fixed.track_status[["lap_start", "lap_end"]].values.tolist() == [[24, 27]]
