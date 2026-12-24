from datetime import UTC, datetime, timedelta
from typing import Any

from pitwall.data.control import Period, status_between, track_periods

T0 = datetime(2024, 1, 1, 13, tzinfo=UTC)


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def msg(minutes: float, message: str, category: str = "SafetyCar", **extra: Any) -> dict[str, Any]:
    base = {"flag": None, "scope": None, "sector": None}
    return {"time": at(minutes), "message": message, "category": category, **base, **extra}


START = msg(0, "SESSION STARTED", "SessionStatus")
END = msg(90, "CHEQUERED FLAG", "Flag", flag="CHEQUERED", scope="Track")


def clear(minutes: float) -> dict[str, Any]:
    return msg(minutes, "TRACK CLEAR", "Flag", flag="CLEAR", scope="Track")


def test_safety_car_lasts_until_the_track_is_clear() -> None:
    events = [
        START,
        msg(10, "SAFETY CAR DEPLOYED"),
        msg(18, "SAFETY CAR IN THIS LAP"),
        clear(20),
        END,
    ]
    assert track_periods(events) == [Period("sc", at(10), at(20))]


def test_both_vsc_wordings_are_recognised() -> None:
    for word in ("VIRTUAL SAFETY CAR", "VSC"):
        events = [START, msg(5, f"{word} DEPLOYED"), msg(7, f"{word} ENDING"), clear(7.5), END]
        assert track_periods(events) == [Period("vsc", at(5), at(7.5))]


def test_chequered_flag_is_not_a_red_flag() -> None:
    assert track_periods([START, END]) == []


def test_red_flag_ends_at_the_restart_not_at_track_clear() -> None:
    events = [
        START, msg(14, "SAFETY CAR DEPLOYED"), msg(17, "SESSION ABORTED", "SessionStatus"),
        clear(30), msg(33, "SESSION STARTED", "SessionStatus"), END,
    ]  # fmt: skip
    assert track_periods(events) == [Period("sc", at(14), at(17)), Period("red", at(17), at(33))]


def test_mentions_of_a_red_flag_in_steward_notes_are_ignored() -> None:
    note = msg(40, "INCIDENT INVOLVING CAR 6 NOTED - RED FLAG INFRINGEMENT", "Other")
    assert track_periods([START, note, END]) == []


def test_vsc_upgraded_to_safety_car() -> None:
    events = [START, msg(5, "VSC DEPLOYED"), msg(6, "SAFETY CAR DEPLOYED"), clear(12), END]
    assert track_periods(events) == [Period("vsc", at(5), at(6)), Period("sc", at(6), at(12))]


def test_yellow_under_a_safety_car_does_not_overlap_it() -> None:
    yellow = msg(9, "YELLOW IN TRACK SECTOR 4", "Flag", flag="YELLOW", scope="Sector", sector=4)
    events = [START, yellow, msg(10, "SAFETY CAR DEPLOYED"), clear(20), END]
    assert track_periods(events) == [Period("yellow", at(9), at(10)), Period("sc", at(10), at(20))]


def test_messages_after_the_finish_are_ignored() -> None:
    late = msg(95, "RED FLAG", "Flag", flag="RED", scope="Track")
    assert track_periods([START, END, late]) == []


def test_period_still_open_at_the_flag_is_closed() -> None:
    assert track_periods([START, msg(88, "VSC DEPLOYED"), END]) == [Period("vsc", at(88), at(90))]


def test_status_between_takes_the_most_severe() -> None:
    periods = [Period("yellow", at(1), at(2)), Period("sc", at(2), at(5))]
    assert status_between(periods, at(1.5), at(2.5)) == "sc"
    assert status_between(periods, at(5), at(6)) == "green"
