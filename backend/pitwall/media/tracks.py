"""Circuits in three dimensions, from the positions of one car on one clean lap.

OpenF1 gives positions in tenths of a metre about 3.7 times a second, without the car's place across
the track (docs/SOURCES.md). The result is the line one car drove, not a survey: its length and
heights are measured, its width is not known.
"""

import json
from collections.abc import Callable, Hashable, Iterator, Sequence
from dataclasses import asdict, dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import structlog
from scipy.interpolate import PchipInterpolator, splev, splprep, splrep

from pitwall.data.errors import DataError, ProviderUnavailableError
from pitwall.data.openf1 import OpenF1Provider
from pitwall.data.schema import RaceTables
from pitwall.data.store import RaceStore

log = structlog.get_logger(__name__)
# Raise when stored shapes of an older version must be built again.
VERSION = 1
UNITS_PER_METRE = 10.0
STATIONS = 400
OUTLINE_POINTS = 100
# Positions scatter by about this much around a smooth line, in metres.
NOISE_M = 1.2
NOISE_HEIGHT_M = 0.4
# A lap whose ends lie further apart than this, or with a longer hole, is not used.
MAX_OPEN_M = 120.0
MAX_HOLE_S = 2.0
LAPS_TO_TRY = 8
MARGIN = timedelta(seconds=1.5)


class NoCleanLapError(DataError):
    """No lap of the race gives a usable shape."""


@dataclass(frozen=True)
class Track:
    """Stations at equal distances around a closed line, starting at the timing line."""

    version: int
    race_id: str
    is_synthetic: bool
    # The lap the shape comes from. Empty for an invented circuit.
    driver: str
    lap: int
    lap_time_s: float
    length_m: float
    climb_m: float
    x: list[float]
    y: list[float]
    z: list[float]
    # Share of the lap time gone at each station, so that cars slow down for corners.
    time: list[float]

    def outline(self) -> list[tuple[int, int]]:
        """The shape from above, fitted into a square of 1000, for small drawings."""
        step = len(self.x) // OUTLINE_POINTS
        x, y = np.array(self.x[::step]), np.array(self.y[::step])
        size = max(np.ptp(x), np.ptp(y))
        u = (x - (x.max() + x.min()) / 2) / size * 1000 + 500
        v = (y - (y.max() + y.min()) / 2) / size * 1000 + 500
        # Screens count downwards.
        return [(round(a), round(1000 - b)) for a, b in zip(u, v, strict=True)]


def close_loop(
    t: np.ndarray, xyz: np.ndarray, start: float, duration: float
) -> tuple[np.ndarray, np.ndarray, float]:
    """Smooth stations at equal distances, the share of lap time at each, and the length."""
    order = np.argsort(t)
    t, xyz = t[order], xyz[order]
    moved = np.r_[True, np.any(np.diff(xyz[:, :2], axis=0) != 0, axis=1)]
    t, xyz = t[moved], xyz[moved]
    inside = (t > start) & (t < start + duration)
    edges = np.array([start, start + duration])
    if inside.sum() < 50 or t[0] > start or t[-1] < start + duration:
        raise NoCleanLapError("The lap is not fully covered.", "Try another lap.")
    ends = np.column_stack([np.interp(edges, t, xyz[:, axis]) for axis in range(3)])
    if np.linalg.norm(ends[1, :2] - ends[0, :2]) > MAX_OPEN_M:
        raise NoCleanLapError("The lap does not end where it began.", "Try another lap.")
    times = np.r_[start, t[inside], start + duration]
    if np.diff(times).max() > MAX_HOLE_S:
        raise NoCleanLapError("Positions are missing on this lap.", "Try another lap.")
    # Both ends are the same place: spread what separates them over the lap.
    points = np.vstack([ends[0], xyz[inside], ends[1]])
    points -= np.outer((times - start) / duration, ends[1] - ends[0])
    walked = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(points[:, :2], axis=0), axis=1))]
    keep = np.r_[True, np.diff(walked) > 0.5]
    keep[-1] = True
    points, times, u = points[keep], times[keep], walked[keep] / walked[-1]
    count = len(u)
    flat, _ = splprep(points[:, :2].T, u=u, s=count * 2 * NOISE_M**2, per=True)
    height = splrep(u, points[:, 2], s=count * NOISE_HEIGHT_M**2, per=True)

    fine = np.linspace(0, 1, 8 * STATIONS + 1)
    x, y = splev(fine, flat)
    line = np.column_stack([x, y, splev(fine, height)])
    distance = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
    at = np.interp(np.linspace(0, distance[-1], STATIONS + 1), distance, fine)[:-1]
    share = PchipInterpolator(u, (times - start) / duration)(at)
    x, y = splev(at, flat)
    stations = np.column_stack([x, y, splev(at, height)])
    return stations, _steady(np.r_[share, 1.0]), float(distance[-1])


def _steady(share: np.ndarray) -> np.ndarray:
    """Even out the time spent between stations, across the timing line as well."""
    spent = np.maximum(np.diff(share), 1e-6)
    half = 4
    around = np.r_[spent[-half:], spent, spent[:half]]
    spent = np.convolve(around, np.ones(2 * half + 1) / (2 * half + 1), mode="valid")
    steady: np.ndarray = np.r_[0.0, np.cumsum(spent)[:-1]] / spent.sum()
    return steady


def as_track(
    race_id: str, stations: np.ndarray, share: np.ndarray, length: float, **lap: object
) -> Track:
    middle = np.r_[(stations[:, :2].max(axis=0) + stations[:, :2].min(axis=0)) / 2, 0.0]
    middle[2] = stations[:, 2].min()
    x, y, z = np.round(stations - middle, 1).T.tolist()
    return Track(
        version=VERSION,
        race_id=race_id,
        length_m=round(length, 1),
        climb_m=round(float(np.ptp(stations[:, 2])), 1),
        x=x,
        y=y,
        z=z,
        time=np.round(share, 5).tolist(),
        **lap,  # type: ignore[arg-type]
    )


def clean_laps_of(race: RaceTables) -> list[dict[Hashable, Any]]:
    """The fastest green laps away from the pits, at most one per driver."""
    laps = race.laps
    usable = laps[
        (laps["track_status"] == "green")
        & ~laps["is_in_lap"].fillna(False).astype(bool)
        & ~laps["is_out_lap"].fillna(False).astype(bool)
        & (laps["lap"] > 1)
        & laps["lap_time_s"].notna()
        & laps["start_time"].notna()
    ]
    best = usable.sort_values("lap_time_s").drop_duplicates("driver_number")
    codes = race.drivers[["driver_number", "code"]]
    return best.merge(codes, on="driver_number").head(LAPS_TO_TRY).to_dict("records")


def build_track(race: RaceTables, provider: OpenF1Provider) -> Track:
    season = int(race.races["season"].iloc[0])
    ref = next((r for r in provider.list_races(season) if r.race_id == race.race_id), None)
    if ref is None:
        raise NoCleanLapError(f"OpenF1 does not list {race.race_id}.", "Try again later.")
    reason = "No clean lap was driven."
    for lap in clean_laps_of(race):
        start: pd.Timestamp = lap["start_time"]
        duration = float(lap["lap_time_s"])
        number, count = int(lap["driver_number"]), int(lap["lap"])
        rows = provider.positions(
            ref,
            number,
            count,
            (start - MARGIN).to_pydatetime(),
            (start + timedelta(seconds=duration) + MARGIN).to_pydatetime(),
        )
        if len(rows) < 50:
            reason = "OpenF1 has no positions for its fastest laps."
            continue
        when = pd.to_datetime([r["date"] for r in rows], utc=True, format="ISO8601")
        t = (when - start).total_seconds().to_numpy()
        xyz = np.array([[r["x"], r["y"], r["z"]] for r in rows], float) / UNITS_PER_METRE
        try:
            stations, share, length = close_loop(t, xyz, 0.0, duration)
        except NoCleanLapError as error:
            reason = str(error)
            continue
        return as_track(
            race.race_id,
            stations,
            share,
            length,
            is_synthetic=False,
            driver=str(lap["code"]),
            lap=count,
            lap_time_s=duration,
        )
    raise NoCleanLapError(f"No shape for {race.race_id}: {reason}", "The app works without it.")


def synthetic_track(race_id: str, lap_time_s: float) -> Track:
    """An invented circuit for the demo race. It copies no real one."""
    corners = np.array(
        [
            [0, 0, 6], [420, 10, 9], [760, -40, 14], [930, 130, 20], [820, 330, 27],
            [560, 330, 25], [470, 480, 21], [640, 690, 16], [500, 860, 9], [180, 800, 3],
            [110, 580, 0], [-150, 520, 2], [-420, 620, 8], [-640, 430, 15], [-560, 170, 12],
            [-300, 20, 7],
        ],
        float,
    )  # fmt: skip
    closed = np.vstack([corners, corners[:1]])
    walked = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))]
    curve, _ = splprep(closed.T, u=walked / walked[-1], s=0, per=True)
    fine = np.linspace(0, 1, 8 * STATIONS + 1)
    line = np.column_stack(splev(fine, curve))
    distance = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
    at = np.interp(np.linspace(0, distance[-1], STATIONS + 1), distance, fine)[:-1]
    stations = np.column_stack(splev(at, curve))
    # Slower where the line bends: speed from a fixed grip, capped on the straights.
    d1, d2 = (np.column_stack(splev(at, curve, der=n)) for n in (1, 2))
    bend = np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]) / np.linalg.norm(d1, axis=1) ** 3
    speed = np.minimum(88.0, np.sqrt(32.0 / np.maximum(bend, 1e-6)))
    kernel = np.ones(15) / 15
    speed = np.convolve(np.r_[speed[-7:], speed, speed[:7]], kernel, mode="valid")
    share = np.r_[0.0, np.cumsum(1 / speed)]
    return as_track(
        race_id,
        stations,
        share[:-1] / share[-1],
        float(distance[-1]),
        is_synthetic=True,
        driver="",
        lap=0,
        lap_time_s=round(lap_time_s, 3),
    )


class TrackStore:
    """One small JSON file per circuit and season, beside the race data."""

    def __init__(self, root: Path) -> None:
        self._folder = root / "tracks"

    def _path(self, race_id: str) -> Path:
        return self._folder / f"{race_id}.json"

    def stored(self) -> set[str]:
        return {path.stem for path in self._folder.glob("*.json")}

    def get(self, race_id: str) -> Track | None:
        path = self._path(race_id)
        if not path.exists():
            return None
        found = json.loads(path.read_text())
        return Track(**found) if found.get("version") == VERSION else None

    def put(self, track: Track) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        path = self._path(track.race_id)
        partial = path.with_suffix(".part")
        partial.write_text(json.dumps(asdict(track), separators=(",", ":")))
        partial.replace(path)


def fetch_tracks(
    root: Path,
    race_ids: Sequence[str] | None = None,
    provider: OpenF1Provider | None = None,
    announce: Callable[[int], None] = lambda _total: None,
) -> Iterator[tuple[str, str]]:
    """Build every missing shape. Yields the race and "stored" or why there is none."""
    races, tracks = RaceStore(root), TrackStore(root)
    source = provider or OpenF1Provider(root / "raw")
    wanted = [
        r.race_id
        for r in races.list()
        if not r.is_synthetic
        and (race_ids is None or r.race_id in race_ids)
        and tracks.get(r.race_id) is None
    ]
    announce(len(wanted))
    for race_id in wanted:
        try:
            tracks.put(build_track(races.load(race_id), source))
        except ProviderUnavailableError:
            raise
        except DataError as error:
            log.warning("no track", race=race_id, reason=str(error))
            yield race_id, str(error)
        else:
            yield race_id, "stored"
