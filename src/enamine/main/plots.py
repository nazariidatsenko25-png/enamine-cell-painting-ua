"""B4 · four figures for the defence, each with its own limitation.

Matplotlib runs on the Agg backend, so nothing here needs a display. Captions
and limitations are written in Ukrainian next to every panel and returned as
text for the slides and the demo.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import TwoSlopeNorm
from matplotlib.patches import Patch

from .effects import LEVELS
from .validation import confusion

CONTROL_CONDITION = "dmso"
STATUS_COLOURS = {"correct": "#2f7d4f", "wrong": "#b23a3a", "abstain": "#9a9a9a"}
HEATMAP_CLIP = 6.0
DOSE_CAPTION = "Рис. 1. Сила ефекту (RMS профілю в одиницях SD контролю) і частка клітин відносно DMSO на трьох рівнях EC. Смуга — розкид за чотирьох варіантів контролю, пунктир — RMS самого DMSO."
DOSE_LIMIT = "Обмеження: три рівні не відновлюють неперервну криву доза-відповідь. Смуга чутливості до вибору контролю не є статистичною невизначеністю, а EC20/EC50/EC90 походять з окремого тесту життєздатності і не є рівними фізичними дозами."
PROFILES_CAPTION = "Рис. 2. Теплова карта медіанних z-профілів: рядки — умови, стовпці — ознаки, згруповані за каналом і об'єктом. Нуль — центр DMSO, шкала спільна для всієї карти."
PROFILES_LIMIT = "Обмеження: медіана приховує розкид чотирьох повторів, а насичення кольору обрізає найбільші значення. Повні числа — у drivers.csv."
OVERLAP_CAPTION = "Рис. 3. Збіг провідних ознак для пар речовин на одному EC: Жаккар для K=10 і K=5 та частка однакових знаків на перетині."
OVERLAP_LIMIT = "Обмеження: ранг залежить від K, а спільна ознака може змінюватися в протилежних напрямках. Порожній перетин лишає узгодження знаків невизначеним."
VALIDATION_CAPTION = "Рис. 4. Перенос між рівнями EC: 12 спроб на метод. Орієнтир випадкового вибору — 3/12; no_counts є перевіркою чутливості full."
VALIDATION_LIMIT = "Обмеження: оцінка стосується переносу між EC одного планшета. Технічні повтори і спільні навчальні частини не дають підстав вважати 48 лунок незалежними спостереженнями."
CAPTIONS = {
    "dose": (DOSE_CAPTION, DOSE_LIMIT),
    "profiles": (PROFILES_CAPTION, PROFILES_LIMIT),
    "overlap": (OVERLAP_CAPTION, OVERLAP_LIMIT),
    "validation": (VALIDATION_CAPTION, VALIDATION_LIMIT),
}


def _save(fig: plt.Figure, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def _caption(fig: plt.Figure, key: str) -> None:
    title, limit = CAPTIONS[key]
    # Anchor the second line to the measured bottom of the first text block.
    caption = fig.text(0.01, -0.02, title, ha="left", va="top", fontsize=9, wrap=True)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    bottom = (
        caption.get_window_extent(renderer).transformed(fig.transFigure.inverted()).y0
    )
    fig.text(
        0.01,
        bottom - 0.025,
        limit,
        ha="left",
        va="top",
        fontsize=8,
        color="#444444",
        wrap=True,
    )


def dose_figure(
    dose: pd.DataFrame,
    warmup: pd.DataFrame,
    sensitivity: pd.DataFrame,
    path: Path,
) -> Path:
    """Four panels: RMS with the control-sensitivity band and the cell count."""
    compounds = dose["compound"].tolist()
    table = warmup.copy()
    table["ec"] = table["ec"].fillna("").astype(str).str.upper()
    control = table[table["condition_id"] == CONTROL_CONDITION]
    control_rms = float(control["rms"].iloc[0]) if not control.empty else float("nan")
    bounds = sensitivity.groupby("condition_id")["rms"].agg(["min", "max"])

    rows = int(np.ceil(len(compounds) / 2)) or 1
    fig, axes = plt.subplots(rows, 2, figsize=(11, 3.1 * rows), sharex=True)
    axes = np.atleast_1d(axes).ravel()
    for axis, compound in zip(axes, compounds, strict=False):
        block = table[table["compound"].astype(str) == compound].set_index("ec")
        values, lower, upper, counts, weak = [], [], [], [], []
        for level in LEVELS:
            if level in block.index:
                condition = str(block.at[level, "condition_id"])
                values.append(float(block.at[level, "rms"]))
                counts.append(float(block.at[level, "count_pct_dmso"]))
                weak.append(str(block.at[level, "signal"]) != "signal")
                if condition in bounds.index:
                    lower.append(float(bounds.at[condition, "min"]))
                    upper.append(float(bounds.at[condition, "max"]))
                else:
                    lower.append(np.nan)
                    upper.append(np.nan)
            else:
                values.append(np.nan)
                counts.append(np.nan)
                weak.append(True)
                lower.append(np.nan)
                upper.append(np.nan)
        x = np.arange(len(LEVELS))
        axis.fill_between(
            x, lower, upper, color="#6a8caf", alpha=0.25, label="розкид контролю"
        )
        axis.plot(x, values, color="#1f4e79", marker="o", label="RMS")
        for position, (value, is_weak) in enumerate(zip(values, weak, strict=True)):
            if is_weak and np.isfinite(value):
                axis.plot(
                    position,
                    value,
                    marker="o",
                    markersize=11,
                    markerfacecolor="none",
                    markeredgecolor="#b23a3a",
                    linestyle="none",
                )
        if np.isfinite(control_rms):
            axis.axhline(control_rms, color="#888888", linestyle="--", linewidth=1)
        axis.set_xticks(x, LEVELS)
        axis.set_ylabel("RMS, SD контролю")
        axis.set_title(compound, fontsize=10)
        twin = axis.twinx()
        twin.plot(
            x, counts, color="#c06a1f", marker="s", linestyle=":", label="% клітин"
        )
        twin.set_ylabel("% клітин від DMSO", color="#c06a1f")
        twin.tick_params(axis="y", colors="#c06a1f")
    for axis in axes[len(compounds) :]:
        axis.axis("off")
    handles = [
        plt.Line2D([], [], color="#1f4e79", marker="o", label="RMS"),
        plt.Line2D(
            [],
            [],
            color="#c06a1f",
            marker="s",
            linestyle=":",
            label="% клітин від DMSO",
        ),
        plt.Line2D(
            [],
            [],
            color="#b23a3a",
            marker="o",
            markerfacecolor="none",
            linestyle="none",
            label="слабка відтворюваність",
        ),
        Patch(
            facecolor="#6a8caf",
            alpha=0.25,
            label="розкид за виключення однієї лунки DMSO",
        ),
        plt.Line2D([], [], color="#888888", linestyle="--", label="RMS DMSO"),
    ]
    fig.legend(
        handles=handles,
        loc="upper center",
        ncols=3,
        frameon=False,
        bbox_to_anchor=(0.5, 1.06),
    )
    _caption(fig, "dose")
    fig.tight_layout()
    return _save(fig, path)


def profiles_figure(profiles: pd.DataFrame, features: pd.DataFrame, path: Path) -> Path:
    """Heatmap of every retained feature, grouped by channel and object."""
    table = profiles.copy()
    if "condition_id" in table.columns:
        table = table.set_index("condition_id")
    meta = features.set_index("feature_id")
    ordered = sorted(
        [name for name in table.columns if name in meta.index],
        key=lambda name: (
            str(meta.at[name, "channel"]),
            str(meta.at[name, "object"]),
            name,
        ),
    )
    table = table[ordered]
    values = table.to_numpy(dtype=float)
    clipped = int(np.sum(np.abs(values) > HEATMAP_CLIP))
    norm = TwoSlopeNorm(vmin=-HEATMAP_CLIP, vcenter=0.0, vmax=HEATMAP_CLIP)

    fig, axis = plt.subplots(figsize=(max(9.0, len(ordered) * 0.12), 4.4))
    image = axis.imshow(
        np.clip(values, -HEATMAP_CLIP, HEATMAP_CLIP),
        aspect="auto",
        cmap="RdBu_r",
        norm=norm,
        interpolation="nearest",
    )
    axis.set_yticks(range(len(table.index)), list(table.index), fontsize=8)
    strongest = sorted(
        ordered, key=lambda name: (-float(np.nanmax(np.abs(table[name]))), name)
    )[:10]
    positions = [ordered.index(name) for name in strongest]
    axis.set_xticks(positions, strongest, rotation=90, fontsize=7)
    boundaries, last = [], None
    for position, name in enumerate(ordered):
        channel = str(meta.at[name, "channel"])
        if last is not None and channel != last:
            boundaries.append(position - 0.5)
        last = channel
    for line in boundaries:
        axis.axvline(line, color="#333333", linewidth=0.8)
    bar = fig.colorbar(image, ax=axis, pad=0.01)
    bar.set_label("медіанний z")
    axis.set_title(
        f"Медіанні профілі, {len(ordered)} ознак, обрізано значень: {clipped}",
        fontsize=10,
    )
    _caption(fig, "profiles")
    fig.tight_layout()
    return _save(fig, path)


def overlap_figure(overlap: pd.DataFrame, path: Path) -> Path:
    """Jaccard bars per pair with the sign agreement drawn on top."""
    levels = [level for level in LEVELS if level in set(overlap["ec"])]
    ks = sorted({int(value) for value in overlap["k"]}, reverse=True)
    fig, axes = plt.subplots(
        len(ks), len(levels), figsize=(4.2 * len(levels), 3.0 * len(ks)), squeeze=False
    )
    for row, k in enumerate(ks):
        for column, level in enumerate(levels):
            axis = axes[row][column]
            block = overlap[(overlap["k"] == k) & (overlap["ec"] == level)]
            labels = [
                f"{str(a).replace('Cmpd ', 'C')}·{str(b).replace('Cmpd ', 'C')}"
                for a, b in zip(block["compound_a"], block["compound_b"], strict=True)
            ]
            x = np.arange(len(block))
            jaccard = block["jaccard"].astype(float).to_numpy()
            axis.bar(x, np.nan_to_num(jaccard), color="#5b8fb9", width=0.62)
            agreement = block["sign_agreement"].astype(float).to_numpy()
            axis.plot(
                x,
                agreement,
                color="#b2562f",
                marker="D",
                linestyle="none",
                markersize=6,
            )
            for position, (value, note) in enumerate(
                zip(agreement, block["reason"], strict=True)
            ):
                if not np.isfinite(value):
                    axis.text(
                        position, 0.02, "NA", ha="center", fontsize=7, color="#b2562f"
                    )
                if "nearest_count_pair" in str(note):
                    axis.text(
                        position,
                        -0.14,
                        "≈клітин",
                        ha="center",
                        fontsize=7,
                        color="#444444",
                    )
            axis.set_xticks(x, labels, rotation=45, fontsize=7, ha="right")
            axis.set_ylim(-0.2, 1.24)
            axis.set_title(f"{level}, K={k}", fontsize=10)
            if column == 0:
                axis.set_ylabel("Жаккар / частка знаків")
            common = block["n_common"].astype(int).sum()
            axis.text(
                0.02,
                0.96,
                f"спільних ID: {common}",
                transform=axis.transAxes,
                ha="left",
                va="top",
                fontsize=7,
                color="#444444",
            )
    handles = [
        Patch(facecolor="#5b8fb9", label="Жаккар топ-K"),
        plt.Line2D(
            [],
            [],
            color="#b2562f",
            marker="D",
            linestyle="none",
            label="частка однакових знаків",
        ),
    ]
    fig.legend(
        handles=handles,
        loc="upper center",
        ncols=2,
        frameon=False,
        bbox_to_anchor=(0.5, 1.04),
    )
    _caption(fig, "overlap")
    fig.tight_layout()
    return _save(fig, path)


def validation_figure(validation: pd.DataFrame, path: Path) -> Path:
    """Grid of every attempt plus one confusion matrix per method."""
    methods = sorted(set(validation["method"].astype(str)))
    conditions = sorted(set(validation["condition_id"].astype(str)))
    grid = np.zeros((len(conditions), len(methods)))
    labels = np.empty((len(conditions), len(methods)), dtype=object)
    table = validation.set_index(["method", "condition_id"])
    order = {"correct": 1.0, "wrong": 2.0, "abstain": 3.0}
    for row, condition in enumerate(conditions):
        for column, method in enumerate(methods):
            key = (method, condition)
            status = str(table.at[key, "status"]) if key in table.index else "abstain"
            grid[row][column] = order.get(status, 3.0)
            labels[row][column] = (
                "" if status == "abstain" else str(table.at[key, "predicted"])
            )

    matrix = confusion(validation)
    truths = [name for name in matrix.columns[2:] if name != "abstain"]
    fig = plt.figure(figsize=(12.5, 4.6))
    spec = fig.add_gridspec(
        1, 1 + len(methods), width_ratios=[1.25, *[1] * len(methods)]
    )
    axis = fig.add_subplot(spec[0, 0])
    colours = [
        "#ffffff",
        STATUS_COLOURS["correct"],
        STATUS_COLOURS["wrong"],
        STATUS_COLOURS["abstain"],
    ]
    axis.imshow(
        grid,
        aspect="auto",
        cmap=matplotlib.colors.ListedColormap(colours),
        vmin=0,
        vmax=3,
    )
    axis.set_xticks(range(len(methods)), methods, fontsize=8)
    axis.set_yticks(range(len(conditions)), conditions, fontsize=7)
    for row in range(len(conditions)):
        for column in range(len(methods)):
            text = labels[row][column] or "відмова"
            axis.text(
                column,
                row,
                str(text).replace("Cmpd ", "C"),
                ha="center",
                va="center",
                fontsize=6,
                color="white",
            )
    axis.set_title("12 спроб на метод", fontsize=10)

    for position, method in enumerate(methods):
        cell = fig.add_subplot(spec[0, position + 1])
        block = matrix[matrix["method"] == method].set_index("truth")
        numbers = block[[*truths, "abstain"]].to_numpy(dtype=float)
        cell.imshow(numbers, cmap="Blues", vmin=0, vmax=max(4.0, float(numbers.max())))
        cell.set_xticks(
            range(numbers.shape[1]),
            [str(name).replace("Cmpd ", "C") for name in [*truths, "відмова"]],
            rotation=45,
            fontsize=7,
            ha="right",
        )
        cell.set_yticks(
            range(len(block.index)),
            [str(name).replace("Cmpd ", "C") for name in block.index],
            fontsize=7,
        )
        for row in range(numbers.shape[0]):
            for column in range(numbers.shape[1]):
                cell.text(
                    column,
                    row,
                    int(numbers[row][column]),
                    ha="center",
                    va="center",
                    fontsize=8,
                    color="#222222",
                )
        correct = int(sum(numbers[index][index] for index in range(len(block.index))))
        cell.set_title(f"{method}: {correct}/12 (орієнтир 3/12)", fontsize=9)
    handles = [
        Patch(
            facecolor=colour,
            label={"correct": "правильно", "wrong": "помилка", "abstain": "відмова"}[
                name
            ],
        )
        for name, colour in STATUS_COLOURS.items()
    ]
    fig.legend(
        handles=handles,
        loc="upper center",
        ncols=3,
        frameon=False,
        bbox_to_anchor=(0.5, 1.07),
    )
    _caption(fig, "validation")
    fig.tight_layout()
    return _save(fig, path)


def build_figures(
    directory: Path,
    *,
    dose: pd.DataFrame,
    warmup: pd.DataFrame,
    sensitivity: pd.DataFrame,
    profiles: pd.DataFrame,
    features: pd.DataFrame,
    overlap: pd.DataFrame,
    validation: pd.DataFrame,
) -> list[Path]:
    """Write the four required PNG files and the caption text beside them."""
    directory.mkdir(parents=True, exist_ok=True)
    paths = [
        dose_figure(dose, warmup, sensitivity, directory / "dose.png"),
        profiles_figure(profiles, features, directory / "profiles.png"),
        overlap_figure(overlap, directory / "overlap.png"),
        validation_figure(validation, directory / "validation.png"),
    ]
    captions = {
        name: {"caption": text, "limitation": limit}
        for name, (text, limit) in CAPTIONS.items()
    }
    notes = directory / "captions.json"
    notes.write_text(
        json.dumps(captions, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    paths.append(notes)
    return paths
