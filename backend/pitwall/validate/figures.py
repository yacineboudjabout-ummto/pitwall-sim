"""Figures of the validation report."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from pitwall.validate.metrics import Mean
from pitwall.validate.summary import RIVALS, Result, strategy_gain, tested

SURFACE, INK, MUTED, GRID = "#14181d", "#e8eaed", "#9aa3ad", "#2a3038"
COMPOUND_COLOURS = {"SOFT": "#e5484d", "MEDIUM": "#d19f00", "HARD": "#b9c0c9"}
ENGINE, SIMPLE = "#3987e5", "#d95926"
STYLE: Any = {
    "font.size": 9, "text.color": INK, "axes.labelcolor": INK, "axes.edgecolor": GRID,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.facecolor": SURFACE,
    "figure.facecolor": SURFACE, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
    "axes.axisbelow": True,
}  # fmt: skip


def titled(figure: Figure, title: str, caption: str) -> None:
    """Title and caption above the panels, in space reserved for them."""
    height = figure.get_figheight()
    engine = figure.get_layout_engine()
    if engine is not None:
        engine.set(rect=(0, 0, 1, 1 - 0.75 / height))  # type: ignore[call-arg]
    figure.text(0.01, 1 - 0.12 / height, title, fontsize=12, weight="bold", va="top")
    figure.text(0.01, 1 - 0.40 / height, caption, color=MUTED, fontsize=9, va="top")


def _save(figure: Figure, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=150)
    plt.close(figure)


def wear_figure(results: Sequence[Result], path: Path) -> None:
    """Predicted against measured wear, one panel per compound."""
    with plt.rc_context(STYLE):
        figure, axes = plt.subplots(1, 3, figsize=(10, 4.4), sharey=True, layout="constrained")
        for axis, compound in zip(axes, COMPOUND_COLOURS, strict=True):
            rows = [w for r in tested(results) for w in r["wear"] if w["compound"] == compound]
            if not rows:
                continue
            x = np.array([w["predicted"] for w in rows])
            y = np.array([w["measured"] for w in rows])
            half = 1.2816 * np.array([w["sd"] for w in rows])
            colour = COMPOUND_COLOURS[compound]
            axis.plot([-0.02, 0.2], [-0.02, 0.2], color=MUTED, linewidth=1)
            axis.errorbar(x, y, xerr=half, fmt="none", ecolor=colour, alpha=0.25, linewidth=1)
            axis.scatter(x, y, s=26, color=colour, edgecolors=SURFACE, linewidths=0.8, zorder=3)
            axis.set_title(f"{compound[0]}  {compound.title()}", loc="left", weight="bold")
            axis.set_xlabel("predicted before the race, s per lap")
            axis.set_xlim(-0.02, 0.2)
            axis.set_ylim(-0.03, 0.2)
        axes[0].set_ylabel("measured in the race, s per lap")
        titled(
            figure,
            "Tyre wear, predicted and measured",
            "One dot per race. Horizontal bars: 80% prediction interval. On the line, the "
            "prediction was exact.",
        )
        _save(figure, path)


def forecast_figure(results: Sequence[Result], path: Path) -> None:
    """Reliability of the podium and points forecasts, for the engine and for the grid alone."""
    cars = [c for r in tested(results) for c in r["forecast"]]
    with plt.rc_context(STYLE):
        figure, axes = plt.subplots(1, 2, figsize=(10, 4.8), sharey=True, layout="constrained")
        for axis, what in zip(axes, ("podium", "points"), strict=True):
            happened = np.array([c[f"got_{what}"] for c in cars], dtype=float)
            axis.plot([0, 1], [0, 1], color=MUTED, linewidth=1)
            for key, colour, label, marker in (
                (what, ENGINE, "engine", "o"),
                (f"grid_{what}", SIMPLE, "grid slot only", "s"),
            ):
                _reliability(
                    axis, np.array([c[key] for c in cars]), happened, colour, label, marker
                )
            axis.set_title(f"{what.title()} finish", loc="left", weight="bold")
            axis.set_xlabel("forecast chance")
            axis.set_xlim(0, 1)
            axis.set_ylim(0, 1)
        axes[0].set_ylabel("share that happened")
        axes[0].legend(loc="upper left", labelcolor=INK)
        titled(
            figure,
            "When the engine says 30%, does it happen 30% of the time?",
            "Forecasts in ten groups of equal size. On the line, the forecast is honest.",
        )
        _save(figure, path)


def _reliability(
    axis: Axes, chance: np.ndarray, happened: np.ndarray, colour: str, label: str, marker: str
) -> None:
    groups = np.array_split(np.argsort(chance, kind="stable"), 10)
    x = [float(chance[g].mean()) for g in groups]
    y = [float(happened[g].mean()) for g in groups]
    axis.plot(x, y, color=colour, linewidth=2, marker=marker, markersize=7, label=label)


def strategy_figure(groups: Mapping[str, Sequence[Result]], path: Path) -> None:
    """Average gain of the engine's plan over each rival, with its 95% interval."""
    with plt.rc_context(STYLE):
        figure, axes = plt.subplots(1, 2, figsize=(10, 3.9), sharey=True, layout="constrained")
        names = list(RIVALS)
        for axis, unit, label in zip(
            axes,
            ("position", "time"),
            ("places gained", "seconds gained over the race"),
            strict=True,
        ):
            axis.axvline(0, color=MUTED, linewidth=1)
            for k, (group, results) in enumerate(groups.items()):
                gains: list[Mean] = [strategy_gain(results, rival, unit) for rival in names]
                y = np.arange(len(names)) + (k - (len(groups) - 1) / 2) * 0.28
                axis.errorbar(
                    [-g.value for g in gains], y, xerr=[1.96 * g.se for g in gains], fmt="os"[k],
                    color=(ENGINE, SIMPLE)[k], markersize=8, linewidth=2, label=group,
                )  # fmt: skip
            axis.set_xlabel(label)
            axis.set_yticks(np.arange(len(names)), [f"against {RIVALS[n]}" for n in names])
            axis.grid(axis="y", visible=False)
        axes[0].invert_yaxis()
        axes[1].legend(loc="best", labelcolor=INK)
        titled(
            figure,
            "Engine's plan against simple plans and the team's own",
            "Judged in the simulator after the race, with the tyre wear and Safety Cars that "
            "happened. Right of zero favours the engine. Bars: 95% interval.",
        )
        _save(figure, path)
