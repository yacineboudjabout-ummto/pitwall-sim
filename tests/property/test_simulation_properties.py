import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from pitwall.sim.engine import Simulator
from pitwall.sim.strategy import PlannedStop, Strategy
from tests.unit.worlds import rolling, world

COMPOUND = st.sampled_from(["SOFT", "MEDIUM", "HARD"])


@st.composite
def strategies(draw: st.DrawFn, laps: int = 30) -> Strategy:
    stops = sorted(draw(st.sets(st.integers(1, laps - 1), max_size=3)))
    return Strategy(
        start=draw(COMPOUND),
        stops=tuple(PlannedStop(lap=lap, compound=draw(COMPOUND)) for lap in stops),
    )


@settings(max_examples=20, deadline=None)
@given(strategies(), st.floats(0.0, 2.0), st.floats(0.1, 2.0))
def test_more_wear_is_never_faster(strategy: Strategy, wear: float, extra: float) -> None:
    state = rolling([0.0, 900.0], next_lap=1)
    times = [
        Simulator(world([0.0, 0.0], laps=30, wear_factor=w), 1, state)
        .run([strategy] * 2, 1000)
        .time[0]
        for w in (wear, wear + extra)
    ]
    assert (times[1] >= times[0] - 1e-6).all()


@settings(max_examples=20, deadline=None)
@given(st.lists(strategies(), min_size=5, max_size=5), st.integers(0, 2**31))
def test_any_plans_give_a_valid_ranking(plans: list[Strategy], seed: int) -> None:
    setup = world([0.0, 0.1, 0.2, 0.3, 0.4], laps=30, random_neutralisations=True)
    result = Simulator(setup, seed).run(plans, 1000)
    assert (np.sort(result.position, axis=0) == np.arange(1, 6)[:, None]).all()
    assert np.isfinite(result.time).all()
    # Time and position agree.
    order = np.argsort(result.time, axis=0, kind="stable")
    ranked = np.take_along_axis(result.position, order, axis=0)
    assert (np.diff(ranked, axis=0) > 0).all()
    planned = np.array([[len(p.stops)] for p in plans])
    assert (result.stops <= planned).all()
