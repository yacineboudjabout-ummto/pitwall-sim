# Phase 2: models

> Executed natively in one session. Design: ADR 0002 and ADR 0004, approved 2026-12-24.

**Goal:** fit lap time, pit loss, neutralisation, traffic and weather models on past races only,
prove on synthetic races that known parameters are recovered, and plot tyre curves for three
circuits.

| # | Files under `backend/pitwall/models/` | Produces | Proved by |
|---|---|---|---|
| 1 | `view.py` | `TrainingView.before(store, race)`, `.hindsight(...)`, `LeakageError` | Rows from the target race or later are refused |
| 2 | `clean.py` | `clean_laps(view)`: usable laps, and a count per reason for the rest | Every removed lap has exactly one reason |
| 3 | `laptime.py` | `fit_laptime(laps, form)`, `predict(circuit)`, posterior draws | Recovery within intervals. More tyre age is never faster in a draw |
| 4 | `selection.py` | Held-out stint error for no-wear, linear, quadratic and cliff forms | The true form wins on synthetic data |
| 5 | `pitloss.py` | Loss per circuit, slow-stop tail, green, VSC and SC levels | Known pit loss recovered |
| 6 | `neutralisation.py` | SC, VSC and red-flag rates by race phase, shrunk per circuit | Known rates recovered. A circuit without history gets the global rate |
| 7 | `traffic.py` | Overtake probability and dirty-air loss | Known coefficients recovered |
| 8 | `weather.py` | Dry, intermediate, wet transitions. Experimental | Rows are probabilities |
| 9 | `fitted.py`, `cli.py` | `FittedModels` stamped with cutoff and data hash, `pitwall fit` | Runs on three real circuits |

Practice data is not used yet. It is added in phase 4 only if it lowers held-out error.
