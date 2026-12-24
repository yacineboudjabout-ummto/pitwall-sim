from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

pytest.importorskip("fastf1")

from pitwall.data import fastf1_provider
from pitwall.data.errors import AuthenticationRequiredError
from pitwall.data.openf1 import OpenF1Provider
from pitwall.data.schema import RaceRef
from tests.unit.openf1_fake import T0

REF = RaceRef(
    race_id="2024-yas-marina", season=2024, circuit="yas-marina", name="Test", country="UAE",
    start_time=T0, end_time=T0 + timedelta(hours=2), round=1,
)  # fmt: skip


def td(seconds: float | None) -> pd.Timedelta:
    return pd.NaT if seconds is None else pd.Timedelta(seconds=seconds)  # type: ignore[return-value]


def session() -> SimpleNamespace:
    """Six laps, one stop on lap 3, in FastF1's column layout. Invented numbers."""
    laps = [
        {
            "DriverNumber": "7", "LapNumber": float(i), "LapStartTime": td((i - 1) * 90), "LapTime": td(90),
            "Sector1Time": td(30), "Sector2Time": td(30), "Sector3Time": td(30),
            "Stint": 1.0 if i <= 3 else 2.0, "Compound": "SOFT" if i <= 3 else "HARD",
            "TyreLife": float(i + 2 if i <= 3 else i - 3),
            "PitInTime": td(265 if i == 3 else None), "PitOutTime": td(287 if i == 4 else None),
        }
        for i in range(1, 7)
    ]  # fmt: skip
    t0 = datetime(2024, 6, 2, 13)
    return SimpleNamespace(
        t0_date=pd.Timestamp(t0),
        laps=pd.DataFrame(laps),
        session_status=pd.DataFrame({"Time": [td(0), td(540)], "Status": ["Started", "Finished"]}),
        race_control_messages=pd.DataFrame(
            [{"Time": pd.Timestamp(t0) + td(100), "Category": "SafetyCar", "Message": "VSC DEPLOYED", "Lap": 2}]
        ),
        weather_data=pd.DataFrame(
            [{"Time": td(0), "AirTemp": 20.0, "TrackTemp": 30.0, "Humidity": 50.0, "Pressure": 1000.0,
              "Rainfall": False, "WindSpeed": 1.0, "WindDirection": 10}]
        ),
        results=pd.DataFrame(
            [{"DriverNumber": "7", "Abbreviation": "TST", "FullName": "Test", "TeamName": "Team",
              "TeamColor": "", "ClassifiedPosition": "1", "GridPosition": 1.0, "Points": 25.0, "Laps": 6.0}]
        ),
    )  # fmt: skip


def test_converts_a_session() -> None:
    race = fastf1_provider.from_session(REF, session())
    assert race.stints[["compound", "lap_start", "lap_end", "tyre_age_at_start"]].values.tolist() == [
        ["SOFT", 1, 3, 2], ["HARD", 4, 6, 0],
    ]  # fmt: skip
    [stop] = race.pit_stops.to_dict("records")
    assert (stop["lap"], stop["kind"], stop["lane_time_s"]) == (3, "stop", 22.0)
    assert race.track_status["status"].tolist() == ["vsc"]
    assert (race.laps["source"] == "fastf1").all()


def test_missing_login_explains_the_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("F1_USERNAME", raising=False)
    monkeypatch.delenv("F1_PASSWORD", raising=False)
    monkeypatch.setattr(fastf1_provider, "_has_token", lambda: False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    provider = fastf1_provider.FastF1Provider(tmp_path, OpenF1Provider(tmp_path))
    with pytest.raises(AuthenticationRequiredError, match="OpenF1 works without a login"):
        provider.load(REF)
