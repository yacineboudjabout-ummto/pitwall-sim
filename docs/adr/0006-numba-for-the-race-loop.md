# 0006: Compile the race loop with Numba

Status: accepted, 2026-12-24

## Context

The brief allows Numba only if a profile justifies it. The NumPy engine met the speed target
(1.6 s for 10,000 races). But in the backtest of one race, 34 of 45 seconds went into it, and the
dashboard will simulate while a user drags a pit stop.

The queue of cars is sequential by nature: whether a car passes depends on where the car ahead
ended up. NumPy has to walk through it position by position.

## Decision

The lap loop is one compiled function. The NumPy version stays in `tests/unit/reference_engine.py`,
and a test requires both to produce the same races under every rule at once.

## Consequences

- 0.5 s for 10,000 races, and 0.25 s for each further strategy on the same luck.
- The first run after an install compiles for a few seconds. The result is cached on disk.
- A change to the engine must be made twice. That is the price of a check that has no opinion.
