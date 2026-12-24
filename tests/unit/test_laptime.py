import numpy as np
import pandas as pd
import pytest

from pitwall.data.synthetic import SyntheticTruth
from pitwall.models.clean import clean_laps
from pitwall.models.laptime import LapTimeModel, fit_laptime
from tests.unit.seasons import season, view

TRUTH = SyntheticTruth()


@pytest.fixture(scope="module")
def model() -> LapTimeModel:
    return fit_laptime(clean_laps(view(season(TRUTH, races=12, spread=0.15))).laps)


def expected(name: str) -> float:
    if name == "trend":
        return TRUTH.lap_trend
    if name == "dirty_air":
        return 0.0
    kind, compound = name.split("_")
    return TRUTH.offsets[compound] if kind == "offset" else TRUTH.degradation[compound]


def test_known_parameters_are_recovered(model: LapTimeModel) -> None:
    mean, cov = model.predict("ring-0", 2000)
    for i, name in enumerate(model.names):
        sd = float(np.sqrt(cov[i, i]))
        assert abs(mean[i] - expected(name)) < 3 * sd, name
    slopes = {n: mean[i] for i, n in enumerate(model.names) if n.startswith("slope")}
    assert slopes["slope_SOFT"] == pytest.approx(0.10, abs=0.02)
    assert slopes["slope_MEDIUM"] == pytest.approx(0.06, abs=0.015)
    assert slopes["slope_HARD"] == pytest.approx(0.035, abs=0.012)
    assert mean[model.names.index("trend")] == pytest.approx(-0.05, abs=0.01)
    assert model.noise_sd == pytest.approx(TRUTH.noise, rel=0.15)


def test_intervals_cover_the_truth_about_as_often_as_they_claim() -> None:
    """80% intervals for the slopes of the next race, over independent synthetic seasons."""
    hits = total = 0
    for seed in range(1, 9):
        races = season(TRUTH, races=9, circuits=3, seed=seed, spread=0.25)
        fitted = fit_laptime(clean_laps(view(races[:8])).laps)
        mean, cov = fitted.predict("ring-2", 2000)
        factor = _factor(seed, 8, 0.25)
        for compound, slope in TRUTH.degradation.items():
            i = fitted.names.index(f"slope_{compound}")
            hits += abs(mean[i] - slope * factor) < 1.2816 * np.sqrt(cov[i, i])
            total += 1
    assert 0.55 <= hits / total <= 1.0


def _factor(seed: int, index: int, spread: float) -> float:
    rng = np.random.default_rng(seed)
    return float(np.exp([rng.normal(0.0, spread) for _ in range(index + 1)][-1]))


def test_unseen_circuit_is_less_certain(model: LapTimeModel) -> None:
    known, unknown = model.predict("ring-0", 2000)[1], model.predict("atlantis", 2000)[1]
    assert (np.diag(unknown) > np.diag(known)).all()


def test_wear_never_falls_with_age_and_starts_at_zero(model: LapTimeModel) -> None:
    draws = model.draws("ring-0", 2000, 500, np.random.default_rng(0))
    for compound in ("SOFT", "MEDIUM", "HARD"):
        wear = draws.wear(compound, 60)
        assert (wear[:, 0] == 0).all()
        assert (np.diff(wear, axis=1) >= 0).all()


def test_uncertainty_widens_beyond_the_observed_age(model: LapTimeModel) -> None:
    draws = model.draws("ring-0", 2000, 2000, np.random.default_rng(0))
    wear = draws.wear("SOFT", 70)
    seen = int(model.max_age["SOFT"])
    per_lap = np.diff(wear, axis=1)
    assert per_lap[:, seen + 15].std() > 1.5 * per_lap[:, 5].std()
    assert per_lap[:, seen + 15].mean() > per_lap[:, 5].mean()


def test_draws_are_reproducible(model: LapTimeModel) -> None:
    a = model.draws("ring-1", 2000, 10, np.random.default_rng(7)).values
    b = model.draws("ring-1", 2000, 10, np.random.default_rng(7)).values
    np.testing.assert_array_equal(a, b)


def test_unknown_form_is_refused() -> None:
    with pytest.raises(ValueError, match="linear"):
        fit_laptime(clean_laps(view(season(TRUTH, races=1))).laps, "cubic")


def test_a_few_similar_races_do_not_make_the_model_certain() -> None:
    """Barcelona 2026: after five races the spread between races was estimated as almost zero."""
    few = fit_laptime(clean_laps(view(season(TRUTH, races=4, circuits=4))).laps)
    for i, name in enumerate(few.names):
        if name.startswith("slope"):
            assert np.sqrt(few.predict("atlantis", 2000)[1][i, i]) > 0.01


def test_practice_wear_informs_the_next_race() -> None:
    """Races whose wear differs, with practice runs that show it."""
    rng = np.random.default_rng(4)
    races = []
    for i, race in enumerate(season(TRUTH, races=14, circuits=14, seed=4, spread=0.5)):
        factor = _factor(4, i, 0.5)
        seen = 0.06 * factor + TRUTH.lap_trend + rng.normal(0, 0.005, 8)
        runs = pd.DataFrame(
            {
                "race_id": race.race_id, "session": "Practice 2",
                "end_time": race.races["start_time"].iloc[0], "driver_number": 1,
                "compound": "MEDIUM", "laps": 10, "seconds_per_lap": seen, "weight": 80.0,
                "source": "synthetic",
            }
        )  # fmt: skip
        races.append(race.with_tables(practice_runs=runs))
    model = fit_laptime(clean_laps(view(races)).laps, covariates=["practice"])
    slope = model.names.index("slope_MEDIUM")
    easy = model.predict("atlantis", 2000, practice_wear=TRUTH.lap_trend + 0.03)
    hard = model.predict("atlantis", 2000, practice_wear=TRUTH.lap_trend + 0.12)
    assert hard[0][slope] - easy[0][slope] == pytest.approx(0.09, abs=0.03)
    without = fit_laptime(clean_laps(view(races)).laps).predict("atlantis", 2000)
    assert hard[1][slope, slope] < without[1][slope, slope]
