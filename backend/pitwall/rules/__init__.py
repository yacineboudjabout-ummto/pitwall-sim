"""Sporting rules per season and event, read from `configs/seasons/`."""

from functools import cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from pitwall.config import config_dir


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    rule: str
    document: str
    article: str | None = None
    url: HttpUrl
    # False when we only read a secondary source.
    primary: bool = True


class EventRules(BaseModel):
    """Rules that apply to one race."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    min_dry_compounds: int = Field(ge=1)
    min_tyre_sets: int = Field(ge=1)
    max_laps_per_set: int | None = Field(default=None, ge=1)
    safety_car_laps_count_towards_max: bool = True
    dry_sets: int = Field(ge=1)
    dry_sets_sprint_weekend: int = Field(ge=1)
    red_flag_tyre_change: bool
    pit_lane_speed_kph: float = Field(gt=0)
    points: tuple[float, ...]
    fastest_lap_point: bool
    citations: tuple[Citation, ...]


class SeasonFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    season: int
    # Seasons in the same regime may share tyre data by default.
    regime: str
    defaults: dict[str, Any]
    events: dict[str, dict[str, Any]] = {}


@cache
def _season(season: int) -> SeasonFile:
    path = season_path(season)
    if not path.exists():
        known = ", ".join(sorted(p.stem for p in path.parent.glob("*.yaml")))
        raise ValueError(f"No rules for season {season}. Available: {known}.")
    return SeasonFile.model_validate(yaml.safe_load(path.read_text()))


def season_path(season: int) -> Path:
    return config_dir() / "seasons" / f"{season}.yaml"


def regime(season: int) -> str:
    return _season(season).regime


def rules_for(season: int, circuit: str) -> EventRules:
    """Season defaults with the event's overrides applied. Citations are added together."""
    file = _season(season)
    override = dict(file.events.get(circuit, {}))
    citations = [*file.defaults["citations"], *override.pop("citations", [])]
    return EventRules.model_validate({**file.defaults, **override, "citations": citations})
