"""Reproduce the model comparisons quoted in docs/MODEL.md. Takes about a minute.

    uv run python scripts/compare_models.py

Descriptive: it uses every stored race of a regime. The walk-forward part is free of leakage,
because each race is predicted from earlier ones only.
"""

import multiprocessing
import os

# Small matrices run fastest on one thread each. Must be set before numpy loads.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from pitwall.config import data_dir
from pitwall.data.store import RaceStore
from pitwall.models.clean import clean_laps
from pitwall.models.laptime import fit_laptime
from pitwall.models.pitloss import fit_pit_loss, stop_losses
from pitwall.models.selection import compare_forms, next_race_errors
from pitwall.models.view import TrainingView

REGIMES = {"2023-2025": ([2023, 2024, 2025], 10), "2026": ([2026], 5)}
VARIANTS: list[tuple[str, tuple[str, ...]]] = [
    ("linear", ()),
    ("cliff", ()),
    ("quadratic", ()),
    ("none", ()),
    ("linear", ("practice",)),
    ("linear", ("heat",)),
    ("linear", ("softness",)),
]
LAPS: dict[str, pd.DataFrame] = {}


def held_out(regime: str) -> str:
    lines = [f"{regime}: held-out stints, mean absolute error"]
    for s in compare_forms(LAPS[regime]):
        lines.append(
            f"  {s.form:<10} {s.mae:.3f} s  worse by {s.worse_by:.4f} ± {s.worse_by_se:.4f}"
        )
    return "\n".join(lines)


def next_race(job: tuple[str, str, tuple[str, ...]]) -> pd.Series:
    regime, form, covariates = job
    return next_race_errors(LAPS[regime], form, covariates, warm_up=REGIMES[regime][1])


def pit_loss(view: TrainingView) -> str:
    model = fit_laptime(clean_laps(view).laps)
    modelled = {r.race_id for r in model.races}
    losses = pd.concat([stop_losses(r, model) for r in view.races if r.race_id in modelled])
    fitted = fit_pit_loss(losses)
    counts = losses["status"].value_counts()
    lines = [f"pit loss, {len(modelled)} dry races, average circuit {fitted.overall[0]:.1f} s"]
    for status, (ratio, sd) in fitted.ratio.items():
        lines.append(f"  {status:<6} {counts[status]:>5} stops  {ratio:.0%} of green, sd {sd:.0%}")
    lines.append(f"  slow stops {fitted.slow_share:.1%}, {fitted.slow_excess_mean:.1f} s longer")
    return "\n".join(lines)


def lap_age_correlation(laps: pd.DataFrame) -> float:
    """Median over races of the correlation between lap and tyre age within a driver's race."""
    groups = laps.groupby(["race_id", "driver_number"])
    lap = laps["lap"] - groups["lap"].transform("mean")
    age = laps["age"] - groups["age"].transform("mean")
    centred = pd.DataFrame({"race_id": laps["race_id"], "lap": lap, "age": age})
    values = [g["lap"].corr(g["age"]) for _, g in centred.groupby("race_id")]
    return float(np.median(values))


def main() -> None:
    store = RaceStore(data_dir())
    seasons = [season for own, _ in REGIMES.values() for season in own]
    print(pit_loss(TrainingView.hindsight_of(store, seasons)))
    for regime, (seasons, _) in REGIMES.items():
        cleaned = clean_laps(TrainingView.hindsight_of(store, seasons))
        LAPS[regime] = cleaned.laps
        total = sum(cleaned.counts.values())
        print(f"{regime}: {cleaned.counts['kept']} of {total} laps used")
        for reason, count in cleaned.counts.items():
            if reason != "kept":
                print(f"  {reason:<22} {count}")
        model = fit_laptime(cleaned.laps)
        print(f"{regime}: average circuit, mean ± sd, then sd between circuits and between races")
        for i, name in enumerate(model.names):
            print(
                f"  {name:<13} {model.mean[i]:+.3f} ± {np.sqrt(model.cov[i, i]):.3f}"
                f"   {np.sqrt(model.circuit_var[i]):.3f}   {np.sqrt(model.race_var[i]):.3f}"
            )
        print(f"  noise {model.noise_sd:.3f} s")
        print(f"  lap and tyre age correlate at {lap_age_correlation(cleaned.laps):.2f}")

    jobs = [(regime, *variant) for regime in REGIMES for variant in VARIANTS]
    # Forked workers share the laps loaded above.
    context = multiprocessing.get_context("fork")
    with ProcessPoolExecutor(min(6, os.cpu_count() or 1), mp_context=context) as pool:
        texts = pool.map(held_out, REGIMES)
        errors = dict(zip(jobs, pool.map(next_race, jobs), strict=True))
        print("\n".join(texts))
    for regime in REGIMES:
        base = errors[(regime, "linear", ())]
        print(f"{regime}: next race, {len(base)} races, mean absolute error")
        for form, covariates in VARIANTS:
            own = errors[(regime, form, covariates)]
            d = own - base
            name = "+".join([form, *covariates])
            print(
                f"  {name:<16} {own.mean():.3f} s  against linear {d.mean():+.4f} "
                f"± {d.std(ddof=1) / np.sqrt(len(d)):.4f}"
            )


if __name__ == "__main__":
    main()
