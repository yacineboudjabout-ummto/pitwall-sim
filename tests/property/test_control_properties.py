from datetime import timedelta
from itertools import pairwise

from hypothesis import given
from hypothesis import strategies as st

from pitwall.data.control import track_periods
from tests.unit.test_control import END, START, T0, msg

MESSAGES = st.sampled_from(
    [
        ("SAFETY CAR DEPLOYED", {}),
        ("SAFETY CAR IN THIS LAP", {}),
        ("VSC DEPLOYED", {}),
        ("VSC ENDING", {}),
        ("SESSION ABORTED", {}),
        ("SESSION STARTED", {}),
        ("RED FLAG", {"category": "Flag", "flag": "RED", "scope": "Track"}),
        ("TRACK CLEAR", {"category": "Flag", "flag": "CLEAR", "scope": "Track"}),
        ("YELLOW 3", {"category": "Flag", "flag": "YELLOW", "scope": "Sector", "sector": 3}),
        ("CLEAR 3", {"category": "Flag", "flag": "CLEAR", "scope": "Sector", "sector": 3}),
    ]
)


@given(st.lists(st.tuples(st.integers(0, 100), MESSAGES), max_size=30))
def test_periods_are_ordered_disjoint_and_inside_the_race(
    events: list[tuple[int, tuple[str, dict[str, object]]]],
) -> None:
    messages = [msg(minute, text, **extra) for minute, (text, extra) in events]
    periods = track_periods([START, *messages, END])
    assert all(p.start < p.end for p in periods)
    assert all(a.end <= b.start for a, b in pairwise(periods))
    # A second "SESSION STARTED" at minute zero does not move the start.
    assert all(p.start >= T0 and p.end <= T0 + timedelta(minutes=90) for p in periods)
