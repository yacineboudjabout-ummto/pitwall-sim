"""Locations and static configuration files."""

import os
from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict

_PACKAGE = Path(__file__).parent


def data_dir() -> Path:
    """Where fetched races are stored. Override with PITWALL_DATA_DIR."""
    # `or` also covers a variable that is set but empty, as in an unedited .env file.
    return Path(os.environ.get("PITWALL_DATA_DIR") or "data")


def config_dir() -> Path:
    """The packaged configs when installed, or `configs/` in a source checkout."""
    packaged = _PACKAGE / "_configs"
    return packaged if packaged.is_dir() else _PACKAGE.parents[1] / "configs"


class Circuit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    slug: str
    name: str
    openf1_key: int
    jolpica_id: str


@cache
def nominations() -> dict[tuple[int, str], dict[str, int]]:
    """C-number behind HARD, MEDIUM and SOFT, for the events where a source states it."""
    raw = yaml.safe_load((config_dir() / "nominations.yaml").read_text())
    return {
        (int(season), circuit): {
            name.upper(): int(entry[name].removeprefix("C")) for name in ("hard", "medium", "soft")
        }
        for season, events in raw["events"].items()
        for circuit, entry in events.items()
    }


@cache
def circuits() -> dict[str, Circuit]:
    raw = yaml.safe_load((config_dir() / "circuits.yaml").read_text())
    return {slug: Circuit(slug=slug, **values) for slug, values in raw.items()}
