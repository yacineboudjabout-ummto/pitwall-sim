"""A bundled synthetic season, so that the app shows something without any download."""

from dataclasses import replace
from datetime import timedelta

import numpy as np

from pitwall.data.quality import assess
from pitwall.data.schema import RaceRef
from pitwall.data.store import RaceStore
from pitwall.data.synthetic import START, SyntheticTruth, generate

HISTORY = 8
DEMO_RACE_ID = "synthetic-demo"


def build_demo(store: RaceStore) -> str:
    """Store eight synthetic races to learn from and one to look at. Returns its id."""
    rng = np.random.default_rng(7)
    for index in range(HISTORY + 1):
        last = index == HISTORY
        start = START + timedelta(days=7 * index)
        ref = RaceRef(
            race_id=DEMO_RACE_ID if last else f"synthetic-history-{index + 1}",
            season=START.year,
            circuit="synthetic-ring",
            name="Demo Grand Prix (synthetic)"
            if last
            else f"Practice race {index + 1} (synthetic)",
            country="Nowhere",
            start_time=start,
            end_time=start + timedelta(hours=2),
            round=index + 1,
            is_sprint_weekend=False,
        )
        if store.has(ref.race_id):
            continue
        truth = SyntheticTruth()
        wear = float(np.exp(rng.normal(0.0, 0.2)))
        sc = (24, 4) if last else [(int(rng.integers(8, 40)), 4), None][index % 2]
        truth = replace(
            truth,
            safety_car=sc,
            degradation={c: d * wear for c, d in truth.degradation.items()},
        )
        race = generate(truth, 100 + index, ref)
        store.save(race, assess(race))
    return DEMO_RACE_ID
