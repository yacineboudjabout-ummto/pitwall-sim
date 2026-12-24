"""A hand-made OpenF1 server. Numbers are invented; only the response shape is real."""

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

T0 = datetime(2024, 6, 2, 13, 0, tzinfo=UTC)
LAP_S = 90.0
RACE, QUALIFYING = 501, 500


def at(seconds: float) -> str:
    return (T0 + timedelta(seconds=seconds)).isoformat()


def lap(number: int, lap_no: int, offset: float = 0.0, **extra: Any) -> dict[str, Any]:
    return {
        "session_key": RACE, "driver_number": number, "lap_number": lap_no,
        "date_start": at((lap_no - 1) * LAP_S + offset), "lap_duration": LAP_S,
        "duration_sector_1": 30.0, "duration_sector_2": 30.0, "duration_sector_3": 30.0,
        "is_pit_out_lap": False, **extra,
    }  # fmt: skip


def stint(
    number: int, no: int, start: int, end: int, compound: str | None, age: int = 0
) -> dict[str, Any]:
    return {
        "session_key": RACE, "driver_number": number, "stint_number": no, "lap_start": start,
        "lap_end": end, "compound": compound, "tyre_age_at_start": age,
    }  # fmt: skip


def pit(number: int, lap_no: int, exit_s: float, lane: float | None = 22.0) -> dict[str, Any]:
    return {
        "session_key": RACE, "driver_number": number, "lap_number": lap_no, "date": at(exit_s),
        "lane_duration": lane, "stop_duration": 2.5, "pit_duration": lane,
    }  # fmt: skip


def control(
    seconds: float, message: str, category: str = "SafetyCar", **extra: Any
) -> dict[str, Any]:
    return {
        "session_key": RACE, "date": at(seconds), "lap_number": 1, "category": category,
        "flag": None, "scope": None, "sector": None, "driver_number": None, "message": message, **extra,
    }  # fmt: skip


def result(number: int, position: int | None, laps: int | None, **extra: Any) -> dict[str, Any]:
    return {
        "session_key": RACE, "driver_number": number, "position": position, "number_of_laps": laps,
        "points": 0.0, "dnf": False, "dns": False, "dsq": False, "duration": None, **extra,
    }  # fmt: skip


def tables() -> dict[str, list[dict[str, Any]]]:
    """Ten laps, two finishers, one early retirement, one driver who never starts."""
    session = {
        "meeting_key": 50, "circuit_key": 70, "circuit_short_name": "Yas Marina Circuit",
        "country_name": "United Arab Emirates", "is_cancelled": False,
        "date_start": at(0), "date_end": at(7200),
    }  # fmt: skip
    cancelled = {
        **session,
        "meeting_key": 51,
        "session_key": 601,
        "session_name": "Race",
        "is_cancelled": True,
    }
    return {
        "sessions": [
            {**session, "session_key": QUALIFYING, "session_name": "Qualifying"},
            {**session, "session_key": RACE, "session_name": "Race"},
            cancelled,
        ],
        "meetings": [{"meeting_key": 50, "meeting_name": "Test Grand Prix"}],
        "drivers": [
            {
                "session_key": RACE, "driver_number": n, "name_acronym": f"D{n:02}",
                "full_name": f"Driver {n}", "team_name": "Team", "team_colour": "FFFFFF",
            }
            for n in (1, 2, 3, 4)
        ],
        "laps": [
            *(lap(1, i) for i in range(1, 11)),
            *(lap(2, i, 1.0) for i in range(1, 11)),
            *(lap(3, i, 2.0) for i in range(1, 4)),
        ],
        "stints": [
            stint(1, 1, 1, 5, "MEDIUM"), stint(1, 2, 6, 10, "HARD"),
            stint(2, 1, 1, 7, "SOFT", 3), stint(2, 2, 8, 10, "HARD"),
            stint(3, 1, 1, 3, "HARD"),
        ],
        "pit": [pit(1, 5, 5 * LAP_S + 20), pit(2, 7, 7 * LAP_S + 20)],
        "race_control": [
            control(0, "SESSION STARTED", "SessionStatus"),
            control(6.5 * LAP_S, "SAFETY CAR DEPLOYED"),
            control(8.5 * LAP_S, "TRACK CLEAR", "Flag", flag="CLEAR", scope="Track"),
            control(10 * LAP_S, "CHEQUERED FLAG", "Flag", flag="CHEQUERED", scope="Track"),
        ],
        "weather": [
            {
                "session_key": RACE, "date": at(0), "air_temperature": 25.0, "track_temperature": 35.0,
                "humidity": 40.0, "pressure": 1000.0, "rainfall": 0, "wind_speed": 1.0, "wind_direction": 90,
            }
        ],
        "session_result": [
            result(1, 1, 10, points=25.0, duration=900.0), result(2, 2, 10, points=18.0),
            result(3, None, 2, dnf=True), result(4, None, 0, dns=True),
        ],
        "starting_grid": [
            {"session_key": QUALIFYING, "driver_number": n, "position": n} for n in (1, 2, 3)
        ],
    }  # fmt: skip


class FakeOpenF1:
    def __init__(self, data: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self.data = data or tables()
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        rows = self.data[request.url.path.rsplit("/", 1)[-1]]
        keys = request.url.params.get_list("session_key")
        if keys:
            rows = [r for r in rows if str(r["session_key"]) in keys]
        if not rows:
            return httpx.Response(404, json={"detail": "No results found."})
        return httpx.Response(200, json=rows)
