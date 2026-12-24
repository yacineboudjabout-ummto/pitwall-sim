"""What the endpoints do: load races, keep fitted models, run the engine."""

import hashlib
import pickle
import threading
from collections.abc import Sequence
from dataclasses import asdict, replace
from datetime import UTC
from pathlib import Path

import numpy as np
import pandas as pd

import pitwall
from pitwall.api.errors import ApiError
from pitwall.api.jobs import Report
from pitwall.api.schemas import (
    AdviceView,
    CallRequest,
    CallView,
    CarTiming,
    CompareRequest,
    CompareResponse,
    Conditions,
    CurvePoint,
    Driver,
    FieldAdvice,
    LapPoint,
    Measured,
    MediaView,
    OptimizeRequest,
    OutcomeView,
    Outline,
    Period,
    PhotoView,
    PlanView,
    QualityCheck,
    RaceDetail,
    RaceSummary,
    RankedPlan,
    Scenario,
    Stint,
    Stop,
    TimedPeriod,
    TimingView,
    TrackView,
    TyreCurve,
    TyresView,
    UndercutPoint,
    UndercutRequest,
    UndercutView,
    Window,
)
from pitwall.api.schemas import PitWindow as TimedStop
from pitwall.config import circuits
from pitwall.data.schema import DRY_COMPOUNDS, RaceTables
from pitwall.data.store import RaceStore, StoredRace
from pitwall.media.photos import PhotoStore, photos, slug
from pitwall.media.tracks import Track, TrackStore, synthetic_track
from pitwall.models.clean import annotate, clean_laps
from pitwall.models.fitted import FittedModels, fit_all
from pitwall.models.laptime import design
from pitwall.models.view import TrainingView
from pitwall.optimize.advise import advise, react
from pitwall.optimize.candidates import candidates, field_plans
from pitwall.optimize.dynamic import CleanAirCosts, clean_air_costs
from pitwall.optimize.live import live_call
from pitwall.optimize.ranking import (
    Objective,
    PitWindow,
    Ranked,
    Ranking,
    rank_strategies,
)
from pitwall.rules import regime
from pitwall.sim.engine import RaceState, Simulator
from pitwall.sim.luck import BLOCK
from pitwall.sim.outcome import Estimate, Outcome, summarise
from pitwall.sim.setup import Car, Event, RaceSetup, setup_from_race
from pitwall.sim.strategy import COMPOUND_INDEX, Strategy, check_legal

# Raise when fitted models of an older version must not be reused.
MODELS_VERSION = 1
KEPT_RACES = 200
KEPT_MODELS = 6
CURVE_DRAWS = 4000
MAX_LAP_POINTS = 400
UNDERCUT_LAPS = 12
# A longer stay in the pit lane is a red flag or a retirement, and no stop.
LONGEST_LANE_S = 180.0
# Laps driven after both cars have stopped, so that the tyres have settled the matter.
UNDERCUT_SETTLE = 2


class Engine:
    """Shared by all requests. Races and models are kept in memory once loaded."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.store = RaceStore(root)
        self.tracks = TrackStore(root)
        self.photos = PhotoStore(root)
        self._races: dict[str, RaceTables] = {}
        self._models: dict[str, FittedModels] = {}
        self._setups: dict[str, tuple[RaceSetup, CleanAirCosts, list[Strategy]]] = {}
        self._lock = threading.RLock()

    # Races

    def entry(self, race_id: str) -> StoredRace:
        found = next((r for r in self.store.list() if r.race_id == race_id), None)
        if found is None:
            raise ApiError(
                404, f"Race '{race_id}' is not stored.", "Pick a race from the list, or fetch it."
            )
        return found

    def race(self, race_id: str) -> RaceTables:
        with self._lock:
            if race_id not in self._races:
                if len(self._races) >= KEPT_RACES:
                    self._races.pop(next(iter(self._races)))
                self._races[race_id] = self.store.load(race_id)
            return self._races[race_id]

    def forget(self) -> None:
        """After new races were fetched, everything built on the old set is out of date."""
        with self._lock:
            self._races.clear()
            self._models.clear()
            self._setups.clear()

    def summaries(self, season: int | None = None) -> list[RaceSummary]:
        shown = [r for r in self.store.list(season) if _shown(r)]
        stored = self.tracks.stored()
        return [self._summary(r, stored) for r in shown]

    def _summary(self, entry: StoredRace, stored: set[str]) -> RaceSummary:
        return _summary(entry, entry.is_synthetic or self._shape_of(entry, stored) is not None)

    # Pictures

    def media(self) -> MediaView:
        shown = []
        for p in photos():
            if not self.photos.has(p):
                continue
            # The mark in the address changes with the file, so browsers may keep it for good.
            small, large = (
                f"/api/v1/media/{p.kind}/{p.key}-{size}.webp?v={p.sha1[:8]}"
                for size in ("small", "large")
            )
            shown.append(
                PhotoView(
                    kind=p.kind,
                    key=p.key,
                    shows=p.shows,
                    small=small,
                    large=large,
                    author=p.author,
                    licence=p.licence,
                    licence_url=p.licence_url,
                    page=p.page,
                    focus=p.focus,
                )
            )
        return MediaView(photos=shown, missing=len(photos()) - len(shown))

    # Circuits

    def _track(self, entry: StoredRace) -> Track | None:
        if entry.is_synthetic:
            return synthetic_track(entry.race_id, self.race(entry.race_id).laps["lap_time_s"].min())
        source = self._shape_of(entry, self.tracks.stored())
        return self.tracks.get(source) if source else None

    def _shape_of(self, entry: StoredRace, stored: set[str]) -> str | None:
        """The race itself, or else the nearest season at this circuit. The view says which."""
        if entry.race_id in stored:
            return entry.race_id
        seasons = [int(i.partition("-")[0]) for i in stored if i.partition("-")[2] == entry.circuit]
        nearest = min(seasons, key=lambda s: abs(s - entry.season), default=None)
        return f"{nearest}-{entry.circuit}" if nearest else None

    def track(self, race_id: str) -> TrackView:
        found = self._track(self.entry(race_id))
        if found is None:
            raise ApiError(
                404,
                "The shape of this circuit is not stored.",
                "Fetch it with `pitwall media fetch`, or from the first page.",
            )
        shape = asdict(found)
        shape.pop("version")
        return TrackView.model_validate(shape)

    def outlines(self) -> list[Outline]:
        known = [(r.race_id, self._track(r)) for r in self.store.list() if _shown(r)]
        return [Outline(race_id=i, points=t.outline()) for i, t in known if t is not None]

    # Models

    def _earlier(self, entry: StoredRace) -> list[StoredRace]:
        """Races the engine may learn from, straight from the index."""
        return [
            r
            for r in self.store.list()
            if r.is_synthetic == entry.is_synthetic
            and r.quality != "unusable"
            and r.start_time < entry.start_time
        ]

    def _history(self, entry: StoredRace) -> TrainingView:
        """Like TrainingView.before, from races already in memory."""
        earlier = [self.race(r.race_id) for r in self._earlier(entry)]
        return TrainingView.before_among(earlier, self.race(entry.race_id))

    def _model_file(self, race_id: str) -> Path:
        stamp = f"{MODELS_VERSION}-{pitwall.__version__}-{self.store.stamp()}"
        name = hashlib.sha256(stamp.encode()).hexdigest()[:12]
        return self.root / "models" / f"{race_id}-{name}.pickle"

    def ready(self, race_id: str) -> bool:
        return race_id in self._setups or self._model_file(race_id).exists()

    def prepare(self, race_id: str, report: Report | None = None) -> None:
        """Fit the models for a race, unless they are kept from before."""
        tell = report or (lambda _progress, _message: None)
        with self._lock:
            if race_id in self._setups:
                return
            entry, path = self.entry(race_id), self._model_file(race_id)
            if path.exists():
                # Written by this program into its own data folder, never downloaded.
                models: FittedModels = pickle.loads(path.read_bytes())  # noqa: S301
            else:
                tell(0.1, "Loading earlier races")
                view = self._history(entry)
                tell(0.5, f"Learning from {len(view.races)} earlier races")
                models = fit_all(view, entry.season)
                path.parent.mkdir(parents=True, exist_ok=True)
                partial = path.with_suffix(".part")
                partial.write_bytes(pickle.dumps(models))
                partial.replace(path)
            tell(0.95, "Preparing the simulator")
            setup = setup_from_race(self.race(race_id), models)
            costs = clean_air_costs(setup)
            while len(self._setups) >= KEPT_MODELS:
                self._setups.pop(next(iter(self._setups)))
            self._setups[race_id] = (setup, costs, field_plans(setup, costs))

    def setup(self, race_id: str) -> tuple[RaceSetup, CleanAirCosts, list[Strategy]]:
        self.entry(race_id)
        if not self.ready(race_id):
            raise ApiError(
                409,
                "The engine has not learned from the earlier races yet.",
                f"Start POST /api/v1/races/{race_id}/prepare and wait for it to finish.",
            )
        self.prepare(race_id)
        return self._setups[race_id]

    # Views of a stored race

    def detail(self, race_id: str) -> RaceDetail:
        entry, race = self.entry(race_id), self.race(race_id)
        numbers, names = race.drivers["driver_number"], race.drivers["code"]
        codes = {int(n): str(c) for n, c in zip(numbers, names, strict=True)}
        laps = annotate(race)
        total = int(race.races["laps_completed"].iloc[0])
        wet = laps["compound"].isin(["INTERMEDIATE", "WET"]).groupby(laps["lap"]).mean() > 0.5
        earlier = self._earlier(entry)
        same_cars = [r for r in earlier if regime(r.season) == regime(entry.season)]
        blocked = None
        if entry.quality == "unusable":
            blocked = "Too much data is missing for this race."
        elif entry.wet:
            blocked = "Rain is not simulated, and this race used wet tyres."
        elif sum(not r.wet for r in same_cars) < 2:
            blocked = "It needs two earlier dry races with the same generation of cars."
        return RaceDetail(
            summary=self._summary(entry, self.tracks.stored()),
            laps=total,
            drivers=_drivers(race),
            stints=_stints(race, laps, codes),
            stops=_stops(race, laps, codes),
            periods=[
                Period(status=p["status"], lap_start=p["lap_start"], lap_end=p["lap_end"])
                for p in race.track_status.to_dict("records")
            ],
            wet_laps=[int(lap) for lap in wet.index[wet]],
            conditions=_conditions(race),
            checks=[
                QualityCheck(name=c.name, level=c.level, detail=c.detail)
                for c in self.store.quality(race_id).checks
            ],
            positions=_positions(laps, codes, total),
            history=len(earlier),
            engine_blocked=blocked,
            models_ready=self.ready(race_id),
        )

    def tyres(self, race_id: str) -> TyresView:
        setup, _, _ = self.setup(race_id)
        model, race = setup.models.laptime, self.race(race_id)
        draws = model.draws(setup.circuit, setup.season, CURVE_DRAWS, np.random.default_rng(0))
        theta, _ = model.predict(setup.circuit, setup.season)
        points = _observed_wear(race, setup, theta)
        curves = []
        for compound in DRY_COMPOUNDS:
            own = points[points["compound"] == compound]
            longest = int(max(own["age"].max() if len(own) else 0, model.max_age.get(compound, 25)))
            wear = draws.wear(compound, longest)
            low, middle, high = np.percentile(wear, [10, 50, 90], axis=0)
            shown = own.sample(min(len(own), MAX_LAP_POINTS), random_state=0)
            curves.append(
                TyreCurve(
                    compound=compound,  # type: ignore[arg-type]
                    curve=[
                        CurvePoint(age=a, low=float(x), middle=float(m), high=float(h))
                        for a, (x, m, h) in enumerate(zip(low, middle, high, strict=True))
                    ],
                    laps=[
                        LapPoint(age=int(p["age"]), loss=round(float(p["wear"]), 3))
                        for p in shown.to_dict("records")
                    ],
                    offset_s=float(draws.get(f"offset_{compound}").mean()),
                    wear_s=float(draws.get(f"slope_{compound}").mean()),
                    oldest_seen=model.max_age.get(compound, 0.0),
                )
            )
        loss, ratio = setup.models.pitloss.base(setup.circuit)[0], setup.models.pitloss.ratio
        neutral = setup.models.neutralisation
        return TyresView(
            curves=curves,
            earlier_races=len(model.races),
            earlier_here=sum(r.circuit == setup.circuit for r in model.races),
            pit_loss_s=loss,
            pit_loss_sc_s=loss * ratio["sc"][0] if "sc" in ratio else None,
            pit_loss_vsc_s=loss * ratio["vsc"][0] if "vsc" in ratio else None,
            chance_sc=neutral.probability("sc", setup.circuit, setup.laps),
            chance_vsc=neutral.probability("vsc", setup.circuit, setup.laps),
            chance_red=neutral.probability("red", setup.circuit, setup.laps),
        )

    def timing(self, race_id: str) -> TimingView:
        self.entry(race_id)
        return _timing(self.race(race_id))

    # Simulations

    def compare(self, race_id: str, request: CompareRequest) -> CompareResponse:
        setup, _, field = self.setup(race_id)
        outcomes = []
        for run in request.runs:
            own, car = _apply(setup, run.scenario, run.driver)
            check_legal(run.strategy, own.rules, own.laps)
            plans = [*field[:car], run.strategy, *field[car + 1 :]]
            result = Simulator(own).run(plans, run.simulations)
            outcomes.append(_outcome(summarise(result, car, own.rules)))
        return CompareResponse(outcomes=outcomes)

    def optimize(self, race_id: str, request: OptimizeRequest, report: Report) -> AdviceView:
        self.prepare(race_id, lambda p, m: report(p * 0.4, m))
        setup, _, _ = self.setup(race_id)
        own, car = _apply(setup, request.scenario, request.driver)
        goal = Objective(request.objective, request.risk)
        usual = own.with_changes(events=())
        report(0.4, "Trying strategies")
        share = 0.35 if own.events else 0.55
        advice = advise(
            usual,
            car,
            objective=goal,
            start=request.scenario.start,
            progress=lambda p: report(0.4 + share * p, "Trying strategies"),
        )
        if not own.events:
            return _advice(own, car, advice.ranking, advice.windows, advice.reasons)
        report(0.75, "Reacting to the event")
        answer = react(own, car, advice.plan, advice.field, objective=goal)
        view = _advice(own, car, answer.ranking, (), ())
        # The rules are spent once the event is over: the stops are what the car really does.
        chosen = answer.plan.model_copy(update={"rules": ()})
        lap = min(e.start_lap for e in own.events)
        due = [s.lap for s in chosen.stops if s.lap >= lap]
        words = f"box on lap {due[0]}" if due else "no more stops"
        return view.model_copy(
            update={
                "plan": _plan(chosen),
                "outcome": _outcome(answer.outcome),
                "before": _plan(advice.plan),
                "reasons": [f"From lap {lap} on: {words}.", *_verdict(answer.ranking)],
            }
        )

    def field(self, race_id: str, report: Report) -> FieldAdvice:
        """A recommendation for every car. Fewer plans per car than a full search."""
        self.prepare(race_id, lambda p, m: report(p * 0.3, m))
        kept = self._model_file(race_id).with_suffix(".field.json")
        if kept.exists():
            return FieldAdvice.model_validate_json(kept.read_text())
        setup, costs, field = self.setup(race_id)
        simulator, options = Simulator(setup), candidates(setup, costs)[:9]
        views = []
        for car, entry in enumerate(setup.cars):
            report(0.3 + 0.7 * car / len(setup.cars), f"Strategy for {entry.code}")
            ranking = rank_strategies(simulator, car, options, field)
            views.append(_advice(setup, car, ranking, (), _verdict(ranking)))
        found = FieldAdvice(drivers=views)
        kept.write_text(found.model_dump_json())
        return found

    def call(self, race_id: str, request: CallRequest) -> CallView:
        setup, _, _ = self.setup(race_id)
        car = _car(setup, request.driver)
        race = self.race(race_id)
        answer = live_call(race, setup, car, request.lap)
        plan = answer.ranking.best.strategy
        stops = race.pit_stops[race.pit_stops["kind"] == "stop"]
        number = setup.cars[car].number
        mine = (stops["driver_number"] == number) & (stops["lap"] == request.lap)
        return CallView(
            lap=request.lap,
            call=answer.call,  # type: ignore[arg-type]
            next_stop=answer.next_stop,
            next_compound=plan.stops[0].compound if plan.stops else None,
            too_close=answer.ranking.too_close,
            reasons=list(answer.reasons),
            team_stopped=bool(mine.any()),
        )

    def undercut(self, race_id: str, request: UndercutRequest) -> UndercutView:
        """Two cars alone: the one behind stops a lap before the one ahead."""
        setup, _, _ = self.setup(race_id)
        last = setup.laps - UNDERCUT_SETTLE - 2
        if request.lap > last:
            raise ApiError(
                422, "There are too few laps left for an undercut.", f"Choose a lap up to {last}."
            )
        ahead, behind = setup.cars[0], setup.cars[1]
        points = []
        for lap in range(request.lap, min(request.lap + UNDERCUT_LAPS, last) + 1):
            waited = lap - request.lap
            duel = setup.with_changes(
                laps=lap + 1 + UNDERCUT_SETTLE,
                cars=(
                    _duel_car(ahead, 1, 0.0),
                    _duel_car(behind, 2, -request.pace_advantage_s),
                ),
                events=(),
                random_neutralisations=False,
            )
            state = RaceState(
                next_lap=lap,
                gap=np.array([0.0, request.gap_s]),
                compound=np.array(
                    [
                        COMPOUND_INDEX[request.ahead_compound],
                        COMPOUND_INDEX[request.behind_compound],
                    ]
                ),
                age=np.array([request.ahead_age + waited, request.behind_age + waited]),
                running=np.ones(2, dtype=bool),
            )
            simulator = Simulator(duel, 0, state)

            def share(first: int, second: int, simulator: Simulator = simulator) -> float:
                plans = [
                    _one_stop(request.ahead_compound, second, request.new_compound),
                    _one_stop(request.behind_compound, first, request.new_compound),
                ]
                result = simulator.run(plans, 2 * BLOCK)
                return float((result.position[1] == 1).mean())

            points.append(
                UndercutPoint(
                    lap=lap, chance=share(lap, lap + 1), chance_together=share(lap + 1, lap + 1)
                )
            )
        return UndercutView(points=points)


def _duel_car(car: Car, grid: int, pace: float) -> Car:
    return replace(car, grid=grid, pace=pace, team=f"duel-{grid}")


def _one_stop(start: str, lap: int, new: str) -> Strategy:
    return Strategy.model_validate({"start": start, "stops": ({"lap": lap, "compound": new},)})


def _car(setup: RaceSetup, code: str) -> int:
    try:
        return setup.index(code)
    except ValueError as error:
        raise ApiError(
            404, f"No driver {code.upper()} started this race.", "Pick a driver from the race."
        ) from error


def _apply(setup: RaceSetup, scenario: Scenario, driver: str) -> tuple[RaceSetup, int]:
    """The setup with a scenario for one driver, and the driver's index in it."""
    car = _car(setup, driver)
    number = setup.cars[car].number
    for event in scenario.events:
        if event.lap >= setup.laps:
            raise ApiError(
                422, f"Lap {event.lap} is past the end of the race.",
                f"Choose a lap up to {setup.laps - 1}.",
            )  # fmt: skip
    if scenario.grid is not None and scenario.grid != setup.cars[car].grid:
        if scenario.grid > len(setup.cars):
            raise ApiError(
                422, f"There is no grid slot {scenario.grid}.",
                f"Choose a slot from 1 to {len(setup.cars)}.",
            )  # fmt: skip
        setup = setup.with_grid_slot(car, scenario.grid)
        car = scenario.grid - 1
    return (
        setup.with_changes(
            events=tuple(Event(e.kind, e.lap, e.laps) for e in scenario.events),
            wear_factor=scenario.wear,
            time_penalties={number: scenario.penalty_s},
            slow_first_stop={number: scenario.slow_stop_s},
        ),
        car,
    )


def _measured(e: Estimate) -> Measured:
    return Measured(value=e.value, se=0.0 if np.isnan(e.se) else e.se)


def _outcome(o: Outcome) -> OutcomeView:
    return OutcomeView(
        simulations=o.simulations,
        positions=[round(p, 5) for p in o.positions],
        position=_measured(o.position),
        position_p10=o.position_p10,
        position_p50=o.position_p50,
        position_p90=o.position_p90,
        points=_measured(o.points),
        win=_measured(o.win),
        podium=_measured(o.podium),
        in_points=_measured(o.in_points),
        retired=o.retired,
    )


def _plan(strategy: Strategy) -> PlanView:
    return PlanView(label=strategy.label(), strategy=strategy)


def _verdict(ranking: Ranking) -> list[str]:
    if ranking.too_close:
        close = [r.strategy.label() for r in ranking.ranked[1:] if r.tied]
        return [f"Too close to call against {', '.join(close)}."]
    if len(ranking.ranked) > 1:
        second: Ranked = ranking.ranked[1]
        return [f"Better than {second.strategy.label()} by {second.behind:.2f}."]
    return []


def _advice(
    setup: RaceSetup,
    car: int,
    ranking: Ranking,
    windows: Sequence[PitWindow],
    reasons: Sequence[str],
) -> AdviceView:
    return AdviceView(
        driver=setup.cars[car].code,
        plan=_plan(ranking.best.strategy),
        outcome=_outcome(ranking.best.outcome),
        too_close=ranking.too_close,
        windows=[Window(stop=w.stop, laps=list(w.laps), best_lap=w.best_lap) for w in windows],
        reasons=list(reasons),
        ranked=[
            RankedPlan(
                plan=_plan(r.strategy),
                behind=r.behind,
                behind_se=r.behind_se,
                too_close=r.tied and r is not ranking.best,
            )
            for r in ranking.ranked
        ],
    )


def _shown(entry: StoredRace) -> bool:
    return not entry.race_id.startswith("synthetic-history")


def _summary(entry: StoredRace, has_track: bool) -> RaceSummary:
    known = circuits().get(entry.circuit)
    return RaceSummary(
        race_id=entry.race_id,
        season=entry.season,
        round=entry.round,
        name=entry.name,
        circuit=entry.circuit,
        circuit_name=known.name if known else "Synthetic Ring",
        quality=entry.quality,  # type: ignore[arg-type]
        is_synthetic=entry.is_synthetic,
        start_time=entry.start_time.astimezone(UTC),
        has_track=has_track,
    )


def _number(value: object) -> float | None:
    return None if pd.isna(value) else float(value)  # type: ignore[arg-type]


def _drivers(race: RaceTables) -> list[Driver]:
    season, synthetic = race.races[["season", "is_synthetic"]].iloc[0]
    rows = race.drivers.merge(race.results.drop(columns=["race_id", "source"]), on="driver_number")
    rows["order"] = rows["position"].astype("float64").fillna(100.0) - rows["laps"] / 1000.0
    return [
        Driver(
            number=r["driver_number"],
            code=r["code"],
            name=r["full_name"],
            team=r["team"],
            team_colour=None if pd.isna(r["team_colour"]) else str(r["team_colour"]).upper(),
            # An invented race never borrows the face of a real person.
            photo="" if synthetic else slug(r["full_name"]),
            car_photo="" if synthetic else f"{season}-{slug(r['team'])}",
            grid=None if pd.isna(r["grid"]) else int(r["grid"]),
            finish=None if pd.isna(r["position"]) else int(r["position"]),
            status=r["status"],
            laps=r["laps"],
            points=r["points"],
        )
        for r in rows.sort_values("order").to_dict("records")
    ]


def _stints(race: RaceTables, laps: pd.DataFrame, codes: dict[int, str]) -> list[Stint]:
    clean = laps[
        (laps["track_status"] == "green")
        & ~laps["is_in_lap"].astype(bool)
        & ~laps["is_out_lap"].astype(bool)
        & (laps["lap"] > 1)
    ].dropna(subset=["lap_time_s"])
    grouped = dict(iter(clean.groupby(["driver_number", "stint"])))
    found = []
    for s in race.stints.to_dict("records"):
        own = grouped.get((s["driver_number"], s["stint"]))
        pace = loss = None
        if own is not None and len(own) >= 3:
            pace = round(float(own["lap_time_s"].median()), 3)
        if own is not None and len(own) >= 5:
            loss = round(float(np.polyfit(own["lap"], own["lap_time_s"], 1)[0]), 3)
        found.append(
            Stint(
                driver=codes[s["driver_number"]],
                stint=s["stint"],
                lap_start=s["lap_start"],
                lap_end=s["lap_end"],
                compound=s["compound"],
                age_at_start=s["tyre_age_at_start"],
                pace_s=pace,
                loss_per_lap_s=loss,
            )
        )
    return found


def _stops(race: RaceTables, laps: pd.DataFrame, codes: dict[int, str]) -> list[Stop]:
    place = laps.dropna(subset=["position"]).set_index(["driver_number", "lap"])["position"]
    known = {k: int(v) for k, v in place.to_dict().items()}
    found = []
    for s in race.pit_stops[race.pit_stops["kind"] == "stop"].to_dict("records"):
        number, lap = s["driver_number"], s["lap"]
        before, after = known.get((number, lap - 1)), known.get((number, lap + 1))
        found.append(
            Stop(
                driver=codes[number],
                lap=lap,
                lane_s=_number(s["lane_time_s"]),
                stationary_s=_number(s["stationary_time_s"]),
                places_lost=after - before if before is not None and after is not None else None,
                status=s["track_status"],
            )
        )
    return found


def _conditions(race: RaceTables) -> Conditions:
    w = race.weather
    return Conditions(
        air_c=_number(w["air_temp_c"].median()),
        track_c=_number(w["track_temp_c"].median()),
        track_min_c=_number(w["track_temp_c"].min()),
        track_max_c=_number(w["track_temp_c"].max()),
        rain=bool(w["is_raining"].fillna(False).any()),
    )


def _timing(race: RaceTables) -> TimingView:
    numbers, names = race.drivers["driver_number"], race.drivers["code"]
    codes = {int(n): str(c) for n, c in zip(numbers, names, strict=True)}
    laps = race.laps.sort_values(["driver_number", "lap"])
    zero = laps["start_time"].min()

    def seconds(time: pd.Timestamp) -> float:
        return round(float((time - zero).total_seconds()), 3)

    cars = []
    for number, own in laps.groupby("driver_number"):
        last = own.iloc[-1]
        starts = own.set_index("lap")["start_time"].reindex(range(1, int(last["lap"]) + 1))
        marks = (starts - zero).dt.total_seconds()
        if not pd.isna(last["start_time"]) and not pd.isna(last["lap_time_s"]):
            marks.loc[int(last["lap"]) + 1] = marks.iloc[-1] + float(last["lap_time_s"])
        # The race starts for everybody at once, also for a car in the pit lane.
        marks = marks.where(marks.index != 1, marks.fillna(0.0))
        # A few laps have no start time. Between two known ones the car is assumed to be steady.
        known = marks.interpolate(limit_area="inside").dropna().cummax()
        if len(known) > 1 and known.index[0] == 1:
            cars.append(CarTiming(driver=codes[int(str(number))], marks=known.round(3).tolist()))
    pits = [
        TimedStop(
            driver=codes[int(r["driver_number"])],
            lap=int(r["lap"]),
            enters_s=round(seconds(r["time"]) - float(r["lane_time_s"]), 3),
            leaves_s=seconds(r["time"]),
        )
        for r in race.pit_stops.to_dict("records")
        if not pd.isna(r["time"])
        and not pd.isna(r["lane_time_s"])
        and float(r["lane_time_s"]) < LONGEST_LANE_S
        and int(r["driver_number"]) in codes
    ]
    periods = [
        TimedPeriod(
            status=p["status"], starts_s=seconds(p["start_time"]), ends_s=seconds(p["end_time"])
        )
        for p in race.track_status.to_dict("records")
        if not pd.isna(p["start_time"]) and not pd.isna(p["end_time"])
    ]
    return TimingView(
        duration_s=max((c.marks[-1] for c in cars if c.marks), default=0.0),
        cars=cars,
        pits=pits,
        periods=periods,
    )


def _positions(
    laps: pd.DataFrame, codes: dict[int, str], total: int
) -> dict[str, list[int | None]]:
    found: dict[str, list[int | None]] = {code: [None] * total for code in codes.values()}
    for r in laps[["driver_number", "lap", "position"]].dropna().to_dict("records"):
        if r["lap"] <= total:
            found[codes[r["driver_number"]]][int(r["lap"]) - 1] = int(r["position"])
    return found


def _observed_wear(race: RaceTables, setup: RaceSetup, theta: np.ndarray) -> pd.DataFrame:
    """The race's own laps without pace, fuel, compound offset and traffic: wear plus noise."""
    model = setup.models.laptime
    # Hindsight on purpose: these laps are shown next to the prediction, never fitted.
    shown = TrainingView((race,), setup.models.cutoff, None, hindsight=True)
    laps = clean_laps(shown).laps
    if laps.empty:
        return laps.assign(wear=[])
    x = design(laps, model.form)
    rest = laps["lap_time_s"] - x @ theta
    pace = rest.groupby(laps["driver_number"]).transform("mean")
    wear = [i for i, n in enumerate(model.names) if n.startswith(("slope", "extra"))]
    return laps.assign(wear=rest - pace + x[:, wear] @ theta[wear])
