from pathlib import Path

import pytest
import yaml

from pitwall.config import circuits, config_dir, data_dir


@pytest.mark.parametrize(("value", "expected"), [(None, "data"), ("", "data"), ("/x", "/x")])
def test_data_dir(monkeypatch: pytest.MonkeyPatch, value: str | None, expected: str) -> None:
    if value is None:
        monkeypatch.delenv("PITWALL_DATA_DIR", raising=False)
    else:
        monkeypatch.setenv("PITWALL_DATA_DIR", value)
    assert data_dir() == Path(expected)


def test_circuit_identifiers_are_unique() -> None:
    all_circuits = list(circuits().values())
    assert len({c.openf1_key for c in all_circuits}) == len(all_circuits)
    assert len({c.jolpica_id for c in all_circuits}) == len(all_circuits)


def test_nominations_name_known_events_and_sources() -> None:
    raw = yaml.safe_load((config_dir() / "nominations.yaml").read_text())
    for events in raw["events"].values():
        assert set(events) <= set(circuits())
        for entry in events.values():
            assert entry["hard"] < entry["medium"] < entry["soft"]
            assert entry["source"] in raw["sources"]
            assert entry["basis"] in {"stated", "implied"}
