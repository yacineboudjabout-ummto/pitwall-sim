"""The normalized race schema that every provider must return."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, fields, replace
from datetime import datetime
from typing import Any

import pandas as pd
import pandera.pandas as pa

from pitwall.data.errors import SchemaError

SCHEMA_VERSION = 2
UTC_US = "datetime64[us, UTC]"
DRY_COMPOUNDS = ("SOFT", "MEDIUM", "HARD")
COMPOUNDS = (*DRY_COMPOUNDS, "INTERMEDIATE", "WET", "UNKNOWN")
# Highest priority last: a lap touched by several takes the last one.
TRACK_STATUSES = ("green", "yellow", "vsc", "sc", "red")
SOURCES = ("openf1", "jolpica", "fastf1", "synthetic")
RESULT_STATUSES = ("finished", "dnf", "dns", "dsq", "unclassified")


def _text(*, nullable: bool = False, isin: tuple[str, ...] | None = None) -> pa.Column:
    return pa.Column("string", pa.Check.isin(isin) if isin else None, nullable=nullable)


def _int(low: int | None = None, *, nullable: bool = False) -> pa.Column:
    return pa.Column("Int64", pa.Check.ge(low) if low is not None else None, nullable=nullable)


def _real(low: float | None = None) -> pa.Column:
    return pa.Column("float64", pa.Check.ge(low) if low is not None else None, nullable=True)


def _time(*, nullable: bool = False) -> pa.Column:
    return pa.Column(UTC_US, nullable=nullable)


def _table(
    unique: list[str] | None, checks: list[pa.Check] | None = None, **columns: pa.Column
) -> pa.DataFrameSchema:
    base = {"race_id": _text(), **columns, "source": _text(isin=SOURCES)}
    return pa.DataFrameSchema(base, strict=True, coerce=True, unique=unique, checks=checks)


_STINT_RUNS_FORWARD = pa.Check(
    lambda stints: stints["lap_end"] >= stints["lap_start"] - 1, error="stint_runs_forward"
)


SCHEMAS: Mapping[str, pa.DataFrameSchema] = {
    "races": _table(
        ["race_id"],
        season=_int(1950),
        round=_int(1, nullable=True),
        name=_text(),
        circuit=_text(),
        country=_text(),
        start_time=_time(),
        laps_completed=_int(0),
        is_sprint_weekend=pa.Column("boolean", nullable=True),
        is_synthetic=pa.Column("bool"),
    ),
    "drivers": _table(
        ["race_id", "driver_number"],
        driver_number=_int(0),
        code=_text(),
        full_name=_text(),
        team=_text(),
        team_colour=_text(nullable=True),
    ),
    "laps": _table(
        ["race_id", "driver_number", "lap"],
        driver_number=_int(0),
        lap=_int(1),
        lap_time_s=_real(0),
        sector_1_s=_real(0),
        sector_2_s=_real(0),
        sector_3_s=_real(0),
        start_time=_time(nullable=True),
        position=_int(1, nullable=True),
        is_in_lap=pa.Column("bool"),
        is_out_lap=pa.Column("bool"),
        track_status=_text(isin=TRACK_STATUSES),
    ),
    # lap_end == lap_start - 1 is a zero-lap stint: a tyre set changed under a red flag
    # before its first lap was completed. It still counts as a set used.
    "stints": _table(
        ["race_id", "driver_number", "stint"],
        [_STINT_RUNS_FORWARD],
        driver_number=_int(0),
        stint=_int(1),
        lap_start=_int(1),
        lap_end=_int(0),
        compound=_text(isin=COMPOUNDS),
        tyre_age_at_start=_int(0),
    ),
    # kind "transit" is a trip through the pit lane without a tyre change.
    "pit_stops": _table(
        None,
        driver_number=_int(0),
        lap=_int(1),
        kind=_text(isin=("stop", "transit")),
        lane_time_s=_real(0),
        stationary_time_s=_real(0),
        track_status=_text(isin=TRACK_STATUSES),
        time=_time(nullable=True),
    ),
    # Only non-green periods. Rows never overlap.
    "track_status": _table(
        None,
        status=_text(isin=TRACK_STATUSES[1:]),
        start_time=_time(),
        end_time=_time(),
        lap_start=_int(1),
        lap_end=_int(1),
    ),
    "weather": _table(
        None,
        time=_time(),
        air_temp_c=_real(),
        track_temp_c=_real(),
        humidity_pct=_real(0),
        pressure_hpa=_real(0),
        is_raining=pa.Column("boolean", nullable=True),
        wind_speed_ms=_real(0),
        wind_direction_deg=_real(0),
    ),
    "race_control": _table(
        None,
        time=_time(),
        lap=_int(0, nullable=True),
        category=_text(),
        flag=_text(nullable=True),
        scope=_text(nullable=True),
        sector=_int(0, nullable=True),
        driver_number=_int(0, nullable=True),
        message=_text(),
    ),
    "results": _table(
        ["race_id", "driver_number"],
        driver_number=_int(0),
        position=_int(1, nullable=True),
        grid=_int(1, nullable=True),
        laps=_int(0),
        status=_text(isin=RESULT_STATUSES),
        race_time_s=_real(0),
        points=_real(0),
    ),
    # Long runs of the weekend's practice sessions, all driven before the race.
    "practice_runs": _table(
        None,
        session=_text(),
        end_time=_time(),
        driver_number=_int(0),
        compound=_text(isin=DRY_COMPOUNDS),
        laps=_int(1),
        seconds_per_lap=_real(),
        weight=_real(0),
    ),
}


def make_table(name: str, rows: list[dict[str, Any]] | pd.DataFrame) -> pd.DataFrame:
    """Build one normalized table, or raise SchemaError listing what is wrong."""
    schema = SCHEMAS[name]
    columns = list(schema.columns)
    if isinstance(rows, pd.DataFrame):
        frame = rows
    else:
        # Object columns keep None and integers intact until pandera casts them.
        frame = pd.DataFrame(rows, columns=columns, dtype=object)
    unexpected = set(frame.columns) - set(columns)
    missing = set(columns) - set(frame.columns)
    if unexpected or missing:
        raise SchemaError(
            f"Table '{name}' has missing columns {sorted(missing)} "
            f"and unexpected columns {sorted(unexpected)}.",
            "This is a bug in a data adapter. Please report it.",
        )
    frame = frame[columns].copy()
    for column, spec in schema.columns.items():
        if str(spec.dtype).startswith("datetime64"):
            frame[column] = pd.to_datetime(frame[column], utc=True, format="ISO8601").astype(UTC_US)
        elif str(spec.dtype) == "float64":
            frame[column] = pd.to_numeric(frame[column]).astype("float64")
    try:
        valid = schema.validate(frame, lazy=True)
    except (pa.errors.SchemaErrors, pa.errors.SchemaError) as error:
        cases = getattr(error, "failure_cases", None)
        detail = cases.head(5).to_string(index=False) if isinstance(cases, pd.DataFrame) else error
        raise SchemaError(
            f"Table '{name}' failed validation:\n{detail}\n",
            "The source sent data we do not handle. Please report the race.",
        ) from error
    return valid.reset_index(drop=True)


@dataclass(frozen=True)
class RaceRef:
    """A race a provider can load. `keys` holds the provider's own identifiers."""

    race_id: str
    season: int
    circuit: str
    name: str
    country: str
    start_time: datetime
    end_time: datetime
    round: int | None = None
    is_sprint_weekend: bool | None = None
    keys: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class RaceTables:
    """The normalized tables of one race."""

    races: pd.DataFrame
    drivers: pd.DataFrame
    laps: pd.DataFrame
    stints: pd.DataFrame
    pit_stops: pd.DataFrame
    track_status: pd.DataFrame
    weather: pd.DataFrame
    race_control: pd.DataFrame
    results: pd.DataFrame
    practice_runs: pd.DataFrame
    # Repairs made while normalizing, shown in the quality report.
    notes: tuple[str, ...] = ()
    # Results derived from these tables, kept because fits ask for them again and again. Not part
    # of the race: a changed copy starts empty.
    derived: dict[str, Any] = field(default_factory=dict, init=False, repr=False, compare=False)

    @classmethod
    def build(
        cls,
        rows: Mapping[str, list[dict[str, Any]] | pd.DataFrame],
        notes: tuple[str, ...] = (),
    ) -> "RaceTables":
        frames = {name: make_table(name, rows.get(name, [])) for name in SCHEMAS}
        return cls(**frames, notes=notes)

    def items(self) -> Iterator[tuple[str, pd.DataFrame]]:
        for f in fields(self):
            if f.name in SCHEMAS:
                yield f.name, getattr(self, f.name)

    def with_tables(self, notes: tuple[str, ...] = (), **tables: pd.DataFrame) -> "RaceTables":
        checked: dict[str, Any] = {n: make_table(n, frame) for n, frame in tables.items()}
        return replace(self, **checked, notes=(*self.notes, *notes))

    @property
    def race_id(self) -> str:
        return str(self.races["race_id"].iloc[0])
