# 0005: One set of luck for every strategy, and no foresight

Status: accepted, 2026-12-24

## Context

Differences between good strategies are a fraction of a position, while the luck of one race
moves a car by ten. And an optimizer will use anything it is told, including the future.

## Decision

- All randomness is drawn before any strategy is known, in seeded blocks of 1,000 races.
  Strategies are compared race by race on the same luck.
- The final comparison uses blocks that played no part in choosing the finalists.
- A difference is only called when it is larger than what matters in practice, such as 0.1
  positions, and not merely larger than the Monte Carlo noise.
- When a neutralisation is already out, its end is drawn at random in every simulation. When the
  user asks "what if a Safety Car comes out on lap 24", the plan before lap 24 is frozen.

## Why the last point is written down

Two earlier versions broke it without any test failing. With a fixed Safety Car length, "wait for
its last lap" always won. With the event known from the start, the optimizer prepared for it many
laps ahead. Both looked like clever strategy.

## Consequences

- Comparing plans is cheap: a paired difference settles to about 0.01 positions in 4,000 races.
- That precision is about the simulator, not about reality. Model error is much larger, and only
  the backtest in phase 4 can measure it.
