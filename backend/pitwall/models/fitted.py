"""All models for one race, fitted from one training view."""

from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from pitwall.models.clean import CleanLaps, clean_laps
from pitwall.models.laptime import MIN_LAPS_PER_RACE, LapTimeModel, fit_laptime
from pitwall.models.neutralisation import NeutralisationModel, fit_neutralisation
from pitwall.models.pace import (
    PaceModel,
    StartModel,
    fit_pace,
    fit_retirement_rate,
    fit_start,
)
from pitwall.models.pitloss import PitLossModel, fit_pit_loss, stop_losses
from pitwall.models.traffic import OvertakeModel, duels, fit_overtaking
from pitwall.models.view import TrainingView
from pitwall.models.weather import WeatherModel, fit_weather
from pitwall.rules import regime

MIN_RACES = 2


class NotEnoughDataError(Exception):
    """Too few earlier races to fit the models."""


@dataclass(frozen=True)
class FittedModels:
    laptime: LapTimeModel
    pitloss: PitLossModel
    neutralisation: NeutralisationModel
    overtaking: OvertakeModel
    weather: WeatherModel
    pace: PaceModel
    start: StartModel
    # Chance per lap that a car retires.
    retirement_rate: float
    # Where the models came from, so a result can always be traced to its data.
    season: int
    cutoff: datetime
    hindsight: bool
    pooled_regimes: bool
    race_ids: tuple[str, ...]
    fingerprint: str
    lap_counts: dict[str, int]


def fit_all(
    view: TrainingView, season: int, *, form: str = "linear", pool_regimes: bool = False
) -> FittedModels:
    """Fit everything needed to simulate a race of `season`.

    Tyres and overtaking depend on the cars, so by default they only use races of the same
    technical regime. Pit loss and Safety Cars depend on the circuit and use every race.
    """
    laps = clean_laps(view)
    everything = fit_laptime(_enough(laps), form)
    own = everything
    same = [r for r in view.races if regime(int(r.races["season"].iloc[0])) == regime(season)]
    if not pool_regimes and len(same) < len(view.races):
        ids = {r.race_id for r in same}
        kept = laps.laps[laps.laps["race_id"].isin(ids)]
        if (kept.groupby("race_id").size() >= MIN_LAPS_PER_RACE).sum() < MIN_RACES:
            raise NotEnoughDataError(
                f"Fewer than {MIN_RACES} dry races of the {season} regime come before this one. "
                "Use pool_regimes=True to borrow tyre data from older cars."
            )
        own = fit_laptime(kept, form)

    modelled = {r.race_id for r in everything.races}
    losses = [stop_losses(r, everything) for r in view.races if r.race_id in modelled]
    in_regime = {r.race_id for r in own.races}
    return FittedModels(
        laptime=own,
        pitloss=fit_pit_loss(_concat(losses)),
        neutralisation=fit_neutralisation(view.races),
        overtaking=fit_overtaking([duels(r, own) for r in view.races if r.race_id in in_regime]),
        weather=fit_weather(view.races),
        pace=fit_pace(view.races, own),
        start=fit_start(view.races),
        retirement_rate=fit_retirement_rate(view.races),
        season=season,
        cutoff=view.cutoff,
        hindsight=view.hindsight,
        pooled_regimes=pool_regimes,
        race_ids=view.race_ids,
        fingerprint=view.fingerprint,
        lap_counts=laps.counts,
    )


def _enough(laps: CleanLaps) -> pd.DataFrame:
    if (laps.laps.groupby("race_id").size() >= MIN_LAPS_PER_RACE).sum() < MIN_RACES:
        raise NotEnoughDataError(
            f"Fewer than {MIN_RACES} dry races come before this one. Fetch an earlier season."
        )
    return laps.laps


def _concat(frames: list[pd.DataFrame]) -> pd.DataFrame:
    return pd.concat([f for f in frames if len(f)], ignore_index=True)
