# Phase 1: data layer

> Executed natively in one session with superpowers:executing-plans. The design was approved
> on 2026-12-24.

**Goal:** `pitwall data fetch 2024 yas-marina` loads a real race from OpenF1 without a login,
stores it once, and grades its quality. All 93 completed races get a quality status.

**Spec:** [ARCHITECTURE](../../ARCHITECTURE.md), [SOURCES](../../SOURCES.md),
[ADR 0001](../../adr/0001-openf1-primary-jolpica-gap-fill.md)

**Stack:** Python 3.12+, uv, httpx, pandas, pandera, pydantic, pyarrow, DuckDB, Typer,
structlog. Checks: pytest, Hypothesis, Ruff, mypy strict.

## Constraints

- No race data in git. Tests use hand-made responses and never touch the network.
- Times are UTC with microsecond resolution. Durations are float seconds.
- Every row has a `source`. Synthetic rows say `synthetic`.
- No bare `except`, no silent fallback: a repair or a gap always reaches the quality report.

## Tasks

| # | Files under `backend/pitwall/` | Produces | Proved by |
|---|---|---|---|
| 1 | `data/schema.py`, `data/errors.py` | `RaceTables` with nine validated frames, `RaceRef`, errors that carry a hint | Wrong types, duplicate keys and unknown compounds are rejected |
| 2 | `data/http.py` | `ApiClient`: sliding-window throttle, retry with backoff, raw cache | Fake clock never exceeds the limit. 429 and 5xx retried, 404 means empty, second call hits the cache |
| 3 | `data/control.py` | `track_status` from race-control messages | Both VSC wordings, CHEQUERED is not red, SC inside a red flag |
| 4 | `data/openf1.py` | `OpenF1Provider`, with batched prefetch | Transit is not a stop, zero-lap stint kept, negative stint dropped, grid read from qualifying |
| 5 | `data/jolpica.py`, `data/merge.py` | `JolpicaProvider`, `fill_gaps` | Pagination over the 100-row cap. Only missing laps are filled, and each fill is noted |
| 6 | `data/fastf1_provider.py` | Optional adapter | Failed sign-in raises `AuthenticationRequired` with a next step |
| 7 | `data/synthetic.py` | Seeded race with known parameters | Same seed gives same race. Rows are marked synthetic |
| 8 | `data/quality.py`, `data/store.py`, `data/service.py` | Quality report, Parquet and DuckDB store, orchestration | Missing laps change the grade. An unreachable filler is reported, not hidden |
| 9 | `rules/`, `configs/` | `rules_for(season, circuit)` with a citation per rule | Monaco needs three sets in 2025 only, Qatar limits, fastest-lap point ends after 2024 |
| 10 | `cli.py` | `data fetch`, `data list`, `data quality` | Runs against real races |

## Review focus

- A race that is still live or in the future: refuse with a clear message.
- The same season fetched twice: no second download.
- A network failure halfway through a season: finished races are kept.
- An unknown circuit name: list the valid ones.
- Drivers who never start: they must not break lap completeness.
