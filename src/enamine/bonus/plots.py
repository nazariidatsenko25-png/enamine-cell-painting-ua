"""Enamine bonus · plots. One static figure of the X profile.

Left: all 19 measurements at three EC levels as ``median_z`` against the eleven
DMSO wells; a cell carries a ring when fewer than three replicates lie on the side
of the control shown by its sign. Top right: nuclei count as a share of DMSO.
Bottom right: the three replicates of the chosen measurements, in control SD
units, so replicate spread is visible next to the summary.

The figure describes the phenotype only. It carries no class and no mechanism.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.colors import LinearSegmentedColormap, Normalize

from .profile import LEVELS
from .read import BonusInputError

DEFAULT_DECISIVE = ("x002", "x003", "x004", "x006")
EXPECTED_ROWS = 57
Z_CLIP = 3.0
FULL_REPLICATES = 3
DPI = 160
FIGURE_SIZE = (12.0, 8.5)
DOWN, MIDDLE, UP = "#257de0", "#e9e9e7", "#ec4647"
INK, MUTED, GRID = "#1f1f1e", "#6b6b68", "#d9d9d6"
DOSE_COLOURS = {"EC20": "#84b9f3", "EC50": "#338ced", "EC80": "#0f4a96"}
LIGHT_TEXT_ABOVE = 0.6
REPLICATE_COLUMNS = ("raw_1", "raw_2", "raw_3")
SOFTWARE = "enamine.bonus.plots"


def _check(profiles: pd.DataFrame, decisive: tuple[str, ...]) -> None:
    if (
        len(profiles) != EXPECTED_ROWS
        or profiles.duplicated(["ec", "feature_id"]).any()
    ):
        raise BonusInputError(
            f"figure needs {EXPECTED_ROWS} unique ec + feature_id rows, got {len(profiles)}"
        )
    unknown = sorted(set(decisive) - set(profiles["feature_id"]))
    if unknown:
        raise BonusInputError(f"figure: unknown measurement {', '.join(unknown)}")


def _heatmap(axis: Axes, profiles: pd.DataFrame, labels: dict[str, str]) -> None:
    z = profiles.pivot(index="feature_id", columns="ec", values="median_z")[
        list(LEVELS)
    ]
    same = profiles.pivot(index="feature_id", columns="ec", values="n_same")[
        list(LEVELS)
    ]
    colours = LinearSegmentedColormap.from_list("x", [DOWN, MIDDLE, UP])
    values = z.to_numpy(dtype=float)
    axis.imshow(values, cmap=colours, norm=Normalize(-Z_CLIP, Z_CLIP), aspect="auto")
    for row, column in np.ndindex(values.shape):
        value = values[row, column]
        label = "n/a" if np.isnan(value) else f"{value:+.1f}"
        strong = not np.isnan(value) and abs(value) >= Z_CLIP * LIGHT_TEXT_ABOVE
        axis.text(column, row, label, ha="center", va="center", fontsize=8,
                  color="white" if strong else INK)  # fmt: skip
        if same.iat[row, column] < FULL_REPLICATES:
            axis.scatter(column + 0.4, row - 0.3, s=22, facecolor="white", edgecolor=INK,
                         linewidth=0.9, zorder=3)  # fmt: skip
    axis.set_xticks(range(len(LEVELS)), LEVELS)
    names = [f"{labels[name]}  {name}" if name in labels else name for name in z.index]
    axis.set_yticks(range(len(z.index)), names, fontsize=8)
    axis.set_xticks(np.arange(-0.5, len(LEVELS)), minor=True)
    axis.set_yticks(np.arange(-0.5, len(z.index)), minor=True)
    axis.grid(which="minor", color="white", linewidth=2)
    axis.tick_params(which="both", length=0)
    axis.set_title(
        f"median z against DMSO (colour clipped at ±{Z_CLIP:g});\n"
        "○ fewer than 3 of 3 replicates on that side",
        fontsize=9, loc="left", color=INK,
    )  # fmt: skip
    for spine in axis.spines.values():
        spine.set_visible(False)


def _counts(axis: Axes, counts: pd.DataFrame) -> None:
    by_condition = counts.set_index("condition_id")["nuclei_pct_dmso"]
    shares = [float(by_condition[f"x_{level.lower()}"]) for level in LEVELS]
    bars = axis.bar(list(LEVELS), shares, width=0.5,
                    color=[DOSE_COLOURS[level] for level in LEVELS])  # fmt: skip
    axis.bar_label(
        bars, labels=[f"{share:.1f}%" for share in shares], fontsize=8, color=INK
    )
    axis.axhline(100.0, color=MUTED, linewidth=1, linestyle="--")
    axis.text(len(LEVELS) - 0.55, 100.0, "DMSO", ha="right", va="bottom", fontsize=8,
              color=MUTED)  # fmt: skip
    axis.set_ylim(0, max(115.0, max(shares) * 1.1))
    note = (
        " (x001 = x005 for all wells)"
        if counts["comment"].str.contains("identical").all()
        else " (x001)"
    )
    axis.set_title(
        "nuclei count, % of DMSO mean" + note, fontsize=9, loc="left", color=INK
    )
    _quiet(axis)


def _replicates(axis: Axes, profiles: pd.DataFrame, decisive: tuple[str, ...]) -> None:
    offsets = np.linspace(-0.25, 0.25, len(LEVELS))
    axis.axhspan(-1, 1, color=GRID, alpha=0.6, linewidth=0)
    axis.axhline(0, color=MUTED, linewidth=1)
    for position, feature in enumerate(decisive):
        rows = profiles[profiles["feature_id"] == feature].set_index("ec")
        for offset, level in zip(offsets, LEVELS, strict=True):
            row = rows.loc[level]
            if not row["ctrl_sd"] > 0:
                continue
            z = [
                (row[name] - row["ctrl_mean"]) / row["ctrl_sd"]
                for name in REPLICATE_COLUMNS
            ]
            axis.scatter([position + offset] * len(z), z, s=34, color=DOSE_COLOURS[level],
                         edgecolor="white", linewidth=1, zorder=3,
                         label=level if position == 0 else None)  # fmt: skip
    axis.set_xticks(range(len(decisive)), decisive)
    axis.set_title("each replicate, in control SD units (band: control mean ± 1 SD)",
                   fontsize=9, loc="left", color=INK)  # fmt: skip
    axis.legend(frameon=False, fontsize=8, ncols=len(LEVELS), loc="upper left")
    _quiet(axis)


def _quiet(axis: Axes) -> None:
    for side in ("top", "right"):
        axis.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        axis.spines[side].set_color(GRID)
    axis.tick_params(colors=MUTED, labelsize=8, length=0)
    axis.grid(axis="y", color=GRID, linewidth=0.6)
    axis.set_axisbelow(True)


def plot_x(
    profiles: pd.DataFrame,
    counts: pd.DataFrame,
    target: Path,
    *,
    decisive: tuple[str, ...] = DEFAULT_DECISIVE,
    labels: dict[str, str] | None = None,
) -> Path:
    """Write ``figures/x.png`` and return its path. Inputs are left untouched."""
    _check(profiles, decisive)
    figure = plt.figure(figsize=FIGURE_SIZE, layout="constrained")
    try:
        grid = figure.add_gridspec(
            2, 2, width_ratios=(1.0, 1.25), height_ratios=(1.0, 1.6)
        )
        _heatmap(figure.add_subplot(grid[:, 0]), profiles, labels or {})
        _counts(figure.add_subplot(grid[0, 1]), counts)
        _replicates(figure.add_subplot(grid[1, 1]), profiles, decisive)
        figure.suptitle("Compound X on MDA-MB-231: 19 measurements, 3 EC levels, 11 DMSO wells",
                        fontsize=11, x=0.01, ha="left", color=INK)  # fmt: skip
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(target, dpi=DPI, metadata={"Software": SOFTWARE})
    finally:
        plt.close(figure)
    return Path(target)
