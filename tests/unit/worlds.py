"""Small invented races for testing the simulator."""

from dataclasses import replace
from functools import cache

import numpy as np

from pitwall.data.synthetic import SyntheticTruth
from pitwall.models.fitted import FittedModels, fit_all
from pitwall.rules import EventRules, rules_for
from pitwall.sim.engine import RaceState
from pitwall.sim.setup import Car, RaceSetup
from tests.unit.seasons import season, view


@cache
def models() -> FittedModels:
    fitted = fit_all(view(season(SyntheticTruth(), races=6)), 2000)
    # Synthetic races hold no real duels, so give overtaking plain, known coefficients.
    overtaking = replace(
        fitted.overtaking, coefficients=np.array([-3.0, 1.0, 1.5]), circuits={}, circuit_sd=0.1
    )
    # Every synthetic Safety Car lasts 4 laps and queues the field at once, which makes its end
    # predictable and its stops nearly free. Use values like those measured on real races.
    pitloss = replace(
        fitted.pitloss, ratio={"green": (1.0, 0.0), "vsc": (0.68, 0.3), "sc": (0.67, 0.3)}
    )
    lengths = {**fitted.neutralisation.durations, "sc": np.array([2, 3, 4, 4, 5, 6, 8])}
    neutralisation = replace(fitted.neutralisation, durations=lengths)
    return replace(
        fitted, overtaking=overtaking, pitloss=pitloss, neutralisation=neutralisation,
        retirement_rate=1e-9,
    )  # fmt: skip


def rules(**changes: object) -> EventRules:
    return rules_for(2000, "synthetic-ring").model_copy(update=changes)


def world(paces: list[float], laps: int = 50, **changes: object) -> RaceSetup:
    """Cars on the grid in list order, without random Safety Cars unless asked for."""
    setup = RaceSetup(
        race_id="invented", circuit="ring-0", season=2000, laps=laps,
        cars=tuple(
            Car(number=i + 1, code=f"C{i + 1:02}", team=f"team-{i}", grid=i + 1, pace=p)
            for i, p in enumerate(paces)
        ),
        models=models(), rules=rules(), random_neutralisations=False,
    )  # fmt: skip
    return setup.with_changes(**changes)


def rolling(gaps: list[float], next_lap: int, age: int = 0, compound: int = 1) -> RaceState:
    """All cars running on the same tyre at the start of `next_lap`."""
    n = len(gaps)
    return RaceState(
        next_lap=next_lap, gap=np.array(gaps), compound=np.full(n, compound),
        age=np.full(n, age), running=np.ones(n, dtype=bool),
    )  # fmt: skip
