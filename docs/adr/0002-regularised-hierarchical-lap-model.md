# 0002: Lap-time model is a regularised hierarchical Gaussian regression

Status: accepted, 2026-12-24

## Context

The model must be refitted once per backtested race, give parameter uncertainty, and
share strength between circuits and compounds with little data.

## Options

1. **Full Bayesian model with MCMC (PyMC or Stan).** Best treatment of uncertainty. Slow to
   refit for every race in a walk-forward backtest, and a heavy install for a demo.
2. **Penalised hierarchical regression with a Gaussian posterior.** Group effects get
   Gaussian priors whose variances are estimated from the training data. The posterior for
   the coefficients is closed-form. Assumes roughly Gaussian errors after outlier removal.
3. **Gradient boosting.** Often strong on raw error. Extrapolates badly beyond observed
   tyre ages, which is where strategy questions live, and is hard to interpret.

## Decision

Option 2. The piecewise "cliff" form is handled by a grid over the knot, selected on
held-out stints.

## Fuel and tyre age

Within one stint, fuel burn and tyre age both rise by one per lap, so they cannot be
separated. Two things identify them:

- drivers on the same race lap with different tyre ages share one race-lap trend, which
  absorbs fuel burn and track evolution together;
- that trend has a wide prior centred on zero. An informative one was planned, but no citable
  fuel-effect value exists (see SOURCES), and the data turned out to identify the trend.

The race-lap trend is therefore not a pure fuel effect, and the docs must say so.

## Consequences

- Parameter draws for the simulator are cheap samples from a multivariate normal.
- If recovery tests or interval coverage show the Gaussian assumption failing, revisit
  option 1 and record it in a new ADR.
