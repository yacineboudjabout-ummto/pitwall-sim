"""Pit loss, neutralisation, overtaking and weather: known numbers must come back."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from pitwall.data.synthetic import SyntheticTruth
from pitwall.models.clean import clean_laps
from pitwall.models.fitted import FittedModels, NotEnoughDataError, fit_all
from pitwall.models.laptime import fit_laptime
from pitwall.models.neutralisation import fit_neutralisation, phase_of
from pitwall.models.pitloss import fit_pit_loss, penalised_stops, stop_losses
from pitwall.models.traffic import ATTACK_RANGE_S, fit_overtaking
from pitwall.models.weather import fit_weather
from tests.unit.seasons import season, view

TRUTH = SyntheticTruth(safety_car=None)
RACES = season(TRUTH, races=8)
MODEL = fit_laptime(clean_laps(view(RACES)).laps)


def test_pit_loss_is_recovered() -> None:
    fitted = fit_pit_loss(pd.concat([stop_losses(r, MODEL) for r in RACES]))
    expected = TRUTH.pit_lane + TRUTH.stationary_median
    mean, sd = fitted.base("ring-1")
    assert abs(mean - expected) < max(3 * sd, 0.3)
    assert fitted.stationary_median == pytest.approx(2.6, abs=0.1)
    assert fitted.stationary_log_sd == pytest.approx(0.15, abs=0.04)


def test_each_circuit_keeps_its_own_pit_loss() -> None:
    slow = season(replace(TRUTH, pit_lane=26.0), races=2, circuits=1, seed=5)
    renamed = []
    for i, race in enumerate(slow):
        tables = {name: frame.assign(race_id=f"slow-{i}") for name, frame in race.items()}
        tables["races"] = tables["races"].assign(circuit="slow-ring")
        renamed.append(race.with_tables(**tables))
    races = [*RACES, *renamed]
    model = fit_laptime(clean_laps(view(races)).laps)
    fitted = fit_pit_loss(pd.concat([stop_losses(r, model) for r in races]))
    assert fitted.base("slow-ring")[0] - fitted.base("ring-0")[0] == pytest.approx(7.0, abs=1.0)
    # An unknown circuit gets the average, with more doubt.
    assert fitted.base("atlantis")[1] > fitted.base("ring-0")[1]


def test_a_stop_always_costs_time() -> None:
    fitted = fit_pit_loss(pd.concat([stop_losses(r, MODEL) for r in RACES]))
    rng = np.random.default_rng(0)
    base = fitted.sample_race_base("ring-0", 5000, rng)
    assert (base + fitted.sample_delay(5000, rng) > 0).all()


def test_safety_car_stops_are_cheaper_when_the_field_is_slow() -> None:
    """Under a Safety Car the same lane time costs the same here, but others queue up."""
    races = season(SyntheticTruth(safety_car=(24, 4)), races=6)
    model = fit_laptime(clean_laps(view(races)).laps)
    losses = pd.concat([stop_losses(r, model) for r in races])
    assert losses.loc[losses["status"] == "sc", "loss_s"].median() < 21.6


def test_stops_that_served_a_penalty_are_found() -> None:
    race = RACES[0]
    stop = race.pit_stops.iloc[0]
    number, lap = int(stop["driver_number"]), int(stop["lap"])
    note = race.race_control.iloc[[0]].assign(
        time=stop["time"] - pd.Timedelta(minutes=2),
        message=f"FIA STEWARDS: 5 SECOND TIME PENALTY FOR CAR {number} (S01) - TRACK LIMITS",
    )
    assert penalised_stops(race) == set()
    flagged = race.with_tables(race_control=pd.concat([race.race_control, note]))
    assert penalised_stops(flagged) == {(number, lap)}


def test_phases_split_the_race() -> None:
    phases = phase_of(np.arange(1, 61, dtype=float), 60)
    assert np.bincount(phases).tolist() == [1, 19, 20, 20]


def test_safety_car_rate_is_recovered_and_shrunk_per_circuit() -> None:
    rng = np.random.default_rng(3)
    races = []
    for i in range(60):
        # ring-0 has one in 9 of 10 races, the others in 4 of 10.
        chance = 0.9 if i % 6 == 0 else 0.4
        sc = (int(rng.integers(20, 33)), 4) if rng.random() < chance else None
        truth = SyntheticTruth(laps=50, drivers=4, safety_car=sc)
        races.append(season(truth, races=1, seed=i)[0])
        races[-1] = races[-1].with_tables(races=races[-1].races.assign(circuit=f"ring-{i % 6}"))
    fitted = fit_neutralisation(races)
    observed = np.mean([len(r.track_status) > 0 for r in races])
    average = np.mean([fitted.probability("sc", f"ring-{k}", 50) for k in range(6)])
    assert average == pytest.approx(observed, abs=0.12)
    busy, new = fitted.probability("sc", "ring-0", 50), fitted.probability("sc", "atlantis", 50)
    assert new < busy < 0.9  # pulled up by its history, but not all the way
    assert fitted.rates["sc"][2] > 3 * fitted.rates["sc"][1]
    assert set(fitted.durations["sc"]) <= {4, 5}
    assert fitted.pace["sc"] == pytest.approx(1.4, abs=0.1)
    assert (fitted.rates["red"] > 0).all()


def test_overtaking_coefficients_are_recovered() -> None:
    rng = np.random.default_rng(1)
    n = 30000
    ease = {"easy": 1.0, "usual": 0.0, "hard": -1.0}
    circuit = rng.choice(list(ease), size=n)
    advantage, gap = rng.normal(0, 0.8, n), rng.uniform(0, ATTACK_RANGE_S, n)
    score = -3.0 + 1.2 * advantage + 2.0 * (1 - gap / ATTACK_RANGE_S)
    score += np.array([ease[c] for c in circuit])
    passed = rng.random(n) < 1 / (1 + np.exp(-score))
    frame = pd.DataFrame(
        {"circuit": circuit, "pace_advantage_s": advantage, "gap_s": gap, "passed": passed}
    )
    fitted = fit_overtaking([frame])
    assert fitted.coefficients[1] == pytest.approx(1.2, abs=0.1)
    assert fitted.coefficients[2] == pytest.approx(2.0, abs=0.2)
    assert fitted.circuits["easy"] - fitted.circuits["hard"] == pytest.approx(2.0, abs=0.25)
    chance = fitted.probability(np.array([1.0, 1.0]), np.array([0.5, 2.5]), "usual")
    assert chance[0] > 0
    assert chance[1] == 0


def test_weather_rows_are_probabilities_and_dry_races_stay_dry() -> None:
    fitted = fit_weather(RACES)
    np.testing.assert_allclose(fitted.transitions.sum(axis=1), 1.0)
    assert fitted.transitions[0, 0] > 0.99
    assert fitted.wet_race_share == 0.0


@pytest.fixture(scope="module")
def everything() -> FittedModels:
    return fit_all(view(season(SyntheticTruth(), races=6)), 2000)


def test_fit_all_records_where_the_models_came_from(everything: FittedModels) -> None:
    assert everything.race_ids == tuple(f"synthetic-{i}" for i in range(6))
    assert len(everything.fingerprint) == 16
    assert not everything.hindsight
    assert everything.lap_counts["kept"] > 0


def test_too_little_history_is_a_clear_error() -> None:
    with pytest.raises(NotEnoughDataError, match="earlier season"):
        fit_all(view(season(SyntheticTruth(), races=1)), 2000)


def test_pit_loss_without_published_stationary_times() -> None:
    """Before Austin 2024 OpenF1 only has the time in the pit lane."""
    losses = pd.concat([stop_losses(r, MODEL) for r in RACES])
    known = fit_pit_loss(losses)
    estimated = fit_pit_loss(losses.assign(stationary_s=float("nan")))
    rng = np.random.default_rng
    spread = [m.sample_delay(20_000, rng(0)).std() for m in (known, estimated)]
    assert spread[1] == pytest.approx(spread[0], rel=0.25)
    assert estimated.base("ring-1")[0] == pytest.approx(known.base("ring-1")[0], abs=0.3)
