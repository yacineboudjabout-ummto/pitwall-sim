"""Run the backtest over seasons, several races at a time. Finished races are kept on disk."""

import multiprocessing
import os
from collections.abc import Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pitwall.data.schema import RaceTables
from pitwall.data.store import RaceStore
from pitwall.models.clean import clean_laps
from pitwall.models.view import TrainingView
from pitwall.validate.backtest import (
    Exclusion,
    backtest_race,
    exclusion,
    save_result,
    stored_result,
)

# Filled before the workers are forked, so they share one copy of the races.
_RACES: dict[str, RaceTables] = {}


def _one(race_id: str) -> dict[str, Any]:
    return backtest_race(list(_RACES.values()), _RACES[race_id])


def plan_backtest(
    store: RaceStore, seasons: Sequence[int]
) -> tuple[list[str], list[Exclusion], dict[str, RaceTables]]:
    entries = [e for e in store.list() if not e.is_synthetic]
    races = {e.race_id: store.load(e.race_id) for e in entries if e.quality != "unusable"}
    chosen, excluded = [], []
    for entry in entries:
        if entry.season not in seasons:
            continue
        race = races.get(entry.race_id)
        reason = "too much missing data" if race is None else exclusion(race, entry.quality)
        if reason is None:
            chosen.append(entry.race_id)
        else:
            excluded.append(Exclusion(entry.race_id, reason))
    return chosen, excluded, races


def run_backtest(
    store: RaceStore,
    folder: Path,
    seasons: Sequence[int],
    *,
    workers: int | None = None,
    refresh: bool = False,
) -> Iterator[tuple[int, int, str]]:
    """Yield (done, total, race id) as races finish. Results are read back from `folder`."""
    chosen, _, races = plan_backtest(store, seasons)
    todo = [r for r in chosen if refresh or stored_result(folder, r) is None]
    done = len(chosen) - len(todo)
    if not todo:
        return
    _RACES.clear()
    _RACES.update(races)
    # Prepare the laps once here. The workers inherit the result.
    clean_laps(TrainingView(tuple(races.values()), datetime.now(UTC), None, hindsight=True))
    count = workers or max(1, min(5, (os.cpu_count() or 2) // 2))
    context = multiprocessing.get_context("fork")
    # The longest history takes longest, so start with it.
    with ProcessPoolExecutor(count, mp_context=context) as pool:
        futures = {pool.submit(_one, r): r for r in reversed(todo)}
        for future in as_completed(futures):
            save_result(folder, future.result())
            done += 1
            yield done, len(chosen), futures[future]
