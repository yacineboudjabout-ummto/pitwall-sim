import pytest

from pitwall.config import circuits
from pitwall.rules import _season, regime, rules_for

SEASONS = (2023, 2024, 2025, 2026)


def test_monaco_needs_three_sets_in_2025_only() -> None:
    assert {s: rules_for(s, "monaco").min_tyre_sets for s in SEASONS} == {
        2023: 1, 2024: 1, 2025: 3, 2026: 1,
    }  # fmt: skip


def test_qatar_tyre_life_limits() -> None:
    limits = {s: rules_for(s, "lusail").max_laps_per_set for s in SEASONS}
    assert limits == {2023: 18, 2024: None, 2025: 25, 2026: 27}
    assert not rules_for(2023, "lusail").safety_car_laps_count_towards_max
    assert rules_for(2025, "lusail").safety_car_laps_count_towards_max


def test_fastest_lap_point_ended_after_2024() -> None:
    assert [rules_for(s, "monza").fastest_lap_point for s in SEASONS] == [True, True, False, False]


def test_2026_is_its_own_regime() -> None:
    assert regime(2023) == regime(2025) != regime(2026)


@pytest.mark.parametrize("season", SEASONS)
def test_every_rule_is_cited_and_every_event_is_a_known_circuit(season: int) -> None:
    file = _season(season)
    assert file.season == season
    assert set(file.events) <= set(circuits())
    for circuit in circuits():
        cited = {c.rule for c in rules_for(season, circuit).citations}
        overridden = set(file.events.get(circuit, {})) - {
            "citations",
            "safety_car_laps_count_towards_max",
        }
        assert overridden <= cited
    assert {"min_dry_compounds", "dry_sets", "points", "red_flag_tyre_change"} <= cited


def test_unknown_season_lists_the_available_ones() -> None:
    with pytest.raises(ValueError, match="2023, 2024, 2025, 2026"):
        rules_for(1999, "monza")
