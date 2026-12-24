import numpy as np
import pandas as pd

from pitwall.data.quality import assess
from pitwall.data.synthetic import SyntheticProvider, SyntheticTruth


def race(seed: int = 1, **truth: object):  # type: ignore[no-untyped-def]
    provider = SyntheticProvider(SyntheticTruth(**truth), seed)  # type: ignore[arg-type]
    return provider.load(provider.ref)


def test_same_seed_same_race_and_other_seed_differs() -> None:
    a, b, c = race(3), race(3), race(4)
    for (_, x), (_, y) in zip(a.items(), b.items(), strict=True):
        pd.testing.assert_frame_equal(x, y)
    assert not np.array_equal(a.laps["lap_time_s"], c.laps["lap_time_s"])


def test_every_row_is_marked_synthetic() -> None:
    tables = race()
    assert all((frame["source"] == "synthetic").all() for _, frame in tables.items())
    assert tables.races["is_synthetic"].all()
    assert "not a real race" in tables.races["name"].item()


def test_quality_is_ok_and_says_synthetic() -> None:
    report = assess(race())
    assert report.status == "ok"
    assert any("not real data" in c.detail for c in report.checks)


def test_noise_free_laps_follow_the_stated_formula() -> None:
    truth = SyntheticTruth(noise=0.0, safety_car=None)
    provider = SyntheticProvider(truth, 2)
    tables = provider.load(provider.ref)
    stint = tables.stints.iloc[0]
    laps = tables.laps[(tables.laps["driver_number"] == 1) & ~tables.laps["is_in_lap"]]
    own = laps[laps["lap"].between(stint["lap_start"], stint["lap_end"])]["lap_time_s"].to_numpy()
    slope = truth.degradation[stint["compound"]] + truth.lap_trend
    np.testing.assert_allclose(np.diff(own), slope, atol=1e-9)


def test_safety_car_bunches_the_field() -> None:
    laps = race(safety_car=(24, 4)).laps
    begin = laps.groupby("lap")["start_time"].agg(lambda s: (s.max() - s.min()).total_seconds())
    assert begin[28] <= 19.001 < begin[24]
    assert set(laps.loc[laps["track_status"] == "sc", "lap"]) == {24, 25, 26, 27}
