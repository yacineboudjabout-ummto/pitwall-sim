# Models

Every number here comes from a command in this repo, run on 2026-12-24:

```bash
uv run python scripts/compare_models.py   # tables, about 70 s
uv run python scripts/plot_tyres.py       # figure, about 30 s
uv run pitwall fit 2025-monza             # everything the models know before one race
```

All fits take a `TrainingView`, which refuses data from the target race or later
([ADR 0004](adr/0004-leakage-guard-in-the-type-system.md)).

## Lap time

For driver *d* in race *r*, on lap *L*, with compound *c* at tyre age *a*:

```text
time = pace[r,d] + trend[r]·L + offset[r,c] + wear[r,c]·a + dirty_air[r]·closeness + noise
```

`closeness` is 1 right behind another car and falls to 0 at a gap of 3 s. Offsets are relative to
the medium. Each race's parameters are a global mean, plus a circuit effect, plus a race effect.
The spreads of both effects are estimated from the data by expectation maximisation, and the
posterior has a closed form ([ADR 0002](adr/0002-regularised-hierarchical-lap-model.md)).

**Laps used.** 58,369 of 77,611 in 2023 to 2025, and 18,321 of 26,808 in 2026. Dropped: wet races,
lap 1, in-laps, out-laps, any lap touched by a flag or a Safety Car, the first lap after one, and
outliers more than 5 robust deviations from the driver's median.

**Averages over circuits**, in seconds, with standard errors:

| | 2023 to 2025 | 2026 |
|---|---|---|
| Change per race lap | -0.057 ± 0.003 | -0.048 ± 0.003 |
| Wear per lap, soft | 0.075 ± 0.008 | 0.050 ± 0.008 |
| Wear per lap, medium | 0.066 ± 0.006 | 0.059 ± 0.008 |
| Wear per lap, hard | 0.050 ± 0.005 | 0.053 ± 0.008 |
| Hard against medium, new | +0.175 ± 0.049 | +0.072 ± 0.075 |
| Soft against medium, new | -0.014 ± 0.055 | -0.068 ± 0.079 |
| Right behind another car | +0.567 ± 0.061 | +0.504 ± 0.106 |
| Lap-to-lap noise | 0.513 | 0.581 |

With few races the spread between them cannot be measured, and its estimate collapses to zero. It
is therefore pulled toward a usual value, with the weight of four races. Without that, the model
was absurdly sure of itself early in 2026.

Two results look odd and are reported as found. A new soft is barely faster than a new medium, and
in 2026 the soft does not wear faster than the others. Race pace is managed: drivers save soft
tyres, and only cars that can make them last run them for long.

### Fuel and tyre age

Within one stint both rise by one per lap, so they cannot be separated there. They can be across
stops: lap number and tyre age correlate at only 0.55 within a driver's race (median over
races), because a stop resets one and not the other. The change per race lap therefore has a wide prior, centred
on zero, and is learned from the data. It mixes fuel burn with track evolution, and is **not** a
fuel effect. We found no citable value for a fuel effect (see [SOURCES](SOURCES.md)).

### Which form of wear

Mean absolute error, and the difference to linear with its standard error:

| Form | Held-out stints, 2023 to 2025 | Next race, 2023 to 2025 | Next race, 2026 |
|---|---|---|---|
| Linear | 0.497 | 0.491 | 0.547 |
| Cliff | 0.497 (+0.000 ± 0.001) | 0.492 (+0.001 ± 0.002) | 0.553 (+0.006 ± 0.004) |
| Quadratic | 0.498 (+0.001 ± 0.002) | 0.501 (+0.010 ± 0.004) | 0.553 (+0.006 ± 0.002) |
| No wear | 0.699 (+0.202 ± 0.014) | 0.557 (+0.066 ± 0.014) | 0.587 (+0.040 ± 0.024) |

Linear is used everywhere. On held-out stints of 2026 the cliff form was slightly better (0.565
against 0.569), but that did not carry over to the next race.

### Additions that did not clearly help

Difference to the linear model on the next race. All three are options, and off by default:

| Addition | 2023 to 2025 | 2026 |
|---|---|---|
| Wear in the weekend's practice long runs | -0.001 ± 0.008 | -0.027 ± 0.017 |
| Track temperature | +0.002 ± 0.002 | +0.030 ± 0.021 |
| Actual C1 to C6 compound | +0.001 ± 0.001 | +0.002 ± 0.006 |

Practice is the most promising: in 2026 it points the right way, on 15 races. It did nothing in 2023
to 2025. The rule was fixed beforehand: only a clear gain on the next race turns something on.
The real compound is known for only 48 of 93 events, so that is weak evidence against it.

### Prediction against reality

![Predicted tyre wear against three races](figures/tyre-wear.png)

Sakhir and Barcelona 2025 follow the prediction. **Monza 2025 does not:** tyres wore far less than
expected, near the bottom of the 80% band. Dots are aligned with the curve by each driver's
average, so compare slopes and not heights.

### What to be careful about

- **Survivorship.** Teams stop before tyres fail, so old tyres in the data are the ones that
  lasted. Beyond the 98th percentile of observed age, simulated wear may grow faster than the fit
  says, never slower. The size of that widening is a judgement, not an estimate.
- Wear is never allowed to be negative in a simulation, even where the fit's interval includes it.
- Noise is treated as Gaussian. Real laps have a longer slow tail.
- At most two earlier visits per circuit exist for a 2025 race, so intervals are wide.

## Pit loss

The loss is the time lost from the in-lap to the out-lap against cars that did not stop, after
removing tyres, fuel and pace from both. Under a VSC it is read on the first lap back at racing
speed, because gaps are stretched in seconds while everyone is slow. Stops that served a time
penalty are excluded.

Each circuit is shrunk toward the average. Slow stops, over 4.5 s stationary, form a separate
exponential tail. From 1,924 green, 140 Safety Car and 125 VSC stops, a stop under a VSC costs
68% of a green one and under a Safety Car 67%, with a wide spread between stops. Bunching behind
the Safety Car is extra, and belongs to the simulator.

## Safety Car, VSC and red flag

Events per lap in four phases (lap 1 and the thirds of the race), with a multiplier per circuit
that is pulled toward 1. How strongly is chosen by marginal likelihood. Durations are resampled
from history. Counts are small, so circuit differences are weak evidence.

## Overtaking

A logistic regression on every green lap that starts within 2 s of the car ahead: pace difference,
closeness, and a shrunk effect per circuit. Before Monaco 2025, the model puts Monaco at -2.6
log-odds against an average circuit, learned from results alone.

## Weather (experimental)

A Markov chain over dry, intermediate and wet, judged by the tyre most cars use. Only 11 of 93
races are wet, so the prior matters. Crossover laps are not modelled yet.
