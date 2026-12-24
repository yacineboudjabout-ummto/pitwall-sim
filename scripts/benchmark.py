"""Time 10,000 simulations of one race for one strategy.

uv run python scripts/benchmark.py [race_id]
"""

import os
import platform
import statistics
import sys
import time
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from pitwall.config import data_dir
from pitwall.data.store import RaceStore
from pitwall.models.fitted import fit_all
from pitwall.models.view import TrainingView
from pitwall.sim.engine import Simulator
from pitwall.sim.setup import setup_from_race
from pitwall.sim.strategy import PlannedStop, Strategy

SIMULATIONS = 10_000
REPEATS = 5


def processor() -> str:
    info = Path("/proc/cpuinfo")
    if info.exists():
        for line in info.read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or "unknown processor"


def main() -> None:
    race_id = sys.argv[1] if len(sys.argv) > 1 else "2025-monza"
    store = RaceStore(data_dir())
    race = store.load(race_id)
    season = int(race.races["season"].iloc[0])
    setup = setup_from_race(race, fit_all(TrainingView.before(store, race_id), season))
    middle = setup.laps // 2
    plan = Strategy(start="MEDIUM", stops=(PlannedStop(lap=middle, compound="HARD"),))
    print(f"{processor()}, {os.cpu_count()} threads, Python {platform.python_version()}")
    print(f"{race_id}: {len(setup.cars)} cars, {setup.laps} laps, {SIMULATIONS:,} simulations")
    cold, warm = [], []
    for _ in range(REPEATS):
        simulator = Simulator(setup)
        for times in (cold, warm):
            begin = time.perf_counter()
            simulator.run([plan] * len(setup.cars), SIMULATIONS)
            times.append(time.perf_counter() - begin)
    print(
        f"first strategy {statistics.median(cold):.2f} s, "
        f"each further strategy {statistics.median(warm):.2f} s (median of {REPEATS})"
    )


if __name__ == "__main__":
    main()
