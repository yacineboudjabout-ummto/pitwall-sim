from dataclasses import replace

import numpy as np
import pytest

from pitwall.optimize.advise import advise, react
from pitwall.optimize.candidates import after_event, candidates, field_plans, ranked_plans, reactive
from pitwall.optimize.dynamic import clean_air_costs, solve
from pitwall.optimize.live import live_call, snapshot
from pitwall.optimize.ranking import Objective, pit_windows, rank_strategies
from pitwall.sim.engine import Simulator
from pitwall.sim.luck import SC, draw_block
from pitwall.sim.setup import Event, RaceSetup, actual_strategies, setup_from_race
from pitwall.sim.strategy import (
    IllegalStrategyError,
    check_legal,
    parse_plan,
    stint_lengths,
)
from tests.unit.seasons import season
from tests.unit.worlds import models, rules, world

SETUP = world([0.0, 0.1, 0.2, 0.3, 0.4, 0.5])
COSTS = clean_air_costs(SETUP)
FIELD = field_plans(SETUP, COSTS)


def test_the_best_clean_air_candidate_is_the_dynamic_optimum() -> None:
    for own in (rules(), rules(min_tyre_sets=3), rules(max_laps_per_set=22)):
        best, cost = ranked_plans(COSTS, SETUP.laps, own)[0]
        assert cost == pytest.approx(solve(COSTS, SETUP.laps, own).cost, abs=1e-6)
        assert COSTS.total(best, SETUP.laps) == pytest.approx(cost, abs=1e-6)


@pytest.mark.parametrize(
    "changes", [{}, {"min_tyre_sets": 3}, {"max_laps_per_set": 20}, {"min_dry_compounds": 3}]
)
def test_every_candidate_is_legal(changes: dict[str, int]) -> None:
    setup = SETUP.with_changes(rules=rules(**changes))
    options = candidates(setup, clean_air_costs(setup))
    assert len(options) == len(set(options)) > 4
    for option in options:
        check_legal(option, setup.rules, setup.laps)
        if "max_laps_per_set" in changes:
            assert max(stint_lengths(option, setup.laps)) <= 20


def test_a_clearly_better_plan_wins_and_is_not_called_close() -> None:
    good, silly = parse_plan("M 25 H"), parse_plan("S 2 H 4 S 6 H")
    ranking = rank_strategies(Simulator(SETUP), 2, [silly, good], FIELD)
    assert ranking.best.strategy == good
    assert not ranking.too_close
    assert ranking.ranked[1].behind > 1


def test_nearly_equal_plans_are_too_close_to_call() -> None:
    twins = [parse_plan("M 25 H"), parse_plan("M 26 H")]
    ranking = rank_strategies(Simulator(SETUP), 2, twins, FIELD)
    assert ranking.too_close


def test_ranking_is_reproducible_and_reports_progress() -> None:
    options = candidates(SETUP, COSTS)[:7]
    seen: list[float] = []
    a = rank_strategies(Simulator(SETUP, 4), 1, options, FIELD, progress=seen.append)
    b = rank_strategies(Simulator(SETUP, 4), 1, options, FIELD)
    assert a.best == b.best
    assert seen == sorted(seen)
    assert seen[-1] == 1.0
    assert a.dropped == len(options) - len(a.ranked)


def test_risk_aversion_blends_mean_and_worst_fifth() -> None:
    loss = np.arange(100, dtype=float)
    assert Objective("time", 0.0).adjust(loss).mean() == pytest.approx(49.5)
    assert Objective("time", 1.0).adjust(loss).mean() == pytest.approx(89.5, abs=0.5)
    middle = Objective("time", 0.5).adjust(loss).mean()
    assert middle == pytest.approx((49.5 + 89.5) / 2, abs=0.5)
    with pytest.raises(ValueError, match="between 0 and 1"):
        Objective("time", 2.0)
    with pytest.raises(ValueError, match="Choose from"):
        Objective("glory")  # type: ignore[arg-type]


def test_pit_window_holds_the_best_lap_and_grows_with_flat_tyres() -> None:
    def width(wear: float) -> int:
        setup = SETUP.with_changes(wear_factor=wear)
        [window] = pit_windows(Simulator(setup), 2, parse_plan("M 25 H"), FIELD, Objective("time"))
        assert window.best_lap in window.laps
        assert window.losses[window.best_lap] == 0
        return len(window.laps)

    assert width(0.3) > width(2.5)


def test_advice_explains_itself_with_numbers() -> None:
    advice = advise(SETUP, 3)
    check_legal(advice.plan, SETUP.rules, SETUP.laps)
    text = " ".join(advice.reasons)
    assert "A stop costs 2" in text
    assert "drops the car to P" in text
    assert len(advice.windows) == len(advice.plan.stops)


def test_plans_are_read_from_text() -> None:
    plan = parse_plan("s 15 Medium 35 h")
    assert plan.label() == "S 15 M 35 H"
    for text in ("", "M 25", "X 20 H", "M H 20", "MUD 20 H"):
        with pytest.raises(IllegalStrategyError, match="Write it like"):
            parse_plan(text)


@pytest.fixture(scope="module")
def real_shape() -> tuple[object, RaceSetup]:
    """A synthetic race in the stored format, not part of the training data."""
    from pitwall.data.synthetic import SyntheticTruth

    race = season(SyntheticTruth(), races=8, seed=9)[-1]
    return race, setup_from_race(race, models())


def test_setup_from_a_stored_race(real_shape) -> None:  # type: ignore[no-untyped-def]
    race, setup = real_shape
    assert [c.grid for c in setup.cars] == list(range(1, 21))
    replayed = actual_strategies(race, setup)
    stops = (race.pit_stops["kind"] == "stop").sum()
    assert sum(len(s.stops) for s in replayed) == stops


def test_live_calls_ignore_everything_after_the_lap(real_shape) -> None:  # type: ignore[no-untyped-def]
    race, setup = real_shape
    lap = 18
    now = race.laps.loc[race.laps["lap"] == lap, "start_time"].min()
    cut = replace(
        race,
        laps=race.laps[race.laps["lap"] <= lap].assign(lap_time_s=float("nan")),
        stints=race.stints[race.stints["lap_start"] <= lap],
        pit_stops=race.pit_stops[race.pit_stops["lap"] < lap],
        track_status=race.track_status[race.track_status["start_time"] <= now],
        results=race.results.iloc[:0],
    )
    a, b = live_call(race, setup, 5, lap), live_call(cut, setup, 5, lap)
    assert (a.call, a.ranking.best) == (b.call, b.ranking.best)


def test_snapshot_reads_tyres_and_gaps(real_shape) -> None:  # type: ignore[no-untyped-def]
    race, setup = real_shape
    seen = snapshot(race, setup, 26)
    assert seen.event is not None  # the generated Safety Car runs from lap 24 to 27
    assert seen.event.kind == "sc"
    assert seen.state.gap.min() == 0
    own = race.stints[(race.stints["driver_number"] == 1) & (race.stints["lap_start"] <= 26)]
    assert seen.state.age[0] == 26 - own["lap_start"].max()
    assert seen.sets[0] == len(own)


def test_worn_tyres_late_in_a_neutralised_race_mean_box_now(real_shape) -> None:  # type: ignore[no-untyped-def]
    race, setup = real_shape
    car = next(
        i for i, c in enumerate(setup.cars)
        if race.stints.loc[race.stints["driver_number"] == c.number, "lap_end"].min() > 25
    )  # fmt: skip
    answer = live_call(race, setup, car, 25)
    assert answer.call == "box now"
    with pytest.raises(ValueError, match="Choose a lap"):
        live_call(race, setup, car, 50)


def test_a_safety_car_moves_the_recommended_stop() -> None:
    plan = parse_plan("M 27 H")
    options = [plan, reactive(plan)]
    calm = rank_strategies(Simulator(SETUP), 3, options, FIELD)
    neutral = SETUP.with_changes(events=(Event("sc", 20, 4),))
    sc = rank_strategies(Simulator(neutral), 3, options, FIELD)
    assert calm.too_close  # without a Safety Car the rule never acts
    assert sc.best.strategy == options[1]
    assert not sc.too_close


def test_nobody_knows_when_a_running_safety_car_will_end(real_shape) -> None:  # type: ignore[no-untyped-def]
    race, setup = real_shape
    seen = snapshot(race, setup, 25)
    assert seen.event == Event("sc", 25, laps=None, elapsed=1)
    durations = np.array([1, 3, 5, 9])
    known = setup.models.neutralisation
    fitted = replace(
        setup.models, neutralisation=replace(known, durations={**known.durations, "sc": durations})
    )
    open_end = setup.with_changes(models=fitted, events=(seen.event,), random_neutralisations=False)
    status = draw_block(open_end, 0, 0).status
    # One lap has passed, so 1 is ruled out and 2, 4 or 8 laps are left.
    assert set((status == SC).sum(axis=0)) == {2, 4, 8}
    assert (status[:24] == 0).all()


def test_reacting_to_an_event_cannot_rewrite_the_past() -> None:
    plan = parse_plan("S 12 M 32 H")
    neutral = SETUP.with_changes(events=(Event("sc", 24, 4),))
    options = after_event(neutral, COSTS, plan, 24)
    assert plan in options  # it carries no rules, so ignoring the event is the plan itself
    for option in options:
        assert option.start == "SOFT"
        assert [s for s in option.stops if s.lap < 24] == [plan.stops[0]]
        assert len({option.start, *(s.compound for s in option.stops)}) >= 2
    assert any(s.lap == 24 for option in options for s in option.stops)
    answer = react(neutral, 3, plan, FIELD)
    assert answer.plan in options
    assert answer.outcome.simulations == 4000
    with pytest.raises(ValueError, match="no event"):
        react(SETUP, 3, plan, FIELD)


def test_every_answer_to_an_event_shares_the_same_past() -> None:
    """Reacting before the event is part of the plan, so no option may lose or gain by it."""
    plan = reactive(parse_plan("M 27 H"))
    neutral = SETUP.with_changes(events=(Event("sc", 20, 4),), random_neutralisations=True)
    options = after_event(neutral, COSTS, plan, 20)
    assert all(rule.last_lap < 20 for option in options for rule in option.rules)
    now = next(o for o in options if [s.lap for s in o.stops] == [20] and o.compounds[1] == "HARD")
    sim = Simulator(neutral, 1)
    plans = [[*FIELD[:3], p, *FIELD[4:]] for p in (plan, now)]
    reacting, explicit = (sim.run(p, 3000) for p in plans)
    np.testing.assert_array_equal(reacting.time, explicit.time)
