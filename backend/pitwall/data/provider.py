"""The interface every race data source implements."""

from typing import Protocol

from pitwall.data.schema import RaceRef, RaceTables


class RaceDataProvider(Protocol):
    @property
    def name(self) -> str: ...

    def list_races(self, season: int) -> list[RaceRef]:
        """Races of a season that were not cancelled, in date order."""
        ...

    def load(self, ref: RaceRef) -> RaceTables:
        """Load one finished race as normalized tables."""
        ...
