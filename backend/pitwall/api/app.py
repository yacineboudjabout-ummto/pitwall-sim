"""The FastAPI application: /api/v1, and the dashboard as static files."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

import structlog
from fastapi import APIRouter, FastAPI, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import pitwall
from pitwall.api.engine import Engine
from pitwall.api.errors import ApiError, as_problem
from pitwall.api.jobs import Jobs, Report
from pitwall.api.schemas import (
    AdviceView,
    BacktestCoverage,
    BacktestRow,
    BacktestView,
    CallRequest,
    CallView,
    CompareRequest,
    CompareResponse,
    FetchRequest,
    FieldAdvice,
    Health,
    JobView,
    Measured,
    MediaRequest,
    MediaView,
    OptimizeRequest,
    OutcomeView,
    Outline,
    Problem,
    RaceDetail,
    RaceSummary,
    SimulateRequest,
    TimingView,
    TrackView,
    TyresView,
    UndercutRequest,
    UndercutView,
)
from pitwall.data.errors import DataError
from pitwall.data.service import DataService
from pitwall.media.photos import fetch_photos
from pitwall.media.tracks import fetch_tracks
from pitwall.models.fitted import NotEnoughDataError
from pitwall.validate.metrics import Mean

log = structlog.get_logger(__name__)
PREFIX = "/api/v1"
SSE_INTERVAL_S = 0.25
MAX_BODY_BYTES = 64_000
PhotoName = Annotated[str, PathParam(pattern=r"^[a-z0-9-]{2,60}$")]
RaceId = Annotated[str, PathParam(pattern=r"^[a-z0-9-]{3,60}$")]
# Described here because the standard wording differs between versions of Python.
ERRORS: dict[int | str, dict[str, Any]] = {
    code: {"model": Problem, "description": text}
    for code, text in {
        404: "There is no such race, driver or job",
        409: "The models for this race are not ready yet",
        422: "A value is wrong, or there is not enough data",
        429: "Too many simulations are waiting",
        500: "The server failed",
    }.items()
}


def create_app(root: Path, dashboard: Path | None = None) -> FastAPI:
    engine, jobs = Engine(root), Jobs()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        jobs.close()

    app = FastAPI(
        title="Pit-Wall",
        version=pitwall.__version__,
        description="F1 race strategy simulator. Unofficial project, not associated with "
        "Formula 1, the FIA or any team.",
        docs_url=f"{PREFIX}/docs",
        openapi_url=f"{PREFIX}/openapi.json",
        lifespan=lifespan,
    )
    app.state.engine, app.state.jobs = engine, jobs
    _handle_errors(app)
    # Progress events are left alone by the middleware: they must arrive one by one.
    app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=6)
    app.include_router(_races(engine, jobs))
    app.include_router(_system(engine, jobs))
    if dashboard is not None and dashboard.is_dir():
        app.mount("/", StaticFiles(directory=dashboard, html=True), name="dashboard")
    return app


def _handle_errors(app: FastAPI) -> None:
    def answer(status: int, problem: Problem) -> JSONResponse:
        return JSONResponse(problem.model_dump(), status_code=status)

    @app.exception_handler(ApiError)
    async def api_error(_: Request, error: ApiError) -> JSONResponse:
        return answer(error.status, error.problem)

    @app.exception_handler(DataError)
    async def data_error(_: Request, error: DataError) -> JSONResponse:
        return answer(404, as_problem(error))

    @app.exception_handler(NotEnoughDataError)
    async def no_history(_: Request, error: NotEnoughDataError) -> JSONResponse:
        return answer(422, as_problem(error))

    @app.exception_handler(ValueError)
    async def bad_value(_: Request, error: ValueError) -> JSONResponse:
        return answer(422, as_problem(error))

    @app.exception_handler(RequestValidationError)
    async def bad_request(_: Request, error: RequestValidationError) -> JSONResponse:
        first = error.errors()[0]
        field = ".".join(str(p) for p in first["loc"] if p != "body")
        problem = Problem(
            error=f"{field or 'The request'}: {first['msg']}",
            next_step=f"Fix this value. The limits are listed in {PREFIX}/docs.",
        )
        return answer(422, problem)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, error: Exception) -> JSONResponse:
        return answer(500, as_problem(error))

    @app.middleware("http")
    async def limit_body(request: Request, call_next: Any) -> Any:
        if int(request.headers.get("content-length") or 0) > MAX_BODY_BYTES:
            return answer(413, Problem(error="The request is too large.", next_step="Send less."))
        return await call_next(request)


def _races(engine: Engine, jobs: Jobs) -> APIRouter:
    router = APIRouter(prefix=PREFIX, tags=["races"], responses=ERRORS)

    def start(kind: str, race_id: str, request: Any, work: Any) -> JobView:
        engine.entry(race_id)
        body = request.model_dump_json() if request is not None else ""
        return jobs.submit(f"{kind}:{race_id}:{engine.store.stamp()}:{body}", work).view()

    @router.get("/seasons")
    def seasons() -> list[int]:
        return sorted({r.season for r in engine.summaries()}, reverse=True)

    @router.get("/races")
    def races(season: int | None = None) -> list[RaceSummary]:
        return engine.summaries(season)

    @router.get("/races/{race_id}")
    def race(race_id: RaceId) -> RaceDetail:
        return engine.detail(race_id)

    @router.get("/races/{race_id}/track")
    def track(race_id: RaceId) -> TrackView:
        """The circuit in three dimensions."""
        return engine.track(race_id)

    @router.get("/races/{race_id}/timing")
    def timing(race_id: RaceId) -> TimingView:
        """When each car crossed the line, for the replay."""
        return engine.timing(race_id)

    @router.get("/outlines")
    def outlines() -> list[Outline]:
        """Every stored circuit from above, for small drawings."""
        return engine.outlines()

    @router.post("/races/{race_id}/prepare", status_code=202)
    def prepare(race_id: RaceId) -> JobView:
        return start("prepare", race_id, None, lambda report: engine.prepare(race_id, report))

    @router.get("/races/{race_id}/tyres")
    def tyres(race_id: RaceId) -> TyresView:
        return engine.tyres(race_id)

    @router.post("/races/{race_id}/simulate")
    def simulate(race_id: RaceId, request: SimulateRequest) -> OutcomeView:
        return engine.compare(race_id, CompareRequest(runs=[request])).outcomes[0]

    @router.post("/races/{race_id}/compare")
    def compare(race_id: RaceId, request: CompareRequest) -> CompareResponse:
        return engine.compare(race_id, request)

    @router.post("/races/{race_id}/optimize", status_code=202)
    def optimize(race_id: RaceId, request: OptimizeRequest) -> JobView:
        """Search a strategy. With events in the scenario, react to them instead."""

        def work(report: Report) -> AdviceView:
            return engine.optimize(race_id, request, report)

        return start("optimize", race_id, request, work)

    @router.post("/races/{race_id}/field", status_code=202)
    def field(race_id: RaceId) -> JobView:
        """A recommendation for every car."""
        return start("field", race_id, None, lambda report: engine.field(race_id, report))

    @router.post("/races/{race_id}/call")
    def call(race_id: RaceId, request: CallRequest) -> CallView:
        """Box now or stay out, from what was known when the lap began."""
        return engine.call(race_id, request)

    @router.post("/races/{race_id}/undercut")
    def undercut(race_id: RaceId, request: UndercutRequest) -> UndercutView:
        return engine.undercut(race_id, request)

    return router


def _system(engine: Engine, jobs: Jobs) -> APIRouter:
    router = APIRouter(prefix=PREFIX, tags=["system"], responses=ERRORS)

    @router.get("/health")
    def health() -> Health:
        stored = engine.store.list()
        return Health(
            status="ok",
            version=pitwall.__version__,
            stored_races=len(stored),
            real_races=sum(not r.is_synthetic for r in stored),
        )

    @router.post("/fetch", status_code=202)
    def fetch(request: FetchRequest) -> JobView:
        """Download races from OpenF1. Races already stored are skipped."""

        def work(report: Report) -> None:
            report(0.02, f"Asking OpenF1 for the {request.season} season")
            service = DataService.default(engine.root)
            total = len(service.select(request.season, request.circuit))
            failed = []
            for done, outcome in enumerate(service.fetch(request.season, request.circuit), start=1):
                report(0.05 + 0.95 * done / total, f"{done} of {total}: {outcome.name}")
                if outcome.quality == "error":
                    failed.append(outcome.name)
            engine.forget()
            if failed:
                raise ApiError(
                    502, f"{len(failed)} races could not be fetched.",
                    "The others are stored. Try again later for the rest.",
                )  # fmt: skip

        return jobs.submit(f"fetch:{request.model_dump_json()}", work).view()

    @router.get("/media")
    def media() -> MediaView:
        """The stored photographs, with author and licence."""
        return engine.media()

    @router.get("/media/{kind}/{name}.webp", response_class=FileResponse)
    def picture(kind: Literal["driver", "car", "circuit"], name: PhotoName) -> FileResponse:
        path = engine.photos.path(kind, name)
        if not path.is_file():
            raise ApiError(
                404, "This picture is not stored.", "Fetch it with `pitwall media fetch`."
            )
        return FileResponse(
            path,
            media_type="image/webp",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    @router.post("/media", status_code=202)
    def fetch_media(request: MediaRequest) -> JobView:
        """Download photographs or circuit shapes. What is stored is skipped."""

        def work(report: Report) -> None:
            report(0.02, "Looking for what is missing")
            total, missing = 1, 0

            def announce(count: int) -> None:
                nonlocal total
                total = max(count, 1)

            found = (
                ((p.shows, r) for p, r in fetch_photos(engine.root, announce=announce))
                if request.what == "photos"
                else fetch_tracks(engine.root, announce=announce)
            )
            for done, (name, result) in enumerate(found, start=1):
                missing += result != "stored"
                report(0.02 + 0.98 * done / total, f"{done} of {total}: {name}")
            if missing:
                raise ApiError(
                    502,
                    f"{missing} of {total} could not be stored.",
                    "The others are there, and the app works without the rest.",
                )

        stored = len(engine.tracks.stored()) + len(engine.media().photos)
        return jobs.submit(f"media:{request.what}:{engine.store.stamp()}:{stored}", work).view()

    @router.get("/jobs/{job_id}")
    def job(job_id: str) -> JobView:
        return jobs.get(job_id).view()

    @router.get("/jobs/{job_id}/result")
    def result(job_id: str) -> AdviceView | FieldAdvice | None:
        found = jobs.get(job_id)
        if found.problem is not None:
            raise ApiError(422, found.problem.error, found.problem.next_step)
        if found.state != "done":
            raise ApiError(409, "This job is still running.", "Wait for its last event.")
        return found.result  # type: ignore[return-value]

    @router.get("/jobs/{job_id}/events", response_class=StreamingResponse)
    async def events(job_id: str, request: Request) -> StreamingResponse:
        """Progress as Server-Sent Events. Each one holds a JobView."""
        found = jobs.get(job_id)

        async def stream() -> AsyncIterator[str]:
            last = ""
            while not await request.is_disconnected():
                now = found.view().model_dump_json()
                if now != last:
                    yield f"data: {now}\n\n"
                    last = now
                if found.state in ("done", "failed"):
                    return
                await asyncio.sleep(SSE_INTERVAL_S)

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"}
        )

    @router.get("/backtest")
    def backtest() -> BacktestView:
        return _backtest(engine.root / "backtest")

    return router


def _backtest(folder: Path) -> BacktestView:
    from pitwall.validate.report import GROUPS, load_results
    from pitwall.validate.summary import (
        RIVALS,
        coverage,
        strategy_gain,
        tested,
        verdict,
        wear_correlation,
    )

    results = tested(load_results(folder)) if folder.is_dir() else []
    if not results:
        published = Path(__file__).parent / "backtest.json"
        return BacktestView.model_validate(json.loads(published.read_text()))

    def view(m: Mean) -> Measured:
        return Measured(value=m.value, se=m.se)

    rows, covered = [], []
    for group, seasons in GROUPS.items():
        own = [r for r in results if r["season"] in seasons]
        if len(own) < 5:
            continue
        for rival, label in RIVALS.items():
            place, seconds = (strategy_gain(own, rival, u) for u in ("position", "time"))
            rows.append(
                BacktestRow(
                    group=group,
                    rival=label,
                    places=view(place),
                    places_verdict=verdict(place),
                    time_s=view(seconds),
                    time_verdict=verdict(seconds),
                )
            )
        value, se = wear_correlation(own)
        covered.append(
            BacktestCoverage(
                group=group,
                races=len(own),
                level_80=view(coverage(own, "forecast", 0.8)),
                level_95=view(coverage(own, "forecast", 0.95)),
                wear_correlation=Measured(value=value, se=se),
            )
        )
    return BacktestView(strategy=rows, coverage=covered)
