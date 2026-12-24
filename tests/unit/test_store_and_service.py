from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pandas as pd
import pytest

from pitwall.data.errors import ProviderUnavailableError, RaceNotFoundError
from pitwall.data.openf1 import OpenF1Provider
from pitwall.data.quality import assess
from pitwall.data.schema import RaceRef, RaceTables
from pitwall.data.service import DataService
from pitwall.data.store import RaceStore
from pitwall.data.synthetic import SyntheticProvider
from tests.unit.helpers import no_wait
from tests.unit.openf1_fake import FakeOpenF1, tables


class DeadFiller:
    name = "jolpica"
    calls = 0

    def list_races(self, season: int) -> list[RaceRef]:
        self.calls += 1
        raise ProviderUnavailableError("Jolpica did not answer: cannot connect.", "Try later.")

    def load(self, ref: RaceRef) -> RaceTables:
        raise AssertionError


def openf1(tmp_path: Path, fake: FakeOpenF1) -> OpenF1Provider:
    transport = httpx.MockTransport(fake)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    return OpenF1Provider(tmp_path / "raw", limiter=no_wait(), transport=transport, now=now)


def test_store_round_trip(tmp_path: Path) -> None:
    provider = SyntheticProvider()
    race = provider.load(provider.ref)
    store = RaceStore(tmp_path)
    store.save(race, assess(race))
    loaded = store.load(race.race_id)
    for (_, a), (_, b) in zip(race.items(), loaded.items(), strict=True):
        pd.testing.assert_frame_equal(a, b)
    assert loaded.notes == race.notes
    [entry] = store.list()
    assert (entry.is_synthetic, entry.sources, entry.quality) == (True, "synthetic", "ok")


def test_unknown_race_says_how_to_fetch_it(tmp_path: Path) -> None:
    with pytest.raises(RaceNotFoundError, match="pitwall data fetch"):
        RaceStore(tmp_path).load("2024-nowhere")


def test_second_fetch_downloads_nothing(tmp_path: Path) -> None:
    fake = FakeOpenF1()
    service = DataService(RaceStore(tmp_path), openf1(tmp_path, fake))
    assert [o.detail for o in service.fetch(2024)] == ["stored"]
    count = len(fake.requests)
    assert [o.detail for o in service.fetch(2024)] == ["already stored"]
    assert len(fake.requests) == count


def test_unknown_circuit_lists_the_valid_ones(tmp_path: Path) -> None:
    service = DataService(RaceStore(tmp_path), openf1(tmp_path, FakeOpenF1()))
    with pytest.raises(RaceNotFoundError, match="yas-marina"):
        list(service.fetch(2024, "atlantis"))


def test_unreachable_filler_is_reported_not_hidden(tmp_path: Path) -> None:
    data = tables()
    data["pit"] = []
    service = DataService(RaceStore(tmp_path), openf1(tmp_path, FakeOpenF1(data)), DeadFiller())
    [outcome] = service.fetch(2024)
    assert outcome.quality == "degraded"
    notes = service.store.load(outcome.race_id).notes
    assert any("gaps not filled" in n and "--refresh" in n for n in notes)


def test_dead_filler_is_tried_once_per_run(tmp_path: Path) -> None:
    provider = SyntheticProvider()
    race = provider.load(provider.ref)
    broken = replace(race, laps=race.laps[race.laps["lap"] > 10])

    class Two:
        name = "synthetic"

        def list_races(self, season: int) -> list[RaceRef]:
            return [replace(provider.ref, race_id=f"synthetic-{i}") for i in (1, 2)]

        def load(self, ref: RaceRef) -> RaceTables:
            return broken

    filler = DeadFiller()
    list(DataService(RaceStore(tmp_path), Two(), filler).fetch(2000))
    assert filler.calls == 1


def test_one_failing_race_does_not_stop_the_others(tmp_path: Path) -> None:
    good = SyntheticProvider()

    class Flaky:
        name = "synthetic"

        def list_races(self, season: int) -> list[RaceRef]:
            return [replace(good.ref, race_id="broken"), good.ref]

        def load(self, ref: RaceRef) -> RaceTables:
            if ref.race_id == "broken":
                raise ProviderUnavailableError("It broke.", "Try again.")
            return good.load(ref)

    service = DataService(RaceStore(tmp_path), Flaky())
    assert [o.quality for o in service.fetch(2000)] == ["error", "ok"]
    assert [r.race_id for r in service.store.list()] == ["synthetic-1"]


def test_drivers_who_never_start_do_not_hurt_completeness(tmp_path: Path) -> None:
    service = DataService(RaceStore(tmp_path), openf1(tmp_path, FakeOpenF1()))
    [outcome] = service.fetch(2024)
    assert outcome.quality == "ok"
