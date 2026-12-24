# Pit-Wall

F1 race strategy simulator and optimizer. Unofficial project, not associated with Formula 1,
the FIA or any team.

Design: `docs/ARCHITECTURE.md`. Verified facts: `docs/SOURCES.md`. Decisions: `docs/adr/`.

## Status

All six phases of the plan are done, and 1.0.0 is ready. The dashboard was redesigned after
it (see `CHANGELOG.md`). Nothing has been pushed without asking.

## Commands

Works today:

```bash
docker compose up                                # everything, on port 8000

uv sync --all-extras                             # install, uses uv.lock
uv run pitwall data fetch 2024 yas-marina        # one race; omit the circuit for a season
uv run pitwall media fetch                       # photographs (2 min) and circuit shapes (4 min)
uv run pitwall data list                         # stored races with quality grades
uv run pitwall data quality 2024-yas-marina      # why a race has its grade
uv run python scripts/check_races.py             # cross-check stored races, about 12 s
python3 scripts/probe_openf1.py .probe           # recheck OpenF1 coverage, about 80 s uncached

uv run pitwall fit 2025-monza                    # models from earlier races only, about 15 s
uv run pitwall optimize 2025-monza VER           # recommendation, about 20 s
uv run pitwall simulate 2025-monza VER --plan "M 25 H"
uv run pitwall whatif 2025-monza VER --event sc:24:4
uv run pitwall call 2025-bahrain PIA 33          # box now or stay out?
uv run pitwall backtest                          # rewrites docs/VALIDATION.md, about 6 min from scratch
uv run python scripts/benchmark.py               # 10,000 simulations, target under 5 s
uv run python scripts/compare_models.py          # tables in docs/MODEL.md, about 70 s
uv run python scripts/plot_tyres.py              # figure in docs/MODEL.md, about 30 s

uv run pitwall serve                             # dashboard and API on port 8000; build it first
uv run pitwall demo                              # the same with an invented race, no download
uv run python scripts/photo_credits.py           # after a change to configs/media.yaml
uv run python scripts/export_openapi.py          # after an API change, then `pnpm types`

uv run pytest                                    # 28 s, no network
uv run mypy
uv run ruff format . && uv run ruff check .

cd frontend
pnpm install && pnpm build                       # static files in out/, served by `pitwall serve`
pnpm dev                                         # live reload, needs `pitwall serve` on port 8000
pnpm typecheck && pnpm lint && pnpm format:check
pnpm screenshots                                 # docs/images, needs real races and `media fetch`
pnpm test:e2e                                    # needs a build, about 1 min; own data folder
```

Add each new command here in the commit that makes it work. Do not list planned ones.

## Rules

- Never fabricate data, metrics or screenshots. Every published number comes from a command
  in this repo. Publish poor results and explain them.
- Label synthetic data as synthetic in code, UI and docs.
- Verify rules, APIs and terms against current sources. Record the URL and date in
  `docs/SOURCES.md`, including what could not be verified.
- Everything must work without an F1TV account, and without Jolpica.
- Never commit secrets or downloaded race data.
- Ask before creating a remote, pushing, deploying or spending money. Local commits are fine.
- No F1, FIA or team logos or fonts.

## Conventions

- Python 3.12+ with uv, Ruff and strict typing on the core. Frontend: pnpm, strict TypeScript.
- `fit` functions take a `TrainingView`, never raw tables (ADR 0004).
- Parallel fits need `OPENBLAS_NUM_THREADS=1`, or they are many times slower.
- `docs/VALIDATION.md` is generated. Raise `VERSION` in `validate/backtest.py` when a change makes
  stored results out of date. Do not tune on the backtest.
- The compiled race loop and `tests/unit/reference_engine.py` must change together (ADR 0006).
- An optimizer exploits any knowledge of the future. Check what a decision can see (ADR 0005).
- Add a model term only if it lowers the next-race error in `compare_models.py`.
- No bare `except`, no silent fallbacks, no `TODO` on main.
- The version is in `pyproject.toml`, `pitwall/__init__.py`, `frontend/package.json`, `CITATION.cff`
  and `CHANGELOG.md`. Then run `uv lock` and `export_openapi.py`.
- GitHub Actions are pinned to a commit. Dependabot raises them.
- CI never calls live APIs. Adapter tests use hand-made responses.
- Conventional Commits, small and meaningful. Significant decisions get a short ADR.
- Docs are plain and specific: no hype, no emoji headings.
- Colours and timings come from `frontend/lib/theme.ts` only. Rules in `docs/DESIGN.md`: lilac is the
  engine's voice, racing red is the brand and never data.
- A photograph goes into `configs/media.yaml` only after opening it and reading its Commons page: right
  person, car and season, and a licence that is plausible. `sha1` ties the entry to that file.
- `Driver.photo` is empty for synthetic races. A demo never shows a real person.
- Every 3D scene has an SVG of the same thing, and stands still with reduced motion.
- Look at a screen in a browser before calling it finished.

## Data traps

- Wikimedia allows 10 requests a minute to a client without contact details, and its search is often
  too busy. We never send the user's address: ask slowly, and honour `Retry-After`.
- OpenF1 `location` is in tenths of a metre. Monaco 2026 and Hungaroring 2026 have no usable lap.
- OpenF1 returns 404 for empty results, and allows 30 requests per minute.
- "CHEQUERED FLAG" contains "RED FLAG".
- A pit row is not always a tyre stop. Require a new stint.
- Key circuits by circuit, not country: the 2026 Bahrain Grand Prix was held at Sepang.
- The starting grid is stored under the qualifying session.
- A pit row's time is the pit exit.
- At Melbourne, Montreal and Monaco OpenF1 starts stints one lap early; `normalize.py` fixes it.
- OpenF1 opens a new stint for a drive through the pit lane; the tyre age gives it away.
- Neither OpenF1 stints nor pit rows are always right. `merge.py` moves a stint only when
  Jolpica and a pit row agree against it.
- After changing `normalize.py` or `merge.py`, rebuild stored races with `--refresh`. It uses the raw cache.
- A Chromium from snap cannot read `/tmp`. Set `TMPDIR` elsewhere to save its downloads, and
  `PITWALL_CHROMIUM` to use it for the end-to-end tests.
- Tests must inject `no_wait()`, or they sleep on the real rate limiter.
