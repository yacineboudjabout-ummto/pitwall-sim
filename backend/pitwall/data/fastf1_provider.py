"""Optional FastF1 adapter.

Most FastF1 data needs a paid F1TV subscription. This adapter is tested against hand-made
sessions only: nobody with a subscription has run it against the live service yet.
"""

import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from pitwall.data.errors import (
    AuthenticationRequiredError,
    ProviderUnavailableError,
    RaceNotFoundError,
)
from pitwall.data.normalize import Row, normalize
from pitwall.data.openf1 import OpenF1Provider
from pitwall.data.schema import RaceRef, RaceTables

LOGIN_HINT = (
    "Set F1_USERNAME and F1_PASSWORD, or run `python -m fastf1 auth f1tv --authenticate`. "
    "It needs an F1TV Access, Pro or Premium subscription. OpenF1 works without a login."
)
SESSION_MESSAGES = {
    "Started": "SESSION STARTED",
    "Aborted": "SESSION ABORTED",
    "Finished": "SESSION FINISHED",
}


def _fastf1() -> Any:
    try:
        import fastf1
        import fastf1.exceptions
    except ImportError as error:
        raise ProviderUnavailableError(
            "FastF1 is not installed.", "Run `uv sync --extra fastf1`, or use OpenF1."
        ) from error
    return fastf1


class FastF1Provider:
    """Uses OpenF1 for the calendar, so race identifiers match across sources."""

    name = "fastf1"

    def __init__(self, cache_dir: Path, calendar: OpenF1Provider) -> None:
        self._cache_dir = cache_dir / "fastf1"
        self._calendar = calendar

    def list_races(self, season: int) -> list[RaceRef]:
        return self._calendar.list_races(season)

    def load(self, ref: RaceRef) -> RaceTables:
        fastf1 = _fastf1()
        has_login = bool(os.environ.get("F1_USERNAME") and os.environ.get("F1_PASSWORD"))
        if not has_login and not sys.stdin.isatty() and not _has_token():
            # FastF1 would otherwise wait for a password nobody can type.
            raise AuthenticationRequiredError("FastF1 needs an F1TV login.", LOGIN_HINT)
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        fastf1.Cache.enable_cache(str(self._cache_dir))
        try:
            session = fastf1.get_session(ref.season, ref.round, "R")
            session.load(laps=True, telemetry=False, weather=True, messages=True)
            return from_session(ref, session)
        except fastf1.exceptions.F1AuthError as error:
            raise AuthenticationRequiredError(
                f"F1TV sign-in failed: {error}", LOGIN_HINT
            ) from error
        except (fastf1.exceptions.DataNotLoadedError, fastf1.exceptions.NoLapDataError) as error:
            raise RaceNotFoundError(
                f"FastF1 has no lap data for {ref.name} {ref.season}.", LOGIN_HINT
            ) from error
        except fastf1.exceptions.RateLimitExceededError as error:
            raise ProviderUnavailableError(
                "FastF1 hit a rate limit.", "Wait an hour and try again."
            ) from error


def _has_token() -> bool:
    from fastf1.internals.f1account import token_manager

    stored = token_manager.get_stored()
    return stored is not None and bool(stored.is_valid())


def _seconds(value: Any) -> float | None:
    return None if pd.isna(value) else float(pd.Timedelta(value).total_seconds())


def _integer(value: Any) -> int | None:
    return None if pd.isna(value) or value == "" else int(float(value))


def _text(value: Any) -> str | None:
    return None if pd.isna(value) or value == "" else str(value)


def _utc(value: Any) -> str:
    stamp = pd.Timestamp(value)
    stamp = stamp.tz_localize(UTC) if stamp.tz is None else stamp.tz_convert(UTC)
    return str(stamp.isoformat())


def from_session(ref: RaceRef, session: Any) -> RaceTables:
    """Convert a loaded FastF1 session to the shared row format."""
    t0: datetime = pd.Timestamp(session.t0_date).to_pydatetime()

    def clock(offset: Any) -> str:
        return _utc(t0 + timedelta(seconds=_seconds(offset) or 0.0))

    laps = session.laps
    raw: dict[str, list[Row]] = {
        "laps": [
            {
                "driver_number": int(lap["DriverNumber"]),
                "lap_number": int(lap["LapNumber"]),
                "date_start": clock(lap["LapStartTime"]) if pd.notna(lap["LapStartTime"]) else None,
                "lap_duration": _seconds(lap["LapTime"]),
                "duration_sector_1": _seconds(lap["Sector1Time"]),
                "duration_sector_2": _seconds(lap["Sector2Time"]),
                "duration_sector_3": _seconds(lap["Sector3Time"]),
                "is_pit_out_lap": pd.notna(lap["PitOutTime"]),
            }
            for _, lap in laps.iterrows()
        ],
        "stints": [],
        "pit": [],
    }
    for number, own in laps.sort_values("LapNumber").groupby("DriverNumber"):
        for stint, group in own.dropna(subset=["Stint"]).groupby("Stint"):
            life = group["TyreLife"].iloc[0]
            raw["stints"].append(
                {
                    "driver_number": int(str(number)),
                    "stint_number": int(float(str(stint))),
                    "lap_start": int(group["LapNumber"].iloc[0]),
                    "lap_end": int(group["LapNumber"].iloc[-1]),
                    "compound": _text(group["Compound"].iloc[0]),
                    # TyreLife counts the lap itself, so the age at the start is one less.
                    "tyre_age_at_start": 0 if pd.isna(life) else max(0, int(life) - 1),
                }
            )
        entered = own.dropna(subset=["PitInTime"]).set_index("LapNumber")["PitInTime"]
        left = own.dropna(subset=["PitOutTime"]).set_index("LapNumber")["PitOutTime"]
        for lap_number, begin in entered.items():
            end = left.get(float(str(lap_number)) + 1)
            if end is None:
                continue
            raw["pit"].append(
                {
                    "driver_number": int(str(number)),
                    "lap_number": int(float(str(lap_number))),
                    "date": clock(end),
                    "lane_duration": _seconds(end - begin),
                    "stop_duration": None,
                }
            )
    blank = {"flag": None, "scope": None, "sector": None, "driver_number": None}
    raw["race_control"] = [
        {
            "date": _utc(m["Time"]),
            "lap_number": _integer(m.get("Lap")),
            "category": str(m["Category"]),
            "flag": _text(m.get("Flag")),
            "scope": _text(m.get("Scope")),
            "sector": _integer(m.get("Sector")),
            "driver_number": _integer(m.get("RacingNumber")),
            "message": str(m["Message"]),
        }
        for _, m in session.race_control_messages.iterrows()
    ] + [
        {
            "date": clock(s["Time"]),
            "lap_number": None,
            "category": "SessionStatus",
            "message": SESSION_MESSAGES[s["Status"]],
            **blank,
        }
        for _, s in session.session_status.iterrows()
        if s["Status"] in SESSION_MESSAGES
    ]
    raw["weather"] = [
        {
            "date": clock(w["Time"]),
            "air_temperature": w["AirTemp"],
            "track_temperature": w["TrackTemp"],
            "humidity": w["Humidity"],
            "pressure": w["Pressure"],
            "rainfall": int(bool(w["Rainfall"])),
            "wind_speed": w["WindSpeed"],
            "wind_direction": w["WindDirection"],
        }
        for _, w in session.weather_data.iterrows()
    ]
    raw["drivers"], raw["session_result"], grid = [], [], []
    for _, r in session.results.iterrows():
        number = int(r["DriverNumber"])
        placed = str(r["ClassifiedPosition"])
        raw["drivers"].append(
            {
                "driver_number": number,
                "name_acronym": r["Abbreviation"],
                "full_name": r["FullName"],
                "team_name": r["TeamName"],
                "team_colour": _text(r["TeamColor"]),
            }
        )
        raw["session_result"].append(
            {
                "driver_number": number,
                "position": int(placed) if placed.isdigit() else None,
                "number_of_laps": _integer(r["Laps"]),
                "duration": None,
                "points": 0.0 if pd.isna(r["Points"]) else float(r["Points"]),
                "dnf": placed == "R",
                "dns": placed in ("W", "F"),
                "dsq": placed in ("D", "E"),
            }
        )
        if slot := _integer(r["GridPosition"]):
            grid.append({"driver_number": number, "position": slot})
    return normalize("fastf1", ref, raw, grid)
