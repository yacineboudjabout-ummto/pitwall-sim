# 0004: Model fitting only accepts a dated training view

Status: accepted, 2026-12-24

## Context

One careless query for "all laps at this circuit" would leak the future into a backtest and
flatter every metric. Convention alone will not prevent that.

## Decision

Every `fit` function takes a `TrainingView`, never raw tables. A view is built with a cutoff
timestamp and the target race:

- it raises `LeakageError` if any row is dated at or after the cutoff, or belongs to the
  target race;
- practice sessions of the target weekend are allowed when they ended before the cutoff;
- hindsight mode is a separate constructor that stamps `hindsight=True` on the fitted
  model, and that label follows it into the API and the UI.

Fitted models store the cutoff and a hash of their training rows.

## Consequences

- The leakage test in the brief becomes a unit test on one class.
- Hyperparameters count too: model form and prior variances are chosen inside the view.
