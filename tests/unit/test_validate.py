from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pitwall.data.quality import assess
from pitwall.data.store import RaceStore
from pitwall.data.synthetic import SyntheticTruth
from pitwall.models.clean import clean_laps
from pitwall.models.laptime import fit_laptime
from pitwall.models.view import LeakageError, TrainingView
from pitwall.sim.strategy import check_legal
from pitwall.validate import runner
from pitwall.validate.backtest import (
    VERSION,
    Exclusion,
    backtest_race,
    exclusion,
    save_result,
    stored_result,
)
from pitwall.validate.baselines import GridForecast, classification, fixed_one_stop, usual_strategy
from pitwall.validate.metrics import Mean, brier, interval_hit, mean_over_races
from pitwall.validate.report import write_report
from pitwall.validate.summary import verdict
from tests.unit.seasons import season, view
from tests.unit.worlds import rules

RACES = season(SyntheticTruth(), races=7)


def test_honest_intervals_are_hit_exactly_as_often_as_they_claim() -> None:
    rng = np.random.default_rng(0)
    # Forecasts drawn from the same distribution as the outcomes.
    outcomes = rng.binomial(19, 0.3, size=4000) + 1
    simulated = rng.binomial(19, 0.3, size=5000) + 1
    for level in (0.8, 0.95):
        hits = [interval_hit(simulated, int(o), level) for o in outcomes]
        assert np.mean(hits) == pytest.approx(level, abs=0.02)
    assert interval_hit(np.full(100, 3), 9, 0.8) == 0.0


def test_brier_score() -> None:
    assert brier(np.array([1.0, 0.0]), np.array([1.0, 0.0])) == 0
    assert brier(np.array([0.5, 0.5]), np.array([1.0, 0.0])) == 0.25
    assert mean_over_races([1.0, 3.0, float("nan")]).value == 2.0


def test_baselines_are_legal_under_special_rules() -> None:
    for own in (rules(), rules(min_tyre_sets=3), rules(max_laps_per_set=18)):
        check_legal(fixed_one_stop(50, own), own, 50)
        check_legal(usual_strategy(RACES, "ring-0", 50, own), own, 50)
    assert fixed_one_stop(50, rules()).label() == "M 25 H"


def test_usual_strategy_is_the_most_common_one_at_the_circuit() -> None:
    race = RACES[0]
    template = race.stints.iloc[[0]]
    rows = [
        template.assign(driver_number=n, stint=k, lap_start=a, lap_end=b, compound=c)
        for n in race.results["driver_number"]
        for k, (a, b, c) in enumerate([(1, 20, "SOFT"), (21, 50, "HARD")], start=1)
    ]
    same = race.with_tables(stints=pd.concat(rows))
    assert usual_strategy([same], "ring-0", 60, rules()).label() == "S 24 H"
    # Never been there: fall back on what is common elsewhere.
    assert usual_strategy([same], "atlantis", 60, rules()).label() == "S 24 H"


def test_classification_puts_retired_cars_last() -> None:
    results = RACES[0].results.copy()
    winner = results.index[results["position"] == 1][0]
    results.loc[winner, ["position", "status", "laps"]] = [None, "dnf", 10]
    table = classification(RACES[0].with_tables(results=results))
    assert table["finish"].tolist() == list(range(1, 21))
    assert table["driver_number"].iloc[-1] == results.loc[winner, "driver_number"]


def test_grid_forecast_prefers_the_front() -> None:
    chance = GridForecast(RACES, 10).probability("podium", np.array([1.0, 10.0, 20.0]))
    assert chance[0] > chance[1] >= chance[2]


def test_wet_or_broken_races_are_excluded_by_rule() -> None:
    assert exclusion(RACES[0], "ok") is None
    assert exclusion(RACES[0], "unusable") == "too much missing data"
    stints = RACES[0].stints.assign(compound="WET")
    assert exclusion(replace(RACES[0], stints=stints), "ok") == "wet tyres used"


def test_hindsight_model_repeats_what_was_measured_in_the_race() -> None:
    fitted = fit_laptime(clean_laps(view(RACES)).laps)
    known = fitted.known_race("synthetic-3")
    mean, cov = known.predict("anywhere", 2000)
    np.testing.assert_allclose(mean, fitted.race_mean[3])
    assert (np.diag(cov) < np.diag(fitted.predict("ring-3", 2000)[1])).all()


@pytest.fixture(scope="module")
def result() -> dict:  # type: ignore[type-arg]
    return backtest_race(RACES, RACES[5], slots=(5,))


def test_backtest_uses_only_earlier_races(result) -> None:  # type: ignore[no-untyped-def]
    assert result["earlier_races"] == 5
    later = [replace(r, laps=r.laps.assign(lap_time_s=1.0)) for r in RACES[6:]]
    again = backtest_race([*RACES[:6], *later], RACES[5], slots=(5,))
    assert again == result
    with pytest.raises(LeakageError):
        TrainingView(tuple(RACES), RACES[5].races["start_time"].iloc[0], "synthetic-5")


def test_backtest_measures_everything(result, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    assert len(result["forecast"]) == len(result["replay"]) == 20
    assert sum(r["podium"] for r in result["forecast"]) == pytest.approx(3.0)
    assert [r["grid"] for r in result["strategy"]] == [5]
    assert result["laps_mae"]["engine"] < result["laps_mae"]["no_model"]
    assert {w["compound"] for w in result["wear"]} <= {"SOFT", "MEDIUM", "HARD"}
    save_result(tmp_path, result)
    assert stored_result(tmp_path, "synthetic-5") == result
    assert stored_result(tmp_path, "synthetic-6") is None


def test_race_without_history_is_skipped_with_a_reason() -> None:
    assert "earlier season" in backtest_race(RACES, RACES[1])["skipped"]


def test_runner_keeps_results_and_skips_finished_races(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = RaceStore(tmp_path)
    for race in RACES[:3]:
        real = race.with_tables(races=race.races.assign(is_synthetic=False))
        store.save(real, assess(real))
    monkeypatch.setattr(
        runner, "backtest_race", lambda races, race: {"version": VERSION, "race_id": race.race_id}
    )
    folder = tmp_path / "backtest"
    steps = list(runner.run_backtest(store, folder, [2000], workers=2))
    assert [(done, total) for done, total, _ in steps] == [(1, 3), (2, 3), (3, 3)]
    assert list(runner.run_backtest(store, folder, [2000], workers=2)) == []
    chosen, excluded, _ = runner.plan_backtest(store, [1999])
    assert (chosen, excluded) == ([], [])


def test_verdicts_follow_the_error_bars() -> None:
    assert verdict(Mean(-1.0, 0.2, 30)) == "better"
    assert verdict(Mean(1.0, 0.2, 30)) == "worse"
    assert verdict(Mean(-1.0, 0.6, 30)) == "no clear difference"
    assert verdict(Mean(-1.0, float("nan"), 1)) == "no clear difference"


def test_report_is_written_from_stored_results(result, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    rows = [
        {**result, "race_id": f"2024-{c}", "season": 2024, "circuit": c}
        for c in ("monza", "spa", "suzuka")
    ]
    rows.append({"race_id": "2024-baku", "season": 2024, "skipped": "no history"})
    path = tmp_path / "docs" / "VALIDATION.md"
    path.parent.mkdir()
    write_report(rows, [Exclusion("2024-montreal", "wet tyres used")], path, date(2026, 1, 2))
    text = path.read_text()
    assert "3 races of 2024 and 2025" in text
    assert "| Montreal 2024 | wet tyres used |" in text
    assert "| Baku 2024 | no history |" in text
    assert "nan" not in text
    for name in ("wear", "forecast", "strategy"):
        assert f"figures/validation-{name}.png" in text
        assert (path.parent / "figures" / f"validation-{name}.png").stat().st_size > 5000
    with pytest.raises(ValueError, match="pitwall backtest"):
        write_report([], [], path)
