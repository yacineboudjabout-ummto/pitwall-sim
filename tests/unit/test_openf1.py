from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from pitwall.data.errors import RaceNotFoundError
from pitwall.data.openf1 import OpenF1Provider
from pitwall.data.schema import RaceTables
from tests.unit.helpers import no_wait
from tests.unit.openf1_fake import LAP_S, FakeOpenF1, at, control, lap, pit, stint, tables

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def provider(tmp_path: Path, fake: FakeOpenF1, now: datetime = NOW) -> OpenF1Provider:
    transport = httpx.MockTransport(fake)
    return OpenF1Provider(tmp_path, limiter=no_wait(), transport=transport, now=now)


def load(tmp_path: Path, fake: FakeOpenF1) -> RaceTables:
    source = provider(tmp_path, fake)
    return source.load(source.list_races(2024)[0])


def test_lists_races_without_cancelled_ones(tmp_path: Path) -> None:
    [ref] = provider(tmp_path, FakeOpenF1()).list_races(2024)
    assert (ref.race_id, ref.name, ref.round) == ("2024-yas-marina", "Test Grand Prix", 1)
    assert ref.is_sprint_weekend is False


def test_loads_every_table(tmp_path: Path) -> None:
    race = load(tmp_path, FakeOpenF1())
    assert race.races["laps_completed"].item() == 10
    assert len(race.laps) == 22  # 10 + 10 + 2, the retirement's third lap was never finished
    assert "1 unfinished laps dropped" in race.notes
    assert race.results.set_index("driver_number")["status"].to_dict() == {
        1: "finished", 2: "finished", 3: "dnf", 4: "dns",
    }  # fmt: skip
    assert race.results["grid"].isna().tolist() == [False, False, False, True]


def test_laps_are_labelled(tmp_path: Path) -> None:
    laps = load(tmp_path, FakeOpenF1()).laps
    first = laps[laps["driver_number"] == 1].set_index("lap")
    assert first.index[first["is_in_lap"]].tolist() == [5]
    assert first.index[first["is_out_lap"]].tolist() == [6]
    assert first.index[first["track_status"] == "sc"].tolist() == [7, 8, 9]
    assert laps[laps["lap"] == 1].sort_values("position")["driver_number"].tolist() == [1, 2, 3]


def test_stop_status_uses_the_time_spent_in_the_lane(tmp_path: Path) -> None:
    stops = load(tmp_path, FakeOpenF1()).pit_stops.set_index("driver_number")
    assert stops["track_status"].to_dict() == {1: "green", 2: "sc"}


def test_pit_row_without_new_tyres_is_a_transit(tmp_path: Path) -> None:
    data = tables()
    data["pit"].append(pit(1, 8, 8 * LAP_S + 20))
    stops = load(tmp_path, FakeOpenF1(data)).pit_stops
    assert stops[stops["lap"] == 8]["kind"].tolist() == ["transit"]
    assert (stops["kind"] == "stop").sum() == 2


def test_stops_without_pit_rows_are_inferred_and_noted(tmp_path: Path) -> None:
    data = tables()
    data["pit"] = []
    race = load(tmp_path, FakeOpenF1(data))
    assert race.pit_stops["lap"].tolist() == [5, 7]
    assert race.pit_stops["lane_time_s"].isna().all()
    assert "2 stops inferred from a new stint: no pit record" in race.notes


def test_zero_lap_stint_is_a_used_set_but_negative_one_is_an_error(tmp_path: Path) -> None:
    data = tables()
    data["stints"] = [
        stint(1, 1, 1, 0, "MEDIUM"), stint(1, 2, 1, 5, "HARD"), stint(1, 3, 6, 3, "SOFT"),
        stint(1, 4, 6, 10, None), stint(2, 1, 1, 10, "HARD"), stint(3, 1, 1, 3, "HARD"),
    ]  # fmt: skip
    race = load(tmp_path, FakeOpenF1(data))
    first = race.stints[race.stints["driver_number"] == 1]
    assert first["compound"].tolist() == ["MEDIUM", "HARD", "UNKNOWN"]
    assert first["stint"].tolist() == [1, 2, 3]
    assert any("end before they start" in n for n in race.notes)
    assert any("unknown compound" in n for n in race.notes)


def test_track_status_table_uses_leader_laps(tmp_path: Path) -> None:
    [row] = load(tmp_path, FakeOpenF1()).track_status.to_dict("records")
    assert (row["status"], row["lap_start"], row["lap_end"]) == ("sc", 7, 9)


def test_races_are_downloaded_once(tmp_path: Path) -> None:
    fake = FakeOpenF1()
    load(tmp_path, fake)
    count = len(fake.requests)
    load(tmp_path, fake)
    assert len(fake.requests) == count


def test_missing_core_table_is_not_cached(tmp_path: Path) -> None:
    data = tables()
    kept, data["laps"] = data["laps"], []
    fake = FakeOpenF1(data)
    with pytest.raises(RaceNotFoundError, match="no laps"):
        load(tmp_path, fake)
    data["laps"] = kept
    assert len(load(tmp_path, fake).laps) == 22


def test_unfinished_race_is_refused(tmp_path: Path) -> None:
    source = provider(tmp_path, FakeOpenF1(), now=datetime(2024, 6, 2, 14, tzinfo=UTC))
    with pytest.raises(RaceNotFoundError, match="has not finished"):
        source.load(source.list_races(2024)[0])


def test_seasons_before_2023_are_refused(tmp_path: Path) -> None:
    with pytest.raises(RaceNotFoundError, match="2023"):
        provider(tmp_path, FakeOpenF1()).list_races(2022)


def test_missing_lap_time_keeps_the_lap(tmp_path: Path) -> None:
    data = tables()
    data["laps"][3] = lap(1, 4, lap_duration=None)
    data["race_control"].append(control(1, "RACE WILL START", "Other"))
    laps = load(tmp_path, FakeOpenF1(data)).laps
    row = laps[(laps["driver_number"] == 1) & (laps["lap"] == 4)]
    assert row["lap_time_s"].isna().item()
    assert row["position"].item() == 1


def early_starts() -> dict[str, list[dict[str, Any]]]:
    """Stints recorded on the lap of the stop, as OpenF1 does at three circuits."""
    data = tables()
    data["stints"] = [
        stint(1, 1, 1, 4, "MEDIUM"), stint(1, 2, 5, 10, "HARD"),
        stint(2, 1, 1, 6, "SOFT", 3), stint(2, 2, 7, 10, "HARD"),
        stint(3, 1, 1, 3, "HARD"),
    ]  # fmt: skip
    for row in data["laps"]:
        row["is_pit_out_lap"] = (row["driver_number"], row["lap_number"]) in {(1, 6), (2, 8)}
    return data


@pytest.mark.parametrize("with_pit_rows", [True, False])
def test_stints_recorded_a_lap_early_are_moved(tmp_path: Path, with_pit_rows: bool) -> None:
    data = early_starts()
    if not with_pit_rows:
        data["pit"] = []
    race = load(tmp_path, FakeOpenF1(data))
    first = race.stints[race.stints["driver_number"] == 1]
    assert first[["lap_start", "lap_end"]].values.tolist() == [[1, 5], [6, 10]]
    assert sorted(race.pit_stops["lap"]) == [5, 7]
    assert "2 stint starts moved one lap later to match the pit records" in race.notes


def test_ambiguous_stint_follows_the_rest_of_the_race(tmp_path: Path) -> None:
    data = early_starts()
    # Driver 2 has pit rows on two laps in a row, so the stint alone cannot decide.
    data["pit"].append(pit(2, 6, 6 * LAP_S + 20))
    race = load(tmp_path, FakeOpenF1(data))
    second = race.stints[race.stints["driver_number"] == 2]
    assert second["lap_start"].tolist() == [1, 8]


def test_correct_stints_are_left_alone(tmp_path: Path) -> None:
    race = load(tmp_path, FakeOpenF1())
    assert not any("moved" in note for note in race.notes)


def with_practice(end: float) -> dict[str, list[dict[str, Any]]]:
    """One practice session with a ten-lap run that loses 0.1 s a lap, ending at `end`."""
    data = tables()
    race = data["sessions"][1]
    data["sessions"].append(
        {**race, "session_key": 499, "session_name": "Practice 2",
         "date_start": at(end - 3600), "date_end": at(end)}
    )  # fmt: skip
    data["laps"] += [
        {**lap(1, n), "session_key": 499, "lap_duration": 92.0 + 0.1 * n + (9.0 if n == 6 else 0)}
        for n in range(1, 13)
    ]
    data["stints"].append({**stint(1, 1, 1, 12, "SOFT"), "session_key": 499})
    return data


def test_long_practice_runs_are_measured(tmp_path: Path) -> None:
    race = load(tmp_path, FakeOpenF1(with_practice(-86400.0)))
    [run] = race.practice_runs.to_dict("records")
    assert (run["session"], run["compound"], run["laps"]) == ("Practice 2", "SOFT", 9)
    assert run["seconds_per_lap"] == pytest.approx(0.1)
    assert run["end_time"] < race.races["start_time"].item()
    # Race laps and stints are untouched.
    assert len(race.laps) == 22


def test_a_session_that_ends_after_the_start_is_not_used(tmp_path: Path) -> None:
    assert load(tmp_path, FakeOpenF1(with_practice(600.0))).practice_runs.empty


def test_driving_through_the_pit_lane_on_the_same_tyres_is_not_a_stop(tmp_path: Path) -> None:
    """Montreal 2025: the race ended behind a Safety Car that used the pit lane."""
    data = tables()
    data["stints"] = [
        stint(1, 1, 1, 5, "MEDIUM", 2), stint(1, 2, 6, 8, "HARD"), stint(1, 3, 9, 9, "HARD", 3),
        stint(1, 4, 10, 10, "HARD", 4), stint(2, 1, 1, 7, "SOFT", 3), stint(2, 2, 8, 10, "SOFT", 3),
        stint(3, 1, 1, 3, "HARD"),
    ]  # fmt: skip
    data["pit"] += [pit(1, 8, 8 * LAP_S + 20), pit(1, 9, 9 * LAP_S + 20)]
    race = load(tmp_path, FakeOpenF1(data))
    first = race.stints[race.stints["driver_number"] == 1]
    assert first[["lap_start", "lap_end"]].values.tolist() == [[1, 5], [6, 10]]
    own = race.pit_stops[race.pit_stops["driver_number"] == 1].sort_values("lap")
    assert own["kind"].tolist() == ["stop", "transit", "transit"]
    # A fresh set that happens to be the same compound, with its own age, is a real stop.
    assert len(race.stints[race.stints["driver_number"] == 2]) == 2
    assert "2 stints joined: the car stayed on the same tyres" in race.notes
