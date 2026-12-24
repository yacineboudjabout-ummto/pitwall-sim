"""The only way to hand race data to a model fit. It refuses data from the future."""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from pitwall.data.schema import RaceTables
from pitwall.data.store import RaceStore, StoredRace
from pitwall.rules import regime


class LeakageError(Exception):
    """Training data includes the target race or something after it."""


@dataclass(frozen=True)
class TrainingView:
    races: tuple[RaceTables, ...]
    cutoff: datetime
    target_race_id: str | None
    # True when the data was allowed to include the future. Follows the model everywhere.
    hindsight: bool = False

    def __post_init__(self) -> None:
        if self.hindsight:
            return
        for race in self.races:
            start = race.races["start_time"].iloc[0]
            if race.race_id == self.target_race_id:
                raise LeakageError(f"{race.race_id} is the race being predicted.")
            latest = race.laps["start_time"].max()
            if start >= self.cutoff or (pd.notna(latest) and latest >= self.cutoff):
                raise LeakageError(f"{race.race_id} has data at or after the cutoff {self.cutoff}.")

    @property
    def race_ids(self) -> tuple[str, ...]:
        return tuple(r.race_id for r in self.races)

    @property
    def fingerprint(self) -> str:
        """Hash of the training laps, to tell later which data produced a model."""
        digest = hashlib.sha256()
        for race in self.races:
            digest.update(race.race_id.encode())
            digest.update(pd.util.hash_pandas_object(race.laps, index=False).to_numpy().tobytes())
        return digest.hexdigest()[:16]

    @classmethod
    def before(
        cls, store: RaceStore, race_id: str, *, same_regime_only: bool = False
    ) -> "TrainingView":
        """Everything that finished before the target race started."""
        target = next((r for r in store.list() if r.race_id == race_id), None)
        if target is None:
            store.load(race_id)  # raises RaceNotFoundError with a hint
            raise AssertionError
        cutoff = _start(store, target)
        chosen = [
            r
            for r in _usable(store.list(), synthetic=target.is_synthetic)
            if r.race_id != race_id
            and _start(store, r) < cutoff
            and (not same_regime_only or regime(r.season) == regime(target.season))
        ]
        return cls(tuple(store.load(r.race_id) for r in chosen), cutoff, race_id)

    @classmethod
    def before_among(cls, races: Sequence[RaceTables], target: RaceTables) -> "TrainingView":
        """Like `before`, for races that are already in memory."""
        cutoff = target.races["start_time"].iloc[0].to_pydatetime()
        earlier = [
            r
            for r in races
            if r.race_id != target.race_id and r.races["start_time"].iloc[0] < cutoff
        ]
        earlier.sort(key=lambda r: r.races["start_time"].iloc[0])
        return cls(tuple(earlier), cutoff, target.race_id)

    @classmethod
    def hindsight_of(cls, store: RaceStore, seasons: Sequence[int]) -> "TrainingView":
        """All stored races of some seasons. For description only, never for a backtest."""
        chosen = [r for r in _usable(store.list()) if r.season in seasons]
        races = tuple(store.load(r.race_id) for r in chosen)
        latest = max(r.laps["start_time"].max() for r in races)
        return cls(races, latest.to_pydatetime(), None, hindsight=True)


def _usable(races: Sequence[StoredRace], *, synthetic: bool = False) -> list[StoredRace]:
    """Real and synthetic races never mix."""
    return [r for r in races if r.quality != "unusable" and r.is_synthetic == synthetic]


def _start(store: RaceStore, race: StoredRace) -> datetime:
    return store.start_time(race.race_id)
