"""The dynamic programme must agree with trying every plan."""

from itertools import combinations, pairwise, product

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from pitwall.optimize.dynamic import CleanAirCosts, clean_air_costs, solve
from pitwall.rules import EventRules
from pitwall.sim.strategy import COMPOUND_NAMES, PlannedStop, Strategy, check_legal
from tests.unit.worlds import rules, world


@st.composite
def problems(draw: st.DrawFn) -> tuple[CleanAirCosts, int, EventRules]:
    laps = draw(st.integers(4, 9))
    offsets = [draw(st.floats(-1.5, 1.5)) for _ in range(3)]
    steps = [
        draw(st.lists(st.floats(0.0, 1.5), min_size=laps + 2, max_size=laps + 2)) for _ in range(3)
    ]
    lap = np.array([o + np.cumsum([0.0, *s]) for o, s in zip(offsets, steps, strict=True)])
    limit = draw(st.none() | st.integers(3, laps))
    own = rules(
        min_dry_compounds=draw(st.integers(1, 3)),
        min_tyre_sets=draw(st.integers(1, 3)),
        max_laps_per_set=limit,
    )
    return CleanAirCosts(lap, draw(st.floats(0.0, 8.0))), laps, own


@settings(max_examples=60, deadline=None)
@given(problems(), st.integers(0, 3))
def test_matches_brute_force(problem: tuple[CleanAirCosts, int, EventRules], stops: int) -> None:
    costs, laps, own = problem
    for n in range(stops + 1):
        expected = brute_force(costs, laps, own, n)
        if np.isinf(expected):
            with pytest.raises(ValueError, match="No legal plan"):
                solve(costs, laps, own, stops=n)
            continue
        plan = solve(costs, laps, own, stops=n)
        assert plan.cost == pytest.approx(expected, abs=1e-9)
        assert costs.total(plan.strategy, laps) == pytest.approx(expected, abs=1e-9)
        assert len(plan.strategy.stops) == n
        check_legal(plan.strategy, own, laps)


def brute_force(costs: CleanAirCosts, laps: int, own: EventRules, stops: int) -> float:
    best = np.inf
    for tyres in product(range(3), repeat=stops + 1):
        if len(set(tyres)) < own.min_dry_compounds or stops + 1 < own.min_tyre_sets:
            continue
        for ends in combinations(range(1, laps), stops):
            lengths = [b - a for a, b in pairwise([0, *ends, laps])]
            if own.max_laps_per_set and max(lengths) > own.max_laps_per_set:
                continue
            cost = costs.stop * stops
            cost += sum(costs.lap[t, :n].sum() for t, n in zip(tyres, lengths, strict=True))
            best = min(best, cost)
    return float(best)


def test_free_number_of_stops_matches_brute_force() -> None:
    lap = np.array([[0.0, 1.0, 2.5, 4.5, 7, 10, 13, 17], [0.3, 0.8, 1.6, 2.7, 4, 6, 8, 11],
                    [0.6, 0.9, 1.3, 1.8, 2.4, 3.1, 4, 5]])  # fmt: skip
    costs = CleanAirCosts(lap, 1.2)
    # With 5 laps left to split, 4 stops is the most there can be.
    best = min(brute_force(costs, 5, rules(), n) for n in range(5))
    assert solve(costs, 5, rules()).cost == pytest.approx(best)


def test_continues_from_the_middle_of_a_race() -> None:
    lap = np.arange(11) * 0.5 + np.array([[0.0], [0.1], [0.2]])
    costs = CleanAirCosts(lap, 3.0)
    plan = solve(costs, 8, rules(), first_lap=5, compound="MEDIUM", age=4, used=["MEDIUM"])
    # Four laps to go and a second compound still to use: one stop, on the softest tyre.
    options = {stop: 3.0 + lap[1, 4:stop].sum() + lap[0, : 8 - stop].sum() for stop in range(5, 8)}
    assert plan.cost == pytest.approx(min(options.values()))
    assert plan.strategy.stops[0].compound == "SOFT"


def test_real_sized_race_is_quick_and_legal() -> None:
    setup = world([0.0, 0.0])
    costs = clean_air_costs(setup)
    plan = solve(costs, setup.laps, setup.rules)
    check_legal(plan.strategy, setup.rules, setup.laps)
    for n in (1, 2, 3):
        assert plan.cost <= solve(costs, setup.laps, setup.rules, stops=n).cost + 1e-9


def test_illegal_plans_are_named() -> None:
    with pytest.raises(ValueError, match="different compounds"):
        check_legal(Strategy(start="SOFT"), rules(), 50)
    one = Strategy(start="SOFT", stops=(PlannedStop(lap=20, compound="HARD"),))
    with pytest.raises(ValueError, match="3 sets"):
        check_legal(one, rules(min_tyre_sets=3), 50)
    with pytest.raises(ValueError, match="stint of 30"):
        check_legal(one, rules(max_laps_per_set=25), 50)
    with pytest.raises(ValueError, match="rising laps"):
        check_legal(
            Strategy(start="SOFT", stops=(PlannedStop(lap=50, compound="HARD"),)), rules(), 50
        )
    assert set(COMPOUND_NAMES) == {"SOFT", "MEDIUM", "HARD"}
