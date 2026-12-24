import pytest

from pitwall.data.synthetic import SyntheticTruth
from pitwall.models.clean import clean_laps
from pitwall.models.selection import (
    FormScore,
    assign_folds,
    compare_forms,
    simplest_good_form,
)
from tests.unit.seasons import season, view

LAPS = clean_laps(view(season(SyntheticTruth(), races=6))).laps


def test_a_driver_always_keeps_a_stint_for_training() -> None:
    fold = assign_folds(LAPS, 3, 0)
    for _, own in LAPS.assign(fold=fold).groupby(["race_id", "driver_number"]):
        assert own.groupby("stint")["fold"].nunique().max() == 1
        for k in range(3):
            assert (own["fold"] != k).any()


def test_true_form_wins_on_synthetic_data() -> None:
    scores = compare_forms(LAPS)
    assert simplest_good_form(scores) == "linear"
    by_form = {s.form: s for s in scores}
    assert by_form["none"].worse_by > 3 * by_form["none"].worse_by_se
    # Mean absolute error of pure noise is 0.8 standard deviations.
    assert by_form["linear"].mae == pytest.approx(0.8 * 0.25, rel=0.15)


def test_ties_go_to_the_simpler_form() -> None:
    scores = [FormScore("cliff", 0.30, 0.0, 0.0), FormScore("linear", 0.301, 0.001, 0.002)]
    assert simplest_good_form(scores) == "linear"
