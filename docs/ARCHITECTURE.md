# Architecture

Status: approved on 2026-12-24. The data layer (phase 1), the models
(phase 2, see [MODEL](MODEL.md)) and the simulator and optimizer (phase 3, see
[SIMULATION](SIMULATION.md)) are built and validated (phase 4, see [VALIDATION](VALIDATION.md)). The rest is planned.

## Purpose

Pit-Wall loads a past race, fits tyre, pit-loss and Safety Car models on data that was
available before it, simulates it thousands of times, and recommends a pit strategy with its
uncertainty. It must run without any account, and it must publish poor results as readily as
good ones.

## Data flow

```mermaid
flowchart LR
  OF1[OpenF1] --> N[Normalize and validate]
  JOL[Jolpica] -. fills gaps .-> N
  FF1[FastF1, optional] -.-> N
  SYN[Synthetic race] --> N
  N --> C[(Parquet + DuckDB)]
  C --> V[TrainingView with cutoff]
  V --> M[Fitted models]
  M --> S[Simulator]
  R[Rules config] --> S
  R --> O[Optimizer]
  M --> O
  O <--> S
  S --> B[Backtest]
  O --> A[FastAPI]
  S --> A
  A --> W[Next.js dashboard]
```

Each stage depends only on the one before it. The simulator never sees raw data, and no
module after normalization knows which source was used.

## Packages

| Package | Responsibility |
|---|---|
| `pitwall.data` | Provider interface, four adapters, throttling, cache, schema, quality report |
| `pitwall.models` | `laptime`, `pitloss`, `neutralisation` (SC, VSC, red flag), `traffic`, `weather`, and `TrainingView` |
| `pitwall.rules` | Loads and checks the season and event files in `configs/` |
| `pitwall.sim` | Vectorized race simulation, strategy policies, rival behaviour |
| `pitwall.optimize` | Dynamic programming, candidates, ranking, pit window, explanations |
| `pitwall.validate` | Walk-forward backtest, baselines, metrics, report writer |
| `pitwall.media` | Circuit shapes and photographs for the dashboard. Never used by the models |
| `pitwall.api`, `pitwall.cli` | Thin layers over the packages above |

## Data layer

`RaceDataProvider` returns nine normalized tables: `races`, `drivers`, `laps`, `stints`,
`pit_stops`, `track_status`, `weather`, `race_control`, `results`. A tenth, `practice_runs`, holds
the long runs of the practice sessions that ended before the race. Pandera schemas check them
at ingestion. Every row has a `source`, and synthetic rows are marked as such all the way to
the UI.

- Races are keyed by season, circuit and date, never by country.
- `track_status` is derived from race-control messages for OpenF1.
- A pit stop needs both a pit record and a new stint. Pit rows without one are kept as
  transits.
- The quality report gives each race a status: `ok`, `degraded` or `unusable`, with reasons.
- Raw responses are cached on disk, so a race is downloaded once. No race data is committed.
  Adapter tests use small hand-made responses in the same shape.

## Models

| Model | Approach |
|---|---|
| Lap time | Regularised hierarchical regression with a closed-form Gaussian posterior ([ADR 0002](adr/0002-regularised-hierarchical-lap-model.md)) |
| Pit loss | Lane transit per circuit, plus a shared heavy-tailed stationary time. Separate levels for green, VSC and SC |
| SC, VSC, red flag | Gamma-Poisson rates by race phase, shrunk toward the global rate. Durations resampled from history |
| Traffic | Time lost as a function of the gap ahead, fitted with the lap time. Logistic overtake probability with a circuit effect |
| Weather | Three-state Markov model. Too few wet races to fit well, so wet output is labelled experimental |

Practice long runs are an option for the wear slopes. They are off by default, because they did not
clearly lower the error on the next race (see [MODEL](MODEL.md)).

## Simulator

State is a set of arrays shaped (simulations, cars). Each lap applies, in order: track status,
policy decisions, pit stops, lap times, traffic and overtakes, then retirements.

- **Common random numbers:** draws are generated up front per simulation, lap and car,
  independently of strategy. Two strategies meet the same Safety Cars and the same noise.
- **Parameter uncertainty:** each simulation uses one draw from the model posterior.
- **Policies:** a strategy is a list of planned stops plus rules, held as data so that the
  API, the URL state and the optimizer share one format.
- **Undercuts** are never coded as a bonus. A test checks that they appear when fresh-tyre
  gain exceeds the pit-exit gap, and vanish when degradation is zero.

Target: 10,000 simulations of one race and one strategy in under 5 seconds. Reference machine:
AMD Ryzen 5 5625U, 6 cores, 11 GB RAM. NumPy first, Numba only if a profile justifies it.

## Optimizer

Dynamic programming finds the clean-air optimum. Neighbouring plans and reactive policies
become candidates. Successive halving ranks them in the full simulator, using paired
differences from common random numbers. If the interval of the paired difference between the
top two includes zero, the answer is "too close to call".

## API and jobs

FastAPI under `/api/v1`. Fitting the models and searching for plans run as background jobs in two
threads, and report progress over Server-Sent Events. Asking for the same thing twice gives the same
job. Simulating one plan is fast enough to answer directly. There is no external queue or database.
Limits on simulations, scenarios and waiting jobs are enforced in the request models.

## Dashboard

Next.js with strict TypeScript, built to static files that the API serves (ADR 0007). API types are
generated from the OpenAPI schema. The Gantt is custom SVG, other charts use Plotly. Race, driver, view
and scenarios live in the URL, so a copied address shows the same thing.

Facts are neutral and everything the engine says is lilac, so advice cannot be mistaken for what
happened.

## Testing

| Kind | Proves |
|---|---|
| Recovery | Known synthetic parameters are recovered within their intervals |
| Property | More degradation is never faster, illegal strategies are never recommended, same seed gives same result, a stop always costs time |
| Optimality | Dynamic programming equals brute force on small races |
| Leakage | `TrainingView` rejects rows from the target race or later |
| Adapter | Hand-made responses, including every fault listed in SOURCES. CI never calls a live API |
| End to end | Load the demo, add an SC on lap 24, see the recommendation change |

## Decisions

- [0001: OpenF1 primary, Jolpica fills gaps](adr/0001-openf1-primary-jolpica-gap-fill.md)
- [0002: Regularised hierarchical lap model](adr/0002-regularised-hierarchical-lap-model.md)
- [0003: Backtest scope and regimes](adr/0003-backtest-scope-and-regimes.md)
- [0004: Leakage guard in the type system](adr/0004-leakage-guard-in-the-type-system.md)
- [0005: Common random numbers and no foresight](adr/0005-common-random-numbers-and-no-foresight.md)
- [0006: Numba for the race loop](adr/0006-numba-for-the-race-loop.md)
- [0007: Static dashboard served by the API](adr/0007-static-dashboard-served-by-the-api.md)
- [0008: Photographs from Wikimedia Commons](adr/0008-photographs-from-wikimedia-commons.md)
- [0009: Three dimensions from measured laps](adr/0009-three-dimensions-from-measured-laps.md)

## Plan

| Phase | Work | Done when |
|---|---|---|
| 1 Data | Schema, providers, cache, quality report, rules config | A real race loads from OpenF1 without login, and all 93 races have a quality status |
| 2 Models | Lap time, pit loss, neutralisation, traffic, synthetic generator, compound nominations | Recovery tests pass, curves plotted for three circuits |
| 3 Simulator and optimizer | Simulator, policies, dynamic programming, ranking | DP matches brute force, speed measured |
| 4 Validation | Backtest, baselines, case studies | Report generated from real races. **Stop for review** |
| 5 Product | API, Gantt, what-if lab, other screens | Each screen checked in a browser |
| 6 Release | Clean-clone test, docs, `v1.0.0` tag | Ready to push, waiting for approval |

## Main risks

| Risk | Response |
|---|---|
| The engine may not beat simple baselines | Publish it. The baselines are in the report from the start |
| At most two earlier visits per circuit in the main backtest | Pooling, wide intervals, and coverage as a headline metric |
| Teams know fuel loads, tyre temperatures and upgrades that we do not | State it next to every "actual versus recommended" view |
| Non-commercial data terms | Code is MIT, data is not shipped, and a hosted version must stay non-commercial |
