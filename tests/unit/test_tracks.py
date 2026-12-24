"""Circuit shapes. Positions here are made by hand or by formula: nothing is downloaded."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import numpy as np
import pytest

from pitwall.data.demo import DEMO_RACE_ID, build_demo
from pitwall.data.openf1 import OpenF1Provider
from pitwall.data.schema import RaceRef
from pitwall.data.store import RaceStore
from pitwall.media.tracks import (
    STATIONS,
    NoCleanLapError,
    TrackStore,
    clean_laps_of,
    close_loop,
    synthetic_track,
)
from tests.unit.helpers import no_wait

LAP_S = 80.0
RADIUS = 600.0


def drive(seconds: np.ndarray, noise: float = 0.0) -> np.ndarray:
    """A circle with a hill of 30 m, driven twice as fast on one half as on the other."""
    share = (seconds / LAP_S) % 1.0
    round_ = np.where(share < 2 / 3, share * 0.75, 0.5 + (share - 2 / 3) * 1.5)
    angle = 2 * np.pi * round_
    scatter = np.random.default_rng(1).normal(0, noise, (len(seconds), 3))
    return (
        np.column_stack([RADIUS * np.cos(angle), RADIUS * np.sin(angle), 15 * (1 - np.cos(angle))])
        + scatter
    )


def test_a_known_lap_keeps_its_length_height_and_speed() -> None:
    t = np.arange(-1.5, LAP_S + 1.5, 0.27)
    stations, share, length = close_loop(t, drive(t, noise=0.5), 0.0, LAP_S)
    assert stations.shape == (STATIONS, 3)
    assert length == pytest.approx(2 * np.pi * RADIUS, rel=0.01)
    assert np.ptp(stations[:, 2]) == pytest.approx(30, abs=1)
    # Half the distance is behind the car after two thirds of the time.
    assert share[STATIONS // 2] == pytest.approx(2 / 3, abs=0.02)
    assert np.all(np.diff(share) > 0)
    # The loop is closed: the last step is as long as the others.
    steps = np.linalg.norm(np.diff(np.vstack([stations, stations[:1]]), axis=0), axis=1)
    assert steps[-1] == pytest.approx(np.median(steps), rel=0.1)


@pytest.mark.parametrize(
    ("keep", "reason"),
    [
        (lambda t: t < 50, "not fully covered"),
        (lambda t: (t < 30) | (t > 35), "missing"),
    ],
)
def test_a_lap_with_holes_is_refused(keep: object, reason: str) -> None:
    t = np.arange(-1.5, LAP_S + 1.5, 0.27)
    t = t[keep(t)]  # type: ignore[operator]
    with pytest.raises(NoCleanLapError, match=reason):
        close_loop(t, drive(t), 0.0, LAP_S)


def test_a_lap_that_ends_elsewhere_is_refused() -> None:
    t = np.arange(-1.5, LAP_S + 1.5, 0.27)
    with pytest.raises(NoCleanLapError, match="does not end"):
        close_loop(t, drive(t), 0.0, LAP_S - 5)


def test_the_demo_circuit_is_marked_and_survives_storage(tmp_path: Path) -> None:
    made = synthetic_track("synthetic-demo", 90.0)
    assert made.is_synthetic
    assert made.driver == ""
    outline = made.outline()
    assert all(0 <= v <= 1000 for point in outline for v in point)
    store = TrackStore(tmp_path)
    assert store.get(made.race_id) is None
    store.put(made)
    assert store.get(made.race_id) == made
    assert store.stored() == {"synthetic-demo"}


def test_clean_laps_are_green_and_away_from_the_pits(tmp_path: Path) -> None:
    store = RaceStore(tmp_path)
    build_demo(store)
    race = store.load(DEMO_RACE_ID)
    chosen = clean_laps_of(race)
    assert chosen
    times = [lap["lap_time_s"] for lap in chosen]
    assert times == sorted(times)
    for lap in chosen:
        assert lap["track_status"] == "green"
        assert not lap["is_in_lap"]
        assert not lap["is_out_lap"]


def test_positions_are_asked_for_once_and_only_for_the_lap(tmp_path: Path) -> None:
    asked: list[httpx.URL] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url)
        return httpx.Response(200, json=[{"date": "2025-06-01T13:00:01+00:00", "x": 1}])

    provider = OpenF1Provider(tmp_path, limiter=no_wait(), transport=httpx.MockTransport(answer))
    start = datetime(2025, 6, 1, 13, tzinfo=UTC)
    ref = RaceRef(
        race_id="2025-barcelona",
        season=2025,
        circuit="barcelona",
        name="Spanish Grand Prix",
        country="Spain",
        start_time=start,
        end_time=start + timedelta(hours=2),
        round=9,
        is_sprint_weekend=False,
        keys={"race": "9971"},
    )
    for _ in range(2):
        rows = provider.positions(ref, 81, 10, start, start + timedelta(seconds=80))
        assert rows[0]["x"] == 1
    assert len(asked) == 1
    params = dict(asked[0].params)
    assert asked[0].path.endswith("/location")
    assert params["driver_number"] == "81"
    assert params["date>"] < params["date<"]
