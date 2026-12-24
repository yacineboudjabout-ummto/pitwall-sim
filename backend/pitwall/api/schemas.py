"""Requests and responses. The dashboard's types are generated from these."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from pitwall.sim.strategy import Strategy

Compound = Literal["SOFT", "MEDIUM", "HARD"]
AnyCompound = Literal["SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET", "UNKNOWN"]
Kind = Literal["sc", "vsc", "red"]
Status = Literal["green", "yellow", "vsc", "sc", "red"]
Quality = Literal["ok", "degraded", "unusable"]
Goal = Literal["time", "position", "points", "podium"]
DriverCode = Annotated[str, Field(min_length=1, max_length=4)]
# Enough for a standard error of about 0.08 places, and never more than a second of work.
MAX_SIMULATIONS = 10_000


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Problem(Model):
    """Every error has this shape: what went wrong, and what to do next."""

    error: str
    next_step: str


class Health(Model):
    status: Literal["ok"]
    version: str
    stored_races: int
    real_races: int


class RaceSummary(Model):
    race_id: str
    season: int
    round: int | None
    name: str
    circuit: str
    circuit_name: str
    quality: Quality
    is_synthetic: bool
    start_time: datetime
    # Whether the shape of the circuit is stored.
    has_track: bool


class Driver(Model):
    number: int
    code: str
    name: str
    team: str
    # Six hexadecimal digits, as published. None for invented teams.
    team_colour: str | None
    # Names of the photographs in /media, if there are any. Empty for invented races.
    photo: str
    car_photo: str
    grid: int | None
    finish: int | None
    status: Literal["finished", "dnf", "dns", "dsq", "unclassified"]
    laps: int
    points: float


class Stint(Model):
    driver: str
    stint: int
    lap_start: int
    lap_end: int
    compound: AnyCompound
    age_at_start: int
    # Average clean lap in seconds, and seconds lost per lap over the stint. None if too short.
    pace_s: float | None
    loss_per_lap_s: float | None


class Stop(Model):
    driver: str
    lap: int
    lane_s: float | None
    stationary_s: float | None
    places_lost: int | None
    status: Status


class Period(Model):
    status: Status
    lap_start: int
    lap_end: int


class Conditions(Model):
    air_c: float | None
    track_c: float | None
    track_min_c: float | None
    track_max_c: float | None
    rain: bool


class QualityCheck(Model):
    name: str
    level: Literal["info", "ok", "degraded", "unusable"]
    detail: str


class RaceDetail(Model):
    summary: RaceSummary
    laps: int
    drivers: list[Driver]
    stints: list[Stint]
    stops: list[Stop]
    periods: list[Period]
    # Laps on which most cars used intermediate or wet tyres.
    wet_laps: list[int]
    conditions: Conditions
    checks: list[QualityCheck]
    # Position at the end of each lap, by driver code. None once a car is out.
    positions: dict[str, list[int | None]]
    # Earlier races the engine can learn from, and why it cannot, if so.
    history: int
    engine_blocked: str | None
    models_ready: bool


class PhotoView(Model):
    """A stored photograph, with everything its licence asks us to show."""

    kind: Literal["driver", "car", "circuit"]
    key: str
    shows: str
    small: str
    large: str
    author: str
    licence: str
    licence_url: str | None
    page: str
    focus: float


class MediaView(Model):
    photos: list[PhotoView]
    # Listed pictures that are not stored yet.
    missing: int


class TrackView(Model):
    """The line one car drove on one clean lap, in metres, as stations at equal distances."""

    # Where it was measured: another season of the same circuit if this race has no usable lap.
    race_id: str
    is_synthetic: bool
    # The lap it was measured on. Empty for an invented circuit.
    driver: str
    lap: int
    lap_time_s: float
    length_m: float
    climb_m: float
    x: list[float]
    y: list[float]
    z: list[float]
    # Share of the lap time gone at each station.
    time: list[float]


class CarTiming(Model):
    """Seconds since the start of the race."""

    driver: str
    # When each lap began, then when the last one ended. Laps without a time end the list.
    marks: list[float]


class PitWindow(Model):
    driver: str
    lap: int
    enters_s: float
    leaves_s: float


class TimedPeriod(Model):
    status: Status
    starts_s: float
    ends_s: float


class TimingView(Model):
    """What was timed. Where a car is between two marks is for the viewer to interpolate."""

    duration_s: float
    cars: list[CarTiming]
    pits: list[PitWindow]
    periods: list[TimedPeriod]


class Outline(Model):
    """A circuit from above, in a square of 1000 by 1000."""

    race_id: str
    points: list[tuple[int, int]]


class ScenarioEvent(Model):
    kind: Kind
    lap: int = Field(ge=1, le=100)
    laps: int = Field(default=4, ge=1, le=20)


class Scenario(Model):
    """What differs from the race as expected."""

    events: list[ScenarioEvent] = Field(default=[], max_length=4)
    wear: float = Field(default=1.0, ge=0.0, le=3.0)
    penalty_s: float = Field(default=0.0, ge=0.0, le=60.0)
    slow_stop_s: float = Field(default=0.0, ge=0.0, le=60.0)
    grid: int | None = Field(default=None, ge=1, le=30)
    start: Compound | None = None


class Measured(Model):
    value: float
    se: float


class OutcomeView(Model):
    simulations: int
    positions: list[float]
    position: Measured
    position_p10: int
    position_p50: int
    position_p90: int
    points: Measured
    win: Measured
    podium: Measured
    in_points: Measured
    retired: float


class PlanView(Model):
    label: str
    strategy: Strategy


class SimulateRequest(Model):
    driver: DriverCode
    strategy: Strategy
    scenario: Scenario = Scenario()
    simulations: int = Field(default=4000, ge=1000, le=MAX_SIMULATIONS)


class CompareRequest(Model):
    runs: list[SimulateRequest] = Field(min_length=1, max_length=4)


class CompareResponse(Model):
    outcomes: list[OutcomeView]


class OptimizeRequest(Model):
    driver: DriverCode
    scenario: Scenario = Scenario()
    objective: Goal = "position"
    risk: float = Field(default=0.0, ge=0.0, le=1.0)


class RankedPlan(Model):
    plan: PlanView
    behind: float
    behind_se: float
    too_close: bool


class Window(Model):
    stop: int
    laps: list[int]
    best_lap: int


class AdviceView(Model):
    driver: str
    plan: PlanView
    outcome: OutcomeView
    too_close: bool
    windows: list[Window]
    reasons: list[str]
    ranked: list[RankedPlan]
    # Set when the scenario holds an event: the plan being driven before it.
    before: PlanView | None = None


class FieldAdvice(Model):
    """One recommendation per car, for the Gantt."""

    drivers: list[AdviceView]


class CallRequest(Model):
    driver: DriverCode
    lap: int = Field(ge=2, le=100)


class CallView(Model):
    lap: int
    call: Literal["box now", "stay out", "extend", "no more stops"]
    next_stop: int | None
    next_compound: Compound | None
    too_close: bool
    reasons: list[str]
    # What the team did at the end of this lap.
    team_stopped: bool


class CurvePoint(Model):
    age: int
    low: float
    middle: float
    high: float


class LapPoint(Model):
    age: int
    loss: float


class TyreCurve(Model):
    compound: Compound
    curve: list[CurvePoint]
    # The race's own laps, which the model has not seen.
    laps: list[LapPoint]
    offset_s: float
    wear_s: float
    oldest_seen: float


class TyresView(Model):
    curves: list[TyreCurve]
    earlier_races: int
    earlier_here: int
    pit_loss_s: float
    pit_loss_sc_s: float | None
    pit_loss_vsc_s: float | None
    chance_sc: float
    chance_vsc: float
    chance_red: float


class UndercutRequest(Model):
    gap_s: float = Field(ge=0.0, le=10.0)
    lap: int = Field(ge=2, le=100)
    ahead_compound: Compound
    ahead_age: int = Field(ge=0, le=60)
    behind_compound: Compound
    behind_age: int = Field(ge=0, le=60)
    new_compound: Compound = "HARD"
    # Positive when the car behind is faster, in seconds per lap.
    pace_advantage_s: float = Field(default=0.0, ge=-2.0, le=2.0)


class UndercutPoint(Model):
    lap: int
    # Chance to be ahead once both have stopped, when stopping one lap earlier.
    chance: float
    # The same when both stop on the same lap.
    chance_together: float


class UndercutView(Model):
    points: list[UndercutPoint]


class JobView(Model):
    job_id: str
    state: Literal["queued", "running", "done", "failed"]
    progress: float
    message: str
    problem: Problem | None = None


class FetchRequest(Model):
    season: int = Field(ge=2023, le=2100)
    circuit: str | None = Field(default=None, max_length=40)


class MediaRequest(Model):
    what: Literal["photos", "circuits"]


class BacktestRow(Model):
    group: str
    rival: str
    places: Measured
    places_verdict: str
    time_s: Measured
    time_verdict: str


class BacktestCoverage(Model):
    group: str
    races: int
    level_80: Measured
    level_95: Measured
    wear_correlation: Measured


class BacktestView(Model):
    strategy: list[BacktestRow]
    coverage: list[BacktestCoverage]
