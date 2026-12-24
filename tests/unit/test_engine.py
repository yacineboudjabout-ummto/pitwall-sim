from dataclasses import replace

import numpy as np
import pytest

from pitwall.sim.engine import RaceState, Simulator, simulate_block
from pitwall.sim.luck import draw_block
from pitwall.sim.setup import Event
from pitwall.sim.strategy import BoxRule, PlannedStop, Strategy, compile_strategies
from tests.unit import reference_engine as reference
from tests.unit.worlds import models, rolling, world


def plan(start: str, *stops: tuple[int, str], **extra: object) -> Strategy:
    return Strategy(
        start=start,  # type: ignore[arg-type]
        stops=tuple(PlannedStop(lap=lap, compound=c) for lap, c in stops),  # type: ignore[arg-type]
        **extra,  # type: ignore[arg-type]
    )


ONE = plan("MEDIUM", (25, "HARD"))


def test_same_seed_same_race() -> None:
    setup = world([0.0, 0.1, 0.2, 0.3], random_neutralisations=True)
    a = Simulator(setup, seed=5).run([ONE] * 4, 3000)
    b = Simulator(setup, seed=5).run([ONE] * 4, 3000)
    np.testing.assert_array_equal(a.time, b.time)
    np.testing.assert_array_equal(a.position, b.position)
    c = Simulator(setup, seed=6).run([ONE] * 4, 1000)
    assert not np.array_equal(a.time[:, :1000], c.time)


def test_more_simulations_extend_the_same_races() -> None:
    sim = Simulator(world([0.0, 0.2]), seed=1)
    short, long = sim.run([ONE] * 2, 1000), sim.run([ONE] * 2, 3000)
    np.testing.assert_array_equal(short.time, long.time[:, :1000])


def test_positions_are_a_ranking_and_the_faster_car_usually_wins() -> None:
    result = Simulator(world([-0.5, 0.0, 0.5])).run([ONE] * 3, 2000)
    assert (np.sort(result.position, axis=0) == np.array([[1], [2], [3]])).all()
    assert (result.position[0] == 1).mean() > 0.85


def test_race_time_adds_up() -> None:
    """A lone car's time is the sum of the parts the engine was given."""
    setup = world([0.0, 0.0], laps=20)
    state = rolling([0.0, 500.0], next_lap=1)
    luck = draw_block(setup, 0, 0)
    result = Simulator(setup, 0, state).run([plan("MEDIUM", (10, "HARD"))] * 2, 1000)
    laps = np.arange(1, 21)
    first = luck.tyre[1, np.arange(0, 10)].sum(axis=0)
    second = luck.tyre[2, np.arange(0, 10)].sum(axis=0)
    expected = (
        20 * models().pace.lap("ring-0") + 20 * luck.pace[0] + luck.trend * laps.sum()
        + luck.noise[:, 0].sum(axis=0) + first + second
        + np.maximum(luck.pit_base + luck.pit_delay[0, 0], 1.0)
    )  # fmt: skip
    np.testing.assert_allclose(result.time[0], expected, atol=0.01)


def undercut_gain(wear: float) -> float:
    """How much more often the chaser gets ahead by stopping 3 laps earlier than the leader."""
    setup = world([0.0, 0.0], laps=40, wear_factor=wear)
    sim = Simulator(setup, 3, rolling([0.0, 1.2], next_lap=18, age=17))
    # One compound throughout, so that wear is the only thing an early stop can gain from.
    leader = plan("MEDIUM", (23, "MEDIUM"))
    early = sim.run([leader, plan("MEDIUM", (20, "MEDIUM"))], 4000)
    same = sim.run([leader, leader], 4000)
    return float((early.position[1] == 1).mean() - (same.position[1] == 1).mean())


def test_undercut_emerges_from_wear_and_vanishes_without_it() -> None:
    assert undercut_gain(2.0) > 0.15
    assert abs(undercut_gain(0.0)) < 0.08


def test_a_stop_costs_time_when_tyres_do_not_wear() -> None:
    setup = world([0.0, 0.0], wear_factor=0.0)
    sim = Simulator(setup, 0, rolling([0.0, 900.0], next_lap=1))
    stay, stop = plan("MEDIUM"), plan("MEDIUM", (25, "MEDIUM"))
    difference = sim.run([stop, stay], 2000).time[0] - sim.run([stay, stay], 2000).time[0]
    assert (difference > 0).all()


def test_safety_car_bunches_the_field() -> None:
    gaps = [0.0, 15.0, 30.0]
    calm = Simulator(world([0.0] * 3), 0, rolling(gaps, 20)).run([plan("HARD")] * 3, 1000)
    event = (Event("sc", 21, 4),)
    sc = Simulator(world([0.0] * 3, events=event), 0, rolling(gaps, 20)).run(
        [plan("HARD")] * 3, 1000
    )
    spread = [np.median(r.time.max(axis=0) - r.time.min(axis=0)) for r in (calm, sc)]
    assert spread[1] < 0.6 * spread[0]


def test_reactive_rule_boxes_under_the_safety_car_and_gains() -> None:
    setup = world([0.0] * 6, events=(Event("sc", 20, 4),))
    fixed = plan("MEDIUM", (30, "HARD"))
    rule = BoxRule(on="sc", first_lap=15, last_lap=28, min_tyre_age=8)
    reactive = plan("MEDIUM", (30, "HARD"), rules=(rule,))
    sim = Simulator(setup, 0)
    base = sim.run([fixed] * 6, 2000)
    changed = sim.run([fixed] * 3 + [reactive] + [fixed] * 2, 2000)
    assert (changed.stops[3] == 1).all()
    assert changed.position[3].mean() < base.position[3].mean() - 0.5


def test_rule_respects_its_window_and_tyre_age() -> None:
    setup = world([0.0] * 2, events=(Event("sc", 20, 4),))
    sim = Simulator(setup, 0)
    fixed = plan("MEDIUM", (30, "HARD"))
    base = sim.run([fixed] * 2, 1000)
    for rule in (
        BoxRule(on="sc", first_lap=30, last_lap=40),
        BoxRule(on="sc", first_lap=1, last_lap=40, min_tyre_age=30),
        BoxRule(on="vsc", first_lap=1, last_lap=40),
    ):
        other = sim.run([plan("MEDIUM", (30, "HARD"), rules=(rule,)), fixed], 1000)
        np.testing.assert_array_equal(base.time, other.time)


def test_no_foresight_a_late_event_does_not_change_an_earlier_stop() -> None:
    rule = BoxRule(on="sc", first_lap=1, last_lap=45)
    cars = [plan("SOFT", (15, "HARD"), (35, "MEDIUM"), rules=(rule,))] * 4
    paces = [0.0, 0.1, 0.2, 0.3]
    calm = Simulator(world(paces), 2).run(cars, 1000)
    late = Simulator(world(paces, events=(Event("sc", 30, 4),)), 2).run(cars, 1000)
    np.testing.assert_array_equal(calm.rejoin, late.rejoin)
    assert not np.array_equal(calm.time, late.time)


def test_red_flag_gives_a_free_tyre_change() -> None:
    setup = world([0.0, 0.0], events=(Event("red", 25),))
    result = Simulator(setup, 0).run(
        [plan("MEDIUM", (30, "HARD")), plan("MEDIUM", (30, "HARD"))], 1000
    )
    assert (result.stops == 1).all()
    assert (result.rejoin == 0).all()  # nobody drove through the pit lane


def test_retired_cars_are_classified_last_and_have_no_time() -> None:
    setup = world([0.0] * 5)
    setup = setup.with_changes(models=replace(models(), retirement_rate=0.02))
    result = Simulator(setup, 0).run([ONE] * 5, 2000)
    out = np.isnan(result.time)
    assert out.mean() == pytest.approx(1 - 0.98**50, abs=0.04)
    finishers = (~out).sum(axis=0)
    assert (np.where(out, result.position, 99).min(axis=0) > finishers).all()


def test_time_penalty_is_served_at_the_stop_or_added_at_the_end() -> None:
    state = rolling([0.0, 900.0], next_lap=1)
    for strategy in (ONE, plan("MEDIUM")):
        clean = Simulator(world([0.0, 0.0]), 0, state).run([strategy] * 2, 1000)
        punished = Simulator(world([0.0, 0.0], time_penalties={1: 5.0}), 0, state)
        difference = punished.run([strategy] * 2, 1000).time[0] - clean.time[0]
        np.testing.assert_allclose(difference, 5.0, atol=1e-6)


def test_double_stacking_costs_the_second_car() -> None:
    setup = world([0.0, 0.0, 3.0])
    cars = (setup.cars[0], replace(setup.cars[1], team=setup.cars[0].team), setup.cars[2])
    state = rolling([0.0, 1.0, 60.0], next_lap=24)
    alone = Simulator(setup, 0, state).run([ONE] * 3, 1000)
    stacked = Simulator(setup.with_changes(cars=cars), 0, state).run([ONE] * 3, 1000)
    assert np.median(stacked.time[1] - alone.time[1]) > 1.0
    assert np.median(np.abs(stacked.time[0] - alone.time[0])) < 1.0


def test_covering_an_undercut_protects_the_leader() -> None:
    setup = world([0.0, 0.0], laps=40, wear_factor=2.0)
    sim = Simulator(setup, 3, rolling([0.0, 1.5], next_lap=18, age=17))
    chaser = plan("MEDIUM", (20, "HARD"))
    asleep = sim.run([plan("MEDIUM", (25, "HARD")), chaser], 3000)
    awake = sim.run([plan("MEDIUM", (25, "HARD"), covers_undercut=True), chaser], 3000)
    assert (awake.position[0] == 1).mean() > (asleep.position[0] == 1).mean() + 0.05


def test_passing_is_harder_where_the_circuit_says_so() -> None:
    # The faster car starts right behind the slower one.
    def share(ease: float) -> float:
        hard = replace(models().overtaking, circuits={"ring-0": ease})
        setup = world([0.0, -0.4], laps=30, models=replace(models(), overtaking=hard))
        result = Simulator(setup, 0, rolling([0.0, 0.8], 1)).run([plan("HARD")] * 2, 2000)
        return float((result.position[1] == 1).mean())

    assert share(2.0) > share(0.0) > share(-3.0)


def test_wrong_input_is_refused() -> None:
    with pytest.raises(ValueError, match="one strategy for each"):
        Simulator(world([0.0, 0.0])).run([ONE])
    with pytest.raises(ValueError, match="outside"):
        world([0.0, 0.0], events=(Event("sc", 51),))
    with pytest.raises(ValueError, match="Choose from C01, C02"):
        world([0.0, 0.0]).index("XYZ")


def test_state_can_hold_retired_cars() -> None:
    state = replace(rolling([0.0, 5.0], 10), running=np.array([True, False]))
    assert isinstance(state, RaceState)
    result = Simulator(world([0.0, 0.0]), 0, state).run([plan("HARD")] * 2, 1000)
    assert np.isnan(result.time[1]).all()


def test_stopping_from_a_queue_behind_the_safety_car_drops_to_the_back() -> None:
    """The field is one car a second. A 14 s stop costs every place, even for the leader."""
    cars = 10
    setup = world([0.0] * cars, events=(Event("sc", 20, 6),))
    sim = Simulator(setup, 0, rolling([float(i) for i in range(cars)], 20, age=19))
    stay, stop = plan("HARD"), plan("HARD", (22, "MEDIUM"))
    result = sim.run([stop] + [stay] * (cars - 1), 2000)
    assert np.median(result.rejoin[0]) == cars


def test_a_stop_costs_the_same_under_the_safety_car_on_any_of_its_laps() -> None:
    setup = world([0.0] * 2, events=(Event("sc", 20, 6),), wear_factor=0.0)
    sim = Simulator(setup, 0, rolling([0.0, 1.0], 20))
    times = [
        np.median(sim.run([plan("HARD", (lap, "HARD")), plan("HARD")], 2000).time[0])
        for lap in (21, 22, 23)
    ]
    assert max(times) - min(times) < 1.5


@pytest.mark.parametrize("seed", range(6))
def test_engine_matches_reference(seed: int) -> None:
    """Every branch at once: Safety Cars, red flags, rules, covering, penalties, retirements."""
    rng = np.random.default_rng(seed)
    cars = 12
    setup = world(
        [float(p) for p in rng.normal(0, 0.4, cars)],
        random_neutralisations=True,
        models=replace(models(), retirement_rate=0.004),
        time_penalties={3: 5.0, 5: 10.0},
        slow_first_stop={2: 8.0},
        events=(Event("red", 30),) if seed % 2 else (Event("sc", 18, 4),),
    )
    setup = setup.with_changes(
        cars=tuple(replace(c, team=f"team-{i // 2}") for i, c in enumerate(setup.cars))
    )
    rules_ = (BoxRule(on="sc", first_lap=5, last_lap=40, min_tyre_age=6),
              BoxRule(on="vsc", first_lap=5, last_lap=40))  # fmt: skip
    plans = [
        plan("MEDIUM", (int(rng.integers(12, 25)), "HARD"), (int(rng.integers(28, 45)), "SOFT"),
             rules=rules_ if i % 3 else (), covers_undercut=bool(i % 2))
        for i in range(cars)
    ]  # fmt: skip
    state = None if seed < 4 else rolling([float(i) * 1.5 for i in range(cars)], 10, age=9)
    luck, compiled = draw_block(setup, seed, 0), compile_strategies(plans)
    fast = simulate_block(setup, compiled, luck, state)
    slow = reference.simulate_block(setup, compiled, luck, state)
    np.testing.assert_array_equal(fast.position, slow.position)
    np.testing.assert_array_equal(fast.stops, slow.stops)
    np.testing.assert_array_equal(fast.rejoin, slow.rejoin)
    np.testing.assert_allclose(fast.time, slow.time, rtol=0, atol=1e-6)
