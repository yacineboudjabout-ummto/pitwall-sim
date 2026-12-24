# Pit-Wall

An F1 race strategy simulator and optimizer. Pick a race: it learns from the races before it,
simulates it thousands of times, and shows when each car should have stopped, next to what the teams
really did.

![The Spanish Grand Prix 2025: the engine’s advice for Oscar Piastri, above what every team did](docs/images/strategy.jpg)

Thick bars are what happened. Thin bars and everything in lilac are the engine's advice, made without
knowing anything about the race itself. Drag a stop to try your own plan.

Unofficial project, not associated with Formula 1, the FIA or any team.

## Quick start

With [Docker](https://docs.docker.com/get-started/), in a copy of this repository:

```bash
docker compose up
```

The first start builds the image, which takes a few minutes. If port 8000 is taken, use
`PITWALL_PORT=8100 docker compose up`.

Open http://localhost:8000. An invented demo race is ready, clearly marked as synthetic. Buttons on the
first page download real seasons, the shapes of the circuits and photographs, without any account.

Without Docker, with [uv](https://docs.astral.sh/uv/), Node 22 and [pnpm](https://pnpm.io):

```bash
uv sync
(cd frontend && pnpm install && pnpm build)
uv run pitwall serve --demo
```

## What you can do

| View | Answers |
|---|---|
| Strategy | What did every car do, what was advised, and what if this stop came ten laps later? |
| What if | How does the advice change with a Safety Car, more tyre wear, a penalty, a slow stop, another tyre or grid slot? Up to four versions side by side, and the address holds them all |
| Outcomes | How likely is each finishing place for each car? |
| Tyres | How fast was each tyre expected to wear, and how fast did it? One slider ages three tyres in 3D |
| Undercut | Can this car get past by stopping first? |
| Replay | All cars on the circuit in 3D, from their measured lap times. Box now or stay out? The engine is asked on each lap, knowing only what was known then |

![Lap 20 of the Spanish Grand Prix 2025 in 3D, with the order on track and the engine’s call](docs/images/replay.jpg)

![Three versions of one race: as expected, with a Safety Car on lap 24, and with more tyre wear](docs/images/what-if.jpg)

The same engine works in the terminal:

```bash
uv run pitwall data fetch 2023 && uv run pitwall data fetch 2024
uv run pitwall optimize 2024-monza LEC
uv run pitwall whatif 2024-monza LEC --event sc:24:4
uv run pitwall media fetch          # circuits in 3D and photographs, for the dashboard
uv run pitwall --help
```

## How good is it?

As good as the teams, not better. Each of 60 real races was predicted from earlier races only:

| Measure | 2024 and 2025 | 2026, new cars |
|---|---|---|
| Its plan against the team's own, in places (negative is better) | +0.00 ± 0.18 | +0.04 ± 0.25 |
| Against one stop at half distance | −0.03 ± 0.12 | −0.98 ± 0.46 |
| Against the usual plan at that circuit | −0.93 ± 0.27 | −1.21 ± 0.44 |
| Real places inside its 80% interval | 83% | 79% |
| Correlation of predicted and measured tyre wear | 0.45 ± 0.13 | −0.30 ± 0.23 |

± is one standard error. In 2024 and 2025 a plain stop at half distance does just as well. In 2026
it cannot tell which races will be hard on tyres. Most of its advice is marked "too close to call",
because several plans really are as good.

`uv run pitwall backtest` makes all of these numbers again. The
[validation report](docs/VALIDATION.md) has the rest, with three races where the engine or its judge
was wrong, and why.

## What it cannot do

- **Prove that another plan was better.** Nobody drove it. "Better" is a statement inside the
  simulator, and teams knew things it does not: fuel loads, tyre temperatures, damage.
- **Rain.** Wet races can be viewed, but not simulated.
- **Notice that a track has changed.** It expects a circuit to wear tyres as in earlier years.
- **Lapped cars, first-lap accidents and team orders.** They are not modelled.
- **Serve the public.** The API has no login. See [SECURITY](SECURITY.md).

## How it works

```mermaid
flowchart LR
  O[OpenF1] --> D[(Local race data)]
  J[Jolpica-F1, fills gaps] --> D
  D -- earlier races only --> M[Models: tyre wear, pace, pit stops, Safety Cars, overtaking]
  M --> S[Race simulator]
  R[Rules of each season] --> S
  S <--> P[Optimizer]
  P --> A[API and dashboard]
  P --> B[Backtest on 60 races]
```

- Models may only be fitted on a view of the data that refuses any race after the cutoff.
- Plans are compared on the same luck: the same Safety Cars, slow stops and retirements.
- The race loop is compiled. `uv run python scripts/benchmark.py` measures its speed on your computer.

[Architecture](docs/ARCHITECTURE.md), [models](docs/MODEL.md), [simulator](docs/SIMULATION.md),
[data sources](docs/SOURCES.md), [decisions](docs/adr/).

## What could come next

- Rain and intermediate tyres
- Lapped cars and blue flags
- A Safety Car rule that weighs tyre age, instead of a fixed threshold

## Credits and licence

The code is under the [MIT licence](LICENSE). The data is not ours: it comes from
[OpenF1](https://openf1.org) and [Jolpica-F1](https://github.com/jolpica/jolpica-f1), both
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), for non-commercial use. No race
data is stored in this repository. The charts and result tables in `docs/`, and the published results in `backend/pitwall/api/backtest.json`, are made from that data and are shared under the same
licence as the data. [FastF1](https://github.com/theOehrly/Fast-F1) is an optional extra source. The
typeface is [Sofia Sans](https://github.com/lettersoup/Sofia-Sans), under the SIL Open Font License.

Photographs come from [Wikimedia Commons](https://commons.wikimedia.org), under free licences. The app
downloads them, and names author and licence for each. Those visible in the screenshots are listed in
[docs/images/CREDITS.md](docs/images/CREDITS.md). They may show logos on cars and clothing.

F1, FORMULA 1 and related marks belong to their owners. This project's own design uses no official logos or fonts.

[Contributing](CONTRIBUTING.md), [code of conduct](CODE_OF_CONDUCT.md), [changes](CHANGELOG.md).
