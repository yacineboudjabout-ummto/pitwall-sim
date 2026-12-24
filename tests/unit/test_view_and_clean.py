from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from pitwall.data.quality import assess
from pitwall.data.store import RaceStore
from pitwall.data.synthetic import START, SyntheticTruth
from pitwall.models.clean import annotate, clean_laps
from pitwall.models.view import LeakageError, TrainingView
from tests.unit.seasons import season, view

RACES = season(SyntheticTruth(), races=4)


def test_later_races_are_refused() -> None:
    cutoff = RACES[2].races["start_time"].iloc[0].to_pydatetime()
    TrainingView(tuple(RACES[:2]), cutoff, None)
    with pytest.raises(LeakageError, match="synthetic-2"):
        TrainingView(tuple(RACES[:3]), cutoff, None)


def test_the_target_race_is_refused_even_with_a_late_cutoff() -> None:
    with pytest.raises(LeakageError, match="being predicted"):
        TrainingView(tuple(RACES), START + timedelta(days=999), "synthetic-1")


def test_a_race_still_running_at_the_cutoff_is_refused() -> None:
    cutoff = RACES[0].races["start_time"].iloc[0].to_pydatetime() + timedelta(minutes=10)
    with pytest.raises(LeakageError):
        TrainingView((RACES[0],), cutoff, None)


def test_hindsight_is_allowed_but_labelled() -> None:
    assert TrainingView(tuple(RACES), START, None, hindsight=True).hindsight


def test_before_selects_only_earlier_races(tmp_path: Path) -> None:
    store = RaceStore(tmp_path)
    for race in RACES:
        real = replace(race, races=race.races.assign(is_synthetic=False))
        store.save(real, assess(real))
    assert TrainingView.before(store, "synthetic-2").race_ids == ("synthetic-0", "synthetic-1")


def test_fingerprint_changes_with_the_data() -> None:
    assert view(RACES[:2]).fingerprint != view(RACES[:3]).fingerprint


def test_every_lap_is_kept_or_dropped_for_one_reason() -> None:
    cleaned = clean_laps(view(RACES))
    assert sum(cleaned.counts.values()) == sum(len(r.laps) for r in RACES)
    assert cleaned.counts["kept"] == len(cleaned.laps)
    stops = sum((r.pit_stops["kind"] == "stop").sum() for r in RACES)
    assert cleaned.counts["first_lap"] == 4 * 20
    assert 0 < cleaned.counts["in_lap"] <= stops
    assert (cleaned.laps["track_status"] == "green").all()


def test_age_counts_laps_done_before_this_one() -> None:
    race = RACES[0]
    laps = annotate(race).set_index(["driver_number", "lap"])
    stint = race.stints[race.stints["stint"] == 2].iloc[0]
    number, start = int(stint["driver_number"]), int(stint["lap_start"])
    assert laps.loc[(number, start), "age"] == 0
    assert laps.loc[(number, start + 5), "age"] == 5
    assert laps.loc[(number, start), "compound"] == stint["compound"]


def test_wet_races_are_left_out() -> None:
    stints = RACES[0].stints.copy()
    stints.loc[0, "compound"] = "INTERMEDIATE"
    cleaned = clean_laps(view([replace(RACES[0], stints=stints), RACES[1]]))
    assert cleaned.counts["wet_race"] == len(RACES[0].laps)
    assert set(cleaned.laps["race_id"]) == {"synthetic-1"}
