"""Enamine bonus · profile. Per-feature description of X against its own DMSO.

Rules of Plan C3. Eleven DMSO wells of the same rectangle give the mean, the
median and the sample SD of every measurement. Each EC keeps its three
replicates in the order I, J, K. Direction comes from ``delta``, the distance
between the treated median and the control median. ``median_z`` uses the
control mean, so the two can disagree in sign; such rows carry a reason.

Nothing here selects features, pools features into one score or applies a
reproducibility cut-off: those steps belong to the 4T1 warm-up only.
"""

from __future__ import annotations

import math

import pandas as pd

from .read import BonusInputError

CONTROL = "dmso"
LEVELS = ("EC20", "EC50", "EC80")
REPLICATES = 3
TIE_TOLERANCE = 1e-12
SAMPLE_DDOF = 1
NUCLEI_COUNT = "x001"
CELL_COUNT = "x005"
WELL_COLUMNS = ("well", "condition_id", "compound", "ec", "replicate")
PROFILE_COLUMNS = (
    "ec", "feature_id", "raw_1", "raw_2", "raw_3", "ctrl_mean", "ctrl_sd",
    "median_raw", "delta", "median_z", "direction", "n_same", "reason",
)  # fmt: skip
COUNT_COLUMNS = (
    "condition_id", "n_wells", "nuclei_mean", "nuclei_pct_dmso",
    "cells_mean", "cells_pct_dmso", "comment",
)  # fmt: skip


def feature_columns(wells: pd.DataFrame) -> list[str]:
    return [name for name in wells.columns if name not in WELL_COLUMNS]


def _control(wells: pd.DataFrame) -> pd.DataFrame:
    control = wells[wells["condition_id"] == CONTROL]
    if len(control) <= SAMPLE_DDOF:
        raise BonusInputError(f"Need at least two DMSO wells, got {len(control)}")
    return control


def _treated(wells: pd.DataFrame, ec: str) -> pd.DataFrame:
    treated = wells[wells["ec"] == ec].sort_values("replicate")
    if len(treated) != REPLICATES:
        raise BonusInputError(
            f"{ec}: expected {REPLICATES} replicates, got {len(treated)}"
        )
    return treated


def _direction(delta: float, tolerance: float) -> str:
    if abs(delta) <= tolerance:
        return "flat"
    return "up" if delta > 0 else "down"


def _n_same(raw: list[float], center: float, direction: str, tolerance: float) -> int:
    if direction == "up":
        return sum(value - center > tolerance for value in raw)
    if direction == "down":
        return sum(center - value > tolerance for value in raw)
    return sum(abs(value - center) <= tolerance for value in raw)


def _row(
    ec: str, feature: str, raw: list[float], control: pd.Series, tolerance: float
) -> dict[str, object]:
    ctrl_mean = float(control.mean())
    ctrl_sd = float(control.std(ddof=SAMPLE_DDOF))
    ctrl_median = float(control.median())
    median_raw = float(pd.Series(raw).median())
    delta = median_raw - ctrl_median
    direction = _direction(delta, tolerance)

    reasons = []
    if ctrl_sd <= tolerance:
        median_z = math.nan
        reasons.append("ctrl_sd=0: median_z undefined, delta kept")
    else:
        median_z = (median_raw - ctrl_mean) / ctrl_sd
        if direction != "flat" and median_z * delta < 0:
            reasons.append(
                "median_z and delta differ in sign: z is centred on the control "
                "mean, delta on the control median"
            )
    return {
        "ec": ec,
        "feature_id": feature,
        "raw_1": raw[0],
        "raw_2": raw[1],
        "raw_3": raw[2],
        "ctrl_mean": ctrl_mean,
        "ctrl_sd": ctrl_sd,
        "median_raw": median_raw,
        "delta": delta,
        "median_z": median_z,
        "direction": direction,
        "n_same": _n_same(raw, ctrl_median, direction, tolerance),
        "reason": "; ".join(reasons),
    }


def summarize(wells: pd.DataFrame, tolerance: float = TIE_TOLERANCE) -> pd.DataFrame:
    """Return ``bonus/x_profiles.csv``: one row per EC and measurement."""
    control = _control(wells)
    features = feature_columns(wells)
    rows = []
    for ec in LEVELS:
        treated = _treated(wells, ec)
        for feature in features:
            raw = [float(value) for value in treated[feature]]
            rows.append(_row(ec, feature, raw, control[feature], tolerance))
    return pd.DataFrame.from_records(rows, columns=list(PROFILE_COLUMNS))


def _percent(mean: float, control_mean: float) -> float:
    if control_mean == 0:
        return math.nan
    return 100 * mean / control_mean


def count_summary(wells: pd.DataFrame) -> pd.DataFrame:
    """Return ``bonus/x_counts.csv``: nuclei and cells kept as two counters."""
    control = _control(wells)
    nuclei_control = float(control[NUCLEI_COUNT].mean())
    cells_control = float(control[CELL_COUNT].mean())
    notes = []
    if wells[NUCLEI_COUNT].equals(wells[CELL_COUNT]):
        notes.append(
            "x001 and x005 identical in all scoped wells; not independent counters"
        )
    if nuclei_control == 0:
        notes.append("DMSO nuclei count mean is 0: nuclei percentage undefined")
    if cells_control == 0:
        notes.append("DMSO cell count mean is 0: cells percentage undefined")

    groups = [(CONTROL, control)]
    groups += [(f"x_{ec.lower()}", _treated(wells, ec)) for ec in LEVELS]
    rows = []
    for condition, group in groups:
        nuclei_mean = float(group[NUCLEI_COUNT].mean())
        cells_mean = float(group[CELL_COUNT].mean())
        rows.append(
            {
                "condition_id": condition,
                "n_wells": len(group),
                "nuclei_mean": nuclei_mean,
                "nuclei_pct_dmso": _percent(nuclei_mean, nuclei_control),
                "cells_mean": cells_mean,
                "cells_pct_dmso": _percent(cells_mean, cells_control),
                "comment": "; ".join(notes),
            }
        )
    return pd.DataFrame.from_records(rows, columns=list(COUNT_COLUMNS))
