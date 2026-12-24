# Simulator and optimizer

```bash
uv run pitwall optimize 2025-monza VER                    # plan, pit windows, reasons
uv run pitwall simulate 2025-monza VER --plan "M 25 H"    # one plan of your own
uv run pitwall whatif 2025-monza VER --event sc:24:4      # a Safety Car on lap 24 for 4 laps
uv run pitwall call 2025-bahrain PIA 33                   # box now, or stay out?
uv run python scripts/benchmark.py                        # speed
```

## A simulated lap

The whole field is simulated lap by lap, for thousands of races at once. Each lap:

1. **Decide.** Planned stops, then rules such as "box under a Safety Car if the tyres have done 8
   laps", then covering a rival's undercut. A decision sees only the current lap.
2. **Drive.** Pace, fuel and track trend, tyre offset and wear, noise, and time lost in dirty air.
3. **Queue and overtake.** From front to back, a car that catches another passes with the
   probability of the overtaking model, or stays behind it.
4. **Stop.** Pit loss for the circuit and the track status, the luck of the stop, any time penalty,
   and a wait if both cars of a team come in together.

Behind a Safety Car the field queues up at 0.8 s intervals. After a red flag it restarts at 1 s
intervals, and everyone may change tyres for free.

An undercut is never given a bonus. A test checks that it appears when tyres wear, and vanishes
when they do not.

## Before the race

Starting pace comes from the grid slot and the last five races of the driver and team. Pace, start,
retirements and every model parameter vary between simulations, so their uncertainty is in the
result. Rivals drive the best few plans in clean air, dealt out along the grid, because their real
plans are not known.

## Search

1. **Dynamic programming** finds the fastest legal plan for a car alone on the track. Tests compare
   it with trying every plan on hundreds of small random races.
2. **Candidates** are the best plans for up to three stops, their neighbours, and versions that
   react to a Safety Car.
3. **Ranking** simulates them, drops the worst and doubles the effort, then compares four finalists
   on fresh simulations ([ADR 0005](adr/0005-common-random-numbers-and-no-foresight.md)).

Objectives: race time, position, points or podium chance. Risk aversion moves the target from the
average race to the worst fifth of races.

## Speed

Target: 10,000 simulations of one race and one strategy in under 5 seconds.

Measured on 2026-12-24:

```text
AMD Ryzen 5 5625U with Radeon Graphics, 12 threads, Python 3.13.18
2025-monza: 19 cars, 53 laps, 10,000 simulations
first strategy 0.65 s, each further strategy 0.30 s (median of 5)
```

A full recommendation takes about 3 to 5 seconds, after about 15 seconds to load earlier races
and fit the models. The lap loop is compiled with Numba
([ADR 0006](adr/0006-numba-for-the-race-loop.md)).

## Limits

- These are statements inside the simulator. [VALIDATION](VALIDATION.md) shows how far to trust
  them.
- Every car finishes on the lead lap, and blue flags do not exist.
- The Safety Car does not depend on who retired, and first-lap incidents are not modelled.
- Rain is not simulated. Slicks only.
- The 5 s a crew needs between two cars, the queue gaps and the covering rule are assumptions.
