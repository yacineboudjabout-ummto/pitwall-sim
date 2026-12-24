"""Synthetic seasons: many generated races with known parameters."""

from dataclasses import replace
from datetime import timedelta

import numpy as np

from pitwall.data.schema import RaceRef, RaceTables
from pitwall.data.synthetic import START, SyntheticTruth, generate
from pitwall.models.view import TrainingView


def ref(index: int, circuit: str) -> RaceRef:
    start = START + timedelta(days=7 * index)
    return RaceRef(
        race_id=f"synthetic-{index}", season=2000, circuit=circuit, name="Synthetic (not real)",
        country="Nowhere", start_time=start, end_time=start + timedelta(hours=2), round=index + 1,
    )  # fmt: skip


def season(
    truth: SyntheticTruth, races: int = 12, circuits: int = 4, seed: int = 0, spread: float = 0.0
) -> list[RaceTables]:
    """Races whose wear differs from `truth` by a random factor with standard deviation `spread`."""
    rng = np.random.default_rng(seed)
    tables = []
    for i in range(races):
        factor = float(np.exp(rng.normal(0.0, spread)))
        own = replace(truth, degradation={c: d * factor for c, d in truth.degradation.items()})
        tables.append(generate(own, seed * 1000 + i, ref(i, f"ring-{i % circuits}")))
    return tables


def view(races: list[RaceTables]) -> TrainingView:
    return TrainingView(tuple(races), START + timedelta(days=3650), None)
