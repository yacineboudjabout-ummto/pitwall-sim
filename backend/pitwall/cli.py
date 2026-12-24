"""Command line interface."""

import errno
import socket
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from pitwall import logs
from pitwall.config import data_dir
from pitwall.data.errors import DataError
from pitwall.data.service import DataService
from pitwall.data.store import RaceStore

if TYPE_CHECKING:
    from pitwall.data.schema import RaceTables
    from pitwall.sim.outcome import Outcome
    from pitwall.sim.setup import Event, RaceSetup

app = typer.Typer(
    no_args_is_help=True,
    help="F1 race strategy simulator. Unofficial project, not associated with Formula 1, "
    "the FIA or any team.",
)
data = typer.Typer(no_args_is_help=True, help="Fetch and inspect race data.")
app.add_typer(data, name="data")
media = typer.Typer(no_args_is_help=True, help="Fetch what the dashboard shows beside the data.")
app.add_typer(media, name="media")


@app.callback()
def main(
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Log every request.")] = False,
    log_json: Annotated[bool, typer.Option(help="Write logs as JSON.")] = False,
) -> None:
    logs.configure("INFO" if verbose else "WARNING", as_json=log_json)


@contextmanager
def _friendly_errors() -> Iterator[None]:
    try:
        yield
    except DataError as error:
        typer.secho(error.message, fg="red", err=True)
        typer.echo(error.hint, err=True)
        raise typer.Exit(1) from error


@data.command()
def fetch(
    season: Annotated[int, typer.Argument(help="Season, 2023 or later.")],
    circuit: Annotated[
        str | None, typer.Argument(help="Circuit, such as yas-marina. Omit for the whole season.")
    ] = None,
    refresh: Annotated[
        bool, typer.Option(help="Rebuild stored races and retry unfilled gaps.")
    ] = False,
) -> None:
    """Download races from OpenF1. No login needed. Each race is downloaded once."""
    counts: Counter[str] = Counter()
    with _friendly_errors():
        service = DataService.default(data_dir())
        for outcome in service.fetch(season, circuit, refresh=refresh):
            counts[outcome.quality] += 1
            typer.echo(f"{outcome.race_id:<20} {outcome.quality:<9} {outcome.detail}")
    typer.echo(", ".join(f"{n} {quality}" for quality, n in sorted(counts.items())))
    if counts["error"]:
        raise typer.Exit(1)


@media.command("fetch")
def fetch_media(
    race: Annotated[
        list[str] | None,
        typer.Argument(
            help="Only the circuits of these races, such as 2025-monza. Omit for everything."
        ),
    ] = None,
) -> None:
    """Download photographs and circuit shapes for the dashboard. Each one is downloaded once."""
    from pitwall.media.photos import fetch_photos
    from pitwall.media.tracks import fetch_tracks

    counts: Counter[str] = Counter()
    with _friendly_errors():
        if not race:
            for photo, result in fetch_photos(data_dir()):
                counts["photos stored" if result == "stored" else "photos left out"] += 1
                typer.echo(f"{photo.shows:<40} {result}")
        for race_id, result in fetch_tracks(data_dir(), race or None):
            counts["circuits stored" if result == "stored" else "circuits without a shape"] += 1
            typer.echo(f"{race_id:<40} {result}")
    typer.echo(", ".join(f"{n} {what}" for what, n in counts.items()) or "Nothing new to fetch.")


@data.command("list")
def list_races(
    season: Annotated[int | None, typer.Argument(help="Only this season.")] = None,
) -> None:
    """List stored races with their data quality."""
    races = RaceStore(data_dir()).list(season)
    if not races:
        typer.echo("No races stored. Try `pitwall data fetch 2024 yas-marina`.")
        return
    for race in races:
        label = "SYNTHETIC " if race.is_synthetic else ""
        typer.echo(f"{race.race_id:<20} {race.quality:<9} {race.sources:<16} {label}{race.name}")


@data.command()
def quality(
    race_id: Annotated[str, typer.Argument(help="Race id, such as 2024-yas-marina.")],
) -> None:
    """Show the data-quality report of a stored race."""
    with _friendly_errors():
        report = RaceStore(data_dir()).quality(race_id)
    typer.echo(f"{report.race_id}: {report.status}")
    for check in report.checks:
        typer.echo(f"  {check.level:<9} {check.name:<17} {check.detail}")


@app.command()
def fit(
    race_id: Annotated[str, typer.Argument(help="Race to prepare for, such as 2025-monza.")],
    pool_regimes: Annotated[
        bool, typer.Option(help="Also use tyre data from older generations of cars.")
    ] = False,
) -> None:
    """Fit the models on the races before this one, and show what they learned."""
    # Imported here so the data commands start quickly.
    import numpy as np

    from pitwall.models.clean import practice_wear
    from pitwall.models.fitted import NotEnoughDataError, fit_all
    from pitwall.models.view import TrainingView

    with _friendly_errors():
        store = RaceStore(data_dir())
        race = store.load(race_id)
        target = race.races.iloc[0]
        view = TrainingView.before(store, race_id)
    circuit, season = str(target["circuit"]), int(target["season"])
    length = int(target["laps_completed"])
    try:
        models = fit_all(view, season, pool_regimes=pool_regimes)
    except (NotEnoughDataError, ValueError) as error:
        typer.secho(str(error), fg="red", err=True)
        raise typer.Exit(1) from error

    typer.echo(f"{target['name']} {season}: {len(models.race_ids)} earlier races, none later")
    used = sum(r.circuit == circuit for r in models.laptime.races)
    typer.echo(f"tyre model: {len(models.laptime.races)} dry races, {used} of them here")
    mean, cov = models.laptime.predict(circuit, season, practice_wear=practice_wear(race))
    typer.echo("lap time, seconds (80% interval)")
    for i, name in enumerate(models.laptime.names):
        half = 1.2816 * float(np.sqrt(cov[i, i]))
        typer.echo(f"  {name:<13} {mean[i]:+.3f}  ({mean[i] - half:+.3f} to {mean[i] + half:+.3f})")
    loss, sd = models.pitloss.base(circuit)
    typer.echo(f"pit stop: {loss:.1f} s under green (sd {sd:.1f})")
    for status, (ratio, _) in models.pitloss.ratio.items():
        if status != "green":
            typer.echo(f"  under {status.upper()}: {ratio:.0%} of that")
    share = models.pitloss.slow_share
    typer.echo(
        f"  slow stops: {share:.0%}, {models.pitloss.slow_excess_mean:.1f} s longer on average"
    )
    for kind in ("sc", "vsc", "red"):
        chance = models.neutralisation.probability(kind, circuit, length)
        typer.echo(f"chance of {kind.upper()}: {chance:.0%}")
    difficulty = models.overtaking.circuits.get(circuit, 0.0)
    typer.echo(f"overtaking: {difficulty:+.2f} log-odds against an average circuit")


RaceArgument = Annotated[str, typer.Argument(help="Race, such as 2025-monza.")]
DriverArgument = Annotated[str, typer.Argument(help="Driver code, such as NOR.")]
ObjectiveOption = Annotated[str, typer.Option(help="time, position, points or podium.")]
RiskOption = Annotated[float, typer.Option(help="0 for the average race, 1 for the worst fifth.")]
SeedOption = Annotated[int, typer.Option(help="Same seed, same result.")]
EventOption = Annotated[
    list[str] | None,
    typer.Option("--event", help="Neutralisation as kind:lap:length, such as sc:24:4."),
]


@contextmanager
def _clear_errors() -> Iterator[None]:
    """Show wrong input as one line instead of a traceback."""
    from pitwall.models.fitted import NotEnoughDataError

    with _friendly_errors():
        try:
            yield
        except (NotEnoughDataError, ValueError) as error:
            typer.secho(str(error), fg="red", err=True)
            raise typer.Exit(1) from error


def _prepare(race_id: str, events: list[str] | None) -> "tuple[RaceTables, RaceSetup]":
    from pitwall.models.fitted import fit_all
    from pitwall.models.view import TrainingView
    from pitwall.sim.setup import setup_from_race

    store = RaceStore(data_dir())
    race = store.load(race_id)
    models = fit_all(TrainingView.before(store, race_id), int(race.races["season"].iloc[0]))
    setup = setup_from_race(race, models)
    return race, setup.with_changes(events=tuple(_event(e) for e in events or []))


def _event(text: str) -> "Event":
    from pitwall.sim.setup import Event

    kind, _, rest = text.lower().partition(":")
    lap, _, length = rest.partition(":")
    if kind not in ("sc", "vsc", "red") or not lap.isdigit() or not (length or "1").isdigit():
        raise ValueError(f'Cannot read the event "{text}". Write it like sc:24:4 or red:30.')
    return Event(kind, int(lap), int(length or 1))  # type: ignore[arg-type]


def _show_outcome(outcome: "Outcome") -> None:
    typer.echo(
        f"  position {outcome.position.value:.2f} ± {outcome.position.se:.2f}"
        f"  (80% of races: P{outcome.position_p10} to P{outcome.position_p90})"
    )
    typer.echo(
        f"  points {outcome.points.value:.2f}, win {outcome.win.value:.1%}, "
        f"podium {outcome.podium.value:.1%}, points finish {outcome.in_points.value:.1%}, "
        f"retired {outcome.retired:.1%}"
    )


@app.command()
def simulate(
    race_id: RaceArgument,
    driver: DriverArgument,
    plan: Annotated[str, typer.Option(help='Plan such as "M 25 H".')],
    simulations: Annotated[int, typer.Option(min=1000, max=100_000)] = 10_000,
    event: EventOption = None,
    seed: SeedOption = 0,
) -> None:
    """Simulate a race for one driver's plan. Rivals drive sensible plans of their own."""
    with _clear_errors():
        from pitwall.optimize.candidates import field_plans
        from pitwall.optimize.dynamic import clean_air_costs
        from pitwall.sim.engine import Simulator
        from pitwall.sim.outcome import summarise
        from pitwall.sim.strategy import check_legal, parse_plan

        _, setup = _prepare(race_id, event)
        car, own = setup.index(driver), parse_plan(plan)
        check_legal(own, setup.rules, setup.laps)
        field = field_plans(setup, clean_air_costs(setup, seed))
        field[car] = own
        result = Simulator(setup, seed).run(field, simulations)
        typer.echo(f"{driver.upper()} from P{setup.cars[car].grid}, {own.label()}")
        _show_outcome(summarise(result, car, setup.rules))


@app.command()
def optimize(
    race_id: RaceArgument,
    driver: DriverArgument,
    objective: ObjectiveOption = "position",
    risk: RiskOption = 0.0,
    event: EventOption = None,
    seed: SeedOption = 0,
) -> None:
    """Recommend a plan before the race, with pit windows and reasons."""
    with _clear_errors():
        from pitwall.optimize.advise import advise
        from pitwall.optimize.ranking import Objective

        _, setup = _prepare(race_id, event)
        car = setup.index(driver)
        goal = Objective(objective, risk)  # type: ignore[arg-type]
        advice = advise(setup, car, objective=goal, seed=seed)
        typer.echo(f"{driver.upper()} from P{setup.cars[car].grid}: {advice.plan.label()}")
        _show_outcome(advice.ranking.best.outcome)
        for window in advice.windows:
            laps = f"{window.laps[0]} to {window.laps[-1]}"
            typer.echo(f"  stop {window.stop}: laps {laps}, best {window.best_lap}")
        for reason in advice.reasons:
            typer.echo(f"  - {reason}")
        typer.echo("compared plans")
        for r in advice.ranking.ranked:
            note = "  too close to call" if r.tied and r.behind > 0 else ""
            typer.echo(f"  {r.strategy.label():<34} +{r.behind:.2f} ± {r.behind_se:.2f}{note}")


@app.command()
def whatif(
    race_id: RaceArgument,
    driver: DriverArgument,
    event: EventOption = None,
    wear: Annotated[float, typer.Option(min=0.0, max=5.0, help="Tyre wear, 1 is normal.")] = 1.0,
    penalty: Annotated[float, typer.Option(min=0.0, max=60.0, help="Time penalty, s.")] = 0.0,
    slow_stop: Annotated[float, typer.Option(min=0.0, max=60.0, help="Delay, s.")] = 0.0,
    objective: ObjectiveOption = "position",
    risk: RiskOption = 0.0,
    seed: SeedOption = 0,
) -> None:
    """Change the race and see how the recommendation moves."""
    with _clear_errors():
        from pitwall.optimize.advise import advise, react
        from pitwall.optimize.ranking import Objective

        if not event and (wear, penalty, slow_stop) == (1.0, 0.0, 0.0):
            raise ValueError("Change something, for example --event sc:24:4 or --wear 1.3.")
        _, changed = _prepare(race_id, event)
        usual = changed.with_changes(events=())
        car = usual.index(driver)
        number = usual.cars[car].number
        changed = changed.with_changes(
            wear_factor=wear,
            time_penalties={number: penalty},
            slow_first_stop={number: slow_stop},
        )
        goal = Objective(objective, risk)  # type: ignore[arg-type]
        before = advise(usual, car, objective=goal, seed=seed)
        typer.echo(f"as expected: {before.plan.label()}")
        _show_outcome(before.ranking.best.outcome)
        if event:
            # The plan is already being driven when the event comes.
            answer = react(changed, car, before.plan, before.field, objective=goal, seed=seed)
            ranking, outcome = answer.ranking, answer.outcome
        else:
            ranking = advise(changed, car, objective=goal, seed=seed).ranking
            outcome = ranking.best.outcome
        close = ", too close to call" if ranking.too_close else ""
        # After an event the rules are spent: the stops are what the car really does.
        chosen = ranking.best.strategy
        shown = chosen.model_copy(update={"rules": ()}) if event else chosen
        typer.echo(f"what if: {shown.label()}{close}")
        _show_outcome(outcome)


@app.command()
def call(
    race_id: RaceArgument,
    driver: DriverArgument,
    lap: Annotated[int, typer.Argument(help="Lap that is about to start.")],
    objective: ObjectiveOption = "position",
    risk: RiskOption = 0.0,
    seed: SeedOption = 0,
) -> None:
    """Box now or stay out? Uses only what was known when the lap began."""
    with _clear_errors():
        from pitwall.optimize.live import live_call
        from pitwall.optimize.ranking import Objective

        race, setup = _prepare(race_id, None)
        goal = Objective(objective, risk)  # type: ignore[arg-type]
        answer = live_call(race, setup, setup.index(driver), lap, goal, seed)
        typer.echo(
            f"{driver.upper()}, lap {lap}: {answer.call} ({answer.ranking.best.strategy.label()})"
        )
        for reason in answer.reasons:
            typer.echo(f"  - {reason}")


@app.command()
def backtest(
    season: Annotated[
        list[int] | None, typer.Option(help="Season to test. Repeat for more. Default: all.")
    ] = None,
    workers: Annotated[int | None, typer.Option(min=1, help="Races at a time.")] = None,
    refresh: Annotated[bool, typer.Option(help="Recompute races already tested.")] = False,
) -> None:
    """Predict every eligible race from earlier ones only, and rewrite docs/VALIDATION.md."""
    with _clear_errors():
        from pitwall.validate.report import load_results, write_report
        from pitwall.validate.runner import plan_backtest, run_backtest

        folder = data_dir() / "backtest"
        seasons = season or [2024, 2025, 2026]
        store = RaceStore(data_dir())
        steps = run_backtest(store, folder, seasons, workers=workers, refresh=refresh)
        for done, total, race_id in steps:
            typer.echo(f"{done:>3}/{total} {race_id}")
        report = Path("docs/VALIDATION.md")
        if not report.parent.is_dir():
            typer.echo("No docs folder here, so no report was written.")
            return
        _, excluded, _ = plan_backtest(store, seasons)
        write_report(load_results(folder), excluded, report)
        typer.echo(f"wrote {report}")


def _dashboard() -> Path | None:
    """The built dashboard: inside the installed package, or in a source checkout."""
    here = Path(__file__).parent
    for folder in (here / "_dashboard", here.parents[1] / "frontend" / "out"):
        if (folder / "index.html").exists():
            return folder
    return None


def _port_is_free(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as probe:
        # As uvicorn does, so that a server stopped a moment ago does not count.
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError as error:
            if error.errno == errno.EADDRINUSE:
                return False
            raise
    return True


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="0.0.0.0 to accept other computers.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(min=1, max=65535)] = 8000,
    demo: Annotated[bool, typer.Option(help="Add the synthetic demo race.")] = False,
) -> None:
    """Start the API and the dashboard."""
    import uvicorn

    from pitwall.api.app import create_app
    from pitwall.data.demo import build_demo

    if not _port_is_free(host, port):
        typer.echo(f"Port {port} is in use, maybe by another Pit-Wall: try http://localhost:{port}")
        typer.echo(f"Or choose another port, such as: pitwall serve --port {port % 65535 + 1}")
        raise typer.Exit(1)
    if demo:
        build_demo(RaceStore(data_dir()))
    dashboard = _dashboard()
    if dashboard is None:
        typer.echo("The dashboard is not built, so only the API is served.")
        typer.echo("Build it with: cd frontend && pnpm install && pnpm build")
    # 0.0.0.0 means every address, and is not one a browser can open.
    shown = "localhost" if host in ("0.0.0.0", "127.0.0.1") else host  # noqa: S104
    typer.echo(f"Pit-Wall on http://{shown}:{port}")
    uvicorn.run(create_app(data_dir(), dashboard), host=host, port=port, log_level="warning")


@app.command("demo")
def demo_command(port: Annotated[int, typer.Option(min=1, max=65535)] = 8000) -> None:
    """Start with a synthetic race. Needs no download and no account."""
    serve(host="127.0.0.1", port=port, demo=True)


if __name__ == "__main__":
    app()
