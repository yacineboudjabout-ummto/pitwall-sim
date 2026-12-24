"""Draw predicted tyre wear against laps the model never saw.

    uv run python scripts/plot_tyres.py [race_id ...] [--out docs/figures/tyre-wear.png]

For each race the models are fitted on earlier races only. The dots are that race's own laps.
"""

import argparse
import os
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from pitwall.config import circuits, data_dir
from pitwall.data.schema import DRY_COMPOUNDS
from pitwall.data.store import RaceStore
from pitwall.models.clean import clean_laps
from pitwall.models.laptime import LapTimeModel, design, fit_laptime
from pitwall.models.view import TrainingView

SURFACE, INK, MUTED, GRID = "#14181d", "#e8eaed", "#9aa3ad", "#2a3038"
COLOURS = {"SOFT": "#e5484d", "MEDIUM": "#d19f00", "HARD": "#b9c0c9"}
RACES = ["2025-bahrain", "2025-barcelona", "2025-monza"]
MIN_LAPS_PER_AGE = 5
Y_RANGE = (-1.5, 4.5)


def observed_wear(laps: pd.DataFrame, model: LapTimeModel, theta: np.ndarray) -> pd.Series:
    """Lap time with driver pace, fuel, compound offset and traffic removed: wear plus noise."""
    x = design(laps, model.form)
    rest = laps["lap_time_s"] - x @ theta
    pace = rest.groupby(laps["driver_number"]).transform("mean")
    wear = [i for i, n in enumerate(model.names) if n.startswith(("slope", "extra"))]
    return rest - pace + x[:, wear] @ theta[wear]


def draw(store: RaceStore, race_id: str, axes: np.ndarray) -> None:
    race = store.load(race_id)
    info = race.races.iloc[0]
    circuit, season = str(info["circuit"]), int(info["season"])
    model = fit_laptime(clean_laps(TrainingView.before(store, race_id)).laps)
    # Hindsight view: used only to draw the dots, never to fit the curve above them.
    shown = TrainingView((race,), info["start_time"].to_pydatetime(), None, hindsight=True)
    laps = clean_laps(shown).laps
    theta, _ = model.predict(circuit, season)
    laps = laps.assign(wear=observed_wear(laps, model, theta))
    draws = model.draws(circuit, season, 4000, np.random.default_rng(0))
    for axis, compound in zip(axes, DRY_COMPOUNDS, strict=True):
        own = laps[laps["compound"] == compound]
        colour = COLOURS[compound]
        if own.empty:
            axis.text(0.5, 0.5, "not used", color=MUTED, ha="center", transform=axis.transAxes)
            axis.set_ylim(*Y_RANGE)
            continue
        longest = int(own["age"].max())
        low, middle, high = np.percentile(draws.wear(compound, longest), [10, 50, 90], axis=0)
        ages = np.arange(longest + 1)
        axis.scatter(own["age"], own["wear"], s=4, color=colour, alpha=0.18, linewidths=0)
        axis.fill_between(ages, low, high, color=colour, alpha=0.22, linewidth=0)
        axis.plot(ages, middle, color=colour, linewidth=2)
        medians = own.groupby("age")["wear"].agg(["median", "size"])
        medians = medians[medians["size"] >= MIN_LAPS_PER_AGE]
        axis.scatter(
            medians.index, medians["median"], s=22, color=INK, edgecolors=SURFACE, linewidths=1
        )
        axis.set_ylim(*Y_RANGE)
        axis.set_xlim(0, None)
    here = sum(r.circuit == circuit for r in model.races)
    axes[0].set_ylabel(
        f"{circuits()[circuit].name} {season}\n{len(model.races)} earlier races, {here} here\n\n"
        "seconds lost",
        color=INK,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("races", nargs="*", default=RACES)
    parser.add_argument("--out", type=Path, default=Path("docs/figures/tyre-wear.png"))
    options = parser.parse_args()
    plt.rcParams.update(
        {
            "font.size": 9, "text.color": INK, "axes.labelcolor": INK, "axes.edgecolor": GRID,
            "xtick.color": MUTED, "ytick.color": MUTED, "axes.facecolor": SURFACE,
            "figure.facecolor": SURFACE, "axes.grid": True, "grid.color": GRID,
            "grid.linewidth": 0.6, "axes.spines.top": False, "axes.spines.right": False,
        }
    )  # fmt: skip
    store = RaceStore(data_dir())
    rows = len(options.races)
    figure, axes = plt.subplots(
        rows, 3, figsize=(10, 2.7 * rows + 0.9), sharey=True, squeeze=False, layout="constrained"
    )
    for row, race_id in zip(axes, options.races, strict=True):
        draw(store, race_id, row)
    for axis, compound in zip(axes[0], DRY_COMPOUNDS, strict=True):
        axis.set_title(f"{compound[0]}  {compound.title()}", color=INK, loc="left", weight="bold")
    for axis in axes[-1]:
        axis.set_xlabel("tyre age, laps")
    # Inches kept free above the panels for the title and the caption.
    height = figure.get_figheight()
    figure.get_layout_engine().set(rect=(0, 0, 1, 1 - 0.75 / height))
    figure.text(
        0.01, 1 - 0.12 / height, "Predicted tyre wear against races the model had not seen",
        color=INK, fontsize=12, weight="bold", va="top",
    )  # fmt: skip
    figure.text(
        0.01, 1 - 0.40 / height,
        "Line and band: median and 80% interval, fitted on earlier races only. "
        "White dots: median of the laps driven. Faint dots: single laps.",
        color=MUTED, fontsize=9, va="top",
    )  # fmt: skip
    options.out.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(options.out, dpi=150)
    print(f"wrote {options.out}")


if __name__ == "__main__":
    main()
