"""Fetch races: pick them, download them, fill gaps, grade and store them."""

from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import structlog

from pitwall.data.errors import DataError, ProviderUnavailableError, RaceNotFoundError
from pitwall.data.jolpica import JolpicaProvider
from pitwall.data.merge import fill_gaps, has_gaps
from pitwall.data.openf1 import OpenF1Provider
from pitwall.data.provider import RaceDataProvider
from pitwall.data.quality import QualityReport, assess
from pitwall.data.schema import RaceRef, RaceTables
from pitwall.data.store import RaceStore

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class FetchOutcome:
    race_id: str
    name: str
    quality: str
    # "stored", "already stored" or the error that stopped this race.
    detail: str


class DataService:
    def __init__(
        self,
        store: RaceStore,
        primary: RaceDataProvider,
        filler: RaceDataProvider | None = None,
    ) -> None:
        self.store = store
        self._primary = primary
        self._filler = filler
        self._filler_error: str | None = None

    @classmethod
    def default(cls, root: Path) -> "DataService":
        raw = root / "raw"
        return cls(RaceStore(root), OpenF1Provider(raw), JolpicaProvider(raw))

    def select(self, season: int, circuit: str | None) -> list[RaceRef]:
        refs = self._primary.list_races(season)
        if circuit is None:
            return refs
        chosen = [ref for ref in refs if ref.circuit == circuit]
        if not chosen:
            names = ", ".join(sorted(ref.circuit for ref in refs))
            raise RaceNotFoundError(
                f"No race at '{circuit}' in {season}.", f"Choose from: {names}."
            )
        return chosen

    def fetch(
        self, season: int, circuit: str | None = None, *, refresh: bool = False
    ) -> Iterator[FetchOutcome]:
        """Yield one outcome per race, so finished races survive a later failure."""
        refs = self.select(season, circuit)
        missing = [ref for ref in refs if refresh or not self.store.has(ref.race_id)]
        if isinstance(self._primary, OpenF1Provider) and len(missing) > 1:
            self._primary.prefetch(missing)
        for ref in refs:
            if ref not in missing:
                quality = self.store.quality(ref.race_id).status
                yield FetchOutcome(ref.race_id, ref.name, quality, "already stored")
                continue
            try:
                report = self._fetch_one(ref)
            except DataError as error:
                yield FetchOutcome(ref.race_id, ref.name, "error", str(error))
            else:
                yield FetchOutcome(ref.race_id, ref.name, report.status, "stored")

    def _fetch_one(self, ref: RaceRef) -> QualityReport:
        race = self._primary.load(ref)
        if self._filler is not None and has_gaps(race):
            race = self._fill(ref, race, self._filler)
        report = assess(race)
        self.store.save(race, report)
        return report

    def _fill(self, ref: RaceRef, race: RaceTables, filler: RaceDataProvider) -> RaceTables:
        if self._filler_error is None:
            try:
                other = next(
                    r
                    for r in filler.list_races(ref.season)
                    if r.start_time.date() == ref.start_time.date()
                )
                return fill_gaps(race, filler.load(other))
            except StopIteration:
                return _noted(race, f"gaps not filled: {filler.name} has no race on that date")
            except ProviderUnavailableError as error:
                # Do not wait for the same dead host once per race.
                self._filler_error = error.message
                log.warning("gap filler unavailable", source=filler.name, reason=error.message)
        return _noted(race, f"gaps not filled: {self._filler_error} Retry with --refresh.")


def _noted(race: RaceTables, note: str) -> RaceTables:
    return replace(race, notes=(*race.notes, note))
