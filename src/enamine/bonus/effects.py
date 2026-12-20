"""Enamine bonus · effects. Descriptive size of the change of X against DMSO.

Every number is a description of the 20 wells H14-L17 and nothing else: the
change of the replicate median against the DMSO median, the range of the three
replicates, a z against the DMSO mean and sample SD, and how many replicates
leave the minimum-maximum range of the 11 DMSO wells. Two checks look at the
position on the plate, one at the choice of controls. They cannot separate dose
from column (each dose occupies its own column) and decide nothing.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .profile import CONTROL, LEVELS, feature_columns

EFFECT_COLUMNS = (
    "ec", "feature_id", "median_pct", "min_pct", "max_pct", "mean_pct", "z",
    "n_above_max", "n_below_min", "same_column_pct", "paired_row_pct",
    "loo_min_pct", "loo_max_pct",
)  # fmt: skip
PAIRED_ROW = ("I14", "J14", "K14")
COLUMN_CONTROLS = ("H", "L")


def _pct(value: pd.Series | float, centre: float) -> pd.Series | float:
    return 100 * (value / centre - 1)


def x_effects(wells: pd.DataFrame) -> pd.DataFrame:
    """Return ``bonus/x_effects.csv``: one row per EC level and measurement."""
    indexed = wells.set_index("well")
    control = indexed[indexed["condition_id"] == CONTROL]
    features = feature_columns(wells)
    rows = []
    for ec in LEVELS:
        treated = indexed[indexed["ec"] == ec].sort_index()
        column = treated.index[0][1:]
        neighbours = control.loc[[f"{row}{column}" for row in COLUMN_CONTROLS]]
        row_controls = control.loc[list(PAIRED_ROW)]
        for name in features:
            centre = float(control[name].median())
            values = treated[name].to_numpy(dtype=float)
            change = _pct(values, centre)
            kept = [
                float(_pct(np.median(values), float(control[name].drop(well).median())))
                for well in control.index
            ]
            sd = float(control[name].std(ddof=1))
            rows.append(
                {
                    "ec": ec,
                    "feature_id": name,
                    "median_pct": float(np.median(change)),
                    "min_pct": float(change.min()),
                    "max_pct": float(change.max()),
                    "mean_pct": float(_pct(values.mean(), float(control[name].mean()))),
                    "z": (float(np.median(values)) - float(control[name].mean())) / sd
                    if sd > 0
                    else float("nan"),
                    "n_above_max": int((values > control[name].max()).sum()),
                    "n_below_min": int((values < control[name].min()).sum()),
                    "same_column_pct": float(
                        _pct(np.median(values), float(neighbours[name].median()))
                    ),
                    "paired_row_pct": float(
                        np.median(
                            100 * (values / row_controls[name].to_numpy(float) - 1)
                        )
                    ),
                    "loo_min_pct": min(kept),
                    "loo_max_pct": max(kept),
                }
            )
    return pd.DataFrame.from_records(rows, columns=list(EFFECT_COLUMNS))
