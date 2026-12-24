# 0003: Backtest 2024 and 2025, report 2026 separately

Status: accepted, 2026-12-24

## Context

The brief asks for at least two full seasons with no leakage. Free compound data starts in
2023. New cars and rules arrived in 2026, and earlier seasons must not be pooled with it by
default.

## Decision

| Season | Role |
|---|---|
| 2023 | Warm-up only: gives the first 2024 race something to learn from |
| 2024, 2025 | Main backtest, 48 races before exclusions |
| 2026 | Second, separate backtest: tyre model fitted on 2026 races only, 23 races before exclusions |

Exclusions are decided by rule before any result is seen, and listed in the report:

- races where any driver used intermediate or wet tyres are excluded from the dry-model
  metrics (three in 2024, three in 2025, three in 2026);
- Miami 2025 stays in, because Jolpica filled its missing laps. Without Jolpica it is excluded;
- races with a red flag stay in, but are also reported as their own group.

The first 2026 races have almost no same-regime history. They are reported as a cold-start
group and not dropped.

## Consequences

- No circuit has more than two earlier visits in the main backtest, so circuit-level
  effects lean heavily on pooling. Wide intervals are expected.
- Safety Car and pit-loss history may cross the 2026 boundary, because they depend on the
  circuit more than on the car. This is a setting, and the report shows both choices.
