"""Normalized races on disk: one Parquet file per table, indexed by DuckDB."""

import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pandas as pd

from pitwall.data.errors import RaceNotFoundError
from pitwall.data.quality import Check, QualityReport
from pitwall.data.schema import SCHEMA_VERSION, SCHEMAS, RaceTables

_TABLES = """
CREATE TABLE IF NOT EXISTS races (
    race_id VARCHAR PRIMARY KEY, season INTEGER, round INTEGER, name VARCHAR, circuit VARCHAR,
    start_time TIMESTAMPTZ, is_synthetic BOOLEAN, sources VARCHAR, quality VARCHAR,
    schema_version INTEGER, fetched_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS quality_checks (
    race_id VARCHAR, position INTEGER, name VARCHAR, level VARCHAR, detail VARCHAR
);
"""


@dataclass(frozen=True)
class StoredRace:
    race_id: str
    season: int
    round: int | None
    name: str
    circuit: str
    is_synthetic: bool
    sources: str
    quality: str
    start_time: datetime
    # Whether anybody used intermediate or wet tyres.
    wet: bool


class RaceStore:
    def __init__(self, root: Path) -> None:
        self._races = root / "races"
        self._index = root / "index.duckdb"

    @contextmanager
    def _connect(self, *, write: bool = False) -> Iterator[duckdb.DuckDBPyConnection]:
        """Short-lived connection. Readers share the file; only one process may write."""
        if write or not self._index.exists():
            self._index.parent.mkdir(parents=True, exist_ok=True)
            connection = duckdb.connect(str(self._index))
            connection.execute(_TABLES)
        else:
            connection = duckdb.connect(str(self._index), read_only=True)
        try:
            yield connection
        finally:
            connection.close()

    def save(self, race: RaceTables, report: QualityReport) -> None:
        target = self._races / race.race_id
        self._races.mkdir(parents=True, exist_ok=True)
        # Write everything aside first, so a crash never leaves half a race behind.
        staging = Path(tempfile.mkdtemp(prefix=".partial-", dir=self._races))
        for name, frame in race.items():
            frame.to_parquet(staging / f"{name}.parquet", index=False)
        if target.exists():
            shutil.rmtree(target)
        staging.rename(target)

        info = race.races.iloc[0]
        sources = sorted({s for _, frame in race.items() for s in frame["source"].unique()})
        with self._connect(write=True) as db:
            db.begin()
            db.execute("DELETE FROM quality_checks WHERE race_id = ?", [race.race_id])
            db.execute(
                "INSERT OR REPLACE INTO races VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    race.race_id,
                    int(info["season"]),
                    None if pd.isna(info["round"]) else int(info["round"]),
                    str(info["name"]),
                    str(info["circuit"]),
                    info["start_time"].to_pydatetime(),
                    bool(info["is_synthetic"]),
                    ",".join(sources),
                    report.status,
                    SCHEMA_VERSION,
                    datetime.now(UTC),
                ],
            )
            db.executemany(
                "INSERT INTO quality_checks VALUES (?, ?, ?, ?, ?)",
                [[race.race_id, i, c.name, c.level, c.detail] for i, c in enumerate(report.checks)],
            )
            db.commit()

    def has(self, race_id: str) -> bool:
        """Whether the race is stored with the current schema."""
        with self._connect() as db:
            found = db.execute(
                "SELECT 1 FROM races WHERE race_id = ? AND schema_version = ?",
                [race_id, SCHEMA_VERSION],
            ).fetchone()
        return found is not None and (self._races / race_id).is_dir()

    def list(self, season: int | None = None) -> "list[StoredRace]":
        with self._connect() as db:
            rows = db.execute(
                "SELECT race_id, season, round, name, circuit, is_synthetic, sources, quality, "
                "start_time, race_id IN "
                "(SELECT race_id FROM quality_checks WHERE name = 'wet_tyres') "
                "FROM races WHERE schema_version = ? AND (? IS NULL OR season = ?) "
                "ORDER BY start_time",
                [SCHEMA_VERSION, season, season],
            ).fetchall()
        return [StoredRace(*row) for row in rows]

    def stamp(self) -> str:
        """Changes whenever a race is added or rebuilt."""
        with self._connect() as db:
            row = db.execute("SELECT count(*), max(fetched_at)::VARCHAR FROM races").fetchone()
        return str(row)

    def start_time(self, race_id: str) -> datetime:
        self._require(race_id)
        frame = pd.read_parquet(self._races / race_id / "races.parquet", columns=["start_time"])
        start: datetime = frame["start_time"].iloc[0].to_pydatetime()
        return start

    def _require(self, race_id: str) -> None:
        if not self.has(race_id):
            raise RaceNotFoundError(
                f"Race '{race_id}' is not stored.",
                "Fetch it with `pitwall data fetch <season> <circuit>`.",
            )

    def load(self, race_id: str) -> RaceTables:
        self._require(race_id)
        folder = self._races / race_id
        report = self.quality(race_id)
        notes = tuple(c.detail for c in report.checks if c.name == "note")
        rows = {name: pd.read_parquet(folder / f"{name}.parquet") for name in SCHEMAS}
        return RaceTables.build(rows, notes=notes)

    def quality(self, race_id: str) -> QualityReport:
        self._require(race_id)
        with self._connect() as db:
            rows = db.execute(
                "SELECT name, level, detail FROM quality_checks WHERE race_id = ? "
                "ORDER BY position",
                [race_id],
            ).fetchall()
        return QualityReport(race_id, tuple(Check(*row) for row in rows))
