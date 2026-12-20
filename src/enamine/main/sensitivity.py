"""B1 · how much the effect order depends on a single control well.

The selection mask of Plan A is fixed. Only the centre and the SD of the
normalisation are rebuilt from three control wells at a time, then z, the
medians and the RMS are recomputed. Classification is untouched. The result is
a sensitivity range, not a confidence interval.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from .effects import LEVELS
from .selection import CONTROL_CONDITION, Rules, control_mask, retained_ids, rms

SENSITIVITY_COLUMNS = ("condition_id", "omitted_well", "rms", "valid", "reason")
TIE_TOLERANCE = 1e-12


def evaluate_controls(
    wells: pd.DataFrame,
    selection: pd.DataFrame,
    *,
    controls: Sequence[str] | None = None,
    rules: Rules | None = None,
) -> pd.DataFrame:
    """RMS of every treated condition with one control well left out in turn."""
    rules = rules or Rules()
    kept = retained_ids(selection)
    if not kept:
        raise ValueError("selection keeps no feature, cannot test control sensitivity")
    control_rows = wells[control_mask(wells, controls)]
    control_wells = sorted(control_rows["well"].astype(str))
    if len(control_wells) < 2:
        raise ValueError("control sensitivity needs at least two control wells")
    treated = wells[wells["condition_id"].astype(str) != CONTROL_CONDITION]

    rows: list[dict[str, object]] = []
    for omitted in control_wells:
        subset = control_rows[control_rows["well"].astype(str) != omitted][kept].astype(
            "float64"
        )
        mean = subset.mean()
        sd = subset.std(ddof=rules.ddof)
        zero = [
            name for name in kept if float(sd[name]) == 0.0 or not np.isfinite(sd[name])
        ]
        reason = "zero_sd=" + "|".join(zero[:5]) if zero else ""
        for condition, block in treated.groupby("condition_id", sort=True):
            if zero:
                rows.append(
                    {
                        "condition_id": condition,
                        "omitted_well": omitted,
                        "rms": float("nan"),
                        "valid": 0,
                        "reason": reason,
                    }
                )
                continue
            z = (block[kept].astype("float64") - mean) / sd
            rows.append(
                {
                    "condition_id": condition,
                    "omitted_well": omitted,
                    "rms": rms(z.median()),
                    "valid": 1,
                    "reason": "",
                }
            )
    out = pd.DataFrame(rows, columns=list(SENSITIVITY_COLUMNS))
    return out.sort_values(["condition_id", "omitted_well"], ignore_index=True)


def _signs(
    values: dict[str, float], tolerance: float
) -> tuple[float, float, float] | None:
    """Signs of R50-R20, R90-R50 and R90-R20, ties kept as zero."""
    try:
        low, mid, high = (values[level] for level in LEVELS)
    except KeyError:
        return None
    if not all(np.isfinite(value) for value in (low, mid, high)):
        return None
    out = []
    for difference in (mid - low, high - mid, high - low):
        out.append(0.0 if abs(difference) <= tolerance else float(np.sign(difference)))
    return out[0], out[1], out[2]


def order_summary(
    sensitivity: pd.DataFrame,
    baseline: pd.DataFrame,
    *,
    tie_tolerance: float = TIE_TOLERANCE,
) -> list[dict[str, object]]:
    """Per compound, how many of the four omissions keep the EC order.

    ``unchanged + changed + unknown`` is always four, one per control well.
    """
    labels = baseline.set_index("condition_id")
    treated = labels[labels.index != CONTROL_CONDITION]
    compounds = sorted(treated["compound"].astype(str).unique())
    level_of = {str(index): str(row["ec"]).upper() for index, row in treated.iterrows()}
    compound_of = {
        str(index): str(row["compound"]) for index, row in treated.iterrows()
    }
    base_rms = {str(index): float(row["rms"]) for index, row in treated.iterrows()}

    table = sensitivity.copy()
    table["condition_id"] = table["condition_id"].astype(str)
    wells = sorted(table["omitted_well"].astype(str).unique())

    out: list[dict[str, object]] = []
    for compound in compounds:
        conditions = [name for name, value in compound_of.items() if value == compound]
        reference = _signs(
            {level_of[name]: base_rms[name] for name in conditions}, tie_tolerance
        )
        counts = {"unchanged": 0, "changed": 0, "unknown": 0}
        for omitted in wells:
            block = table[table["omitted_well"].astype(str) == omitted]
            values: dict[str, float] = {}
            for name in conditions:
                found = block[block["condition_id"] == name]
                values[level_of[name]] = (
                    float(found["rms"].iloc[0]) if not found.empty else float("nan")
                )
            current = _signs(values, tie_tolerance)
            if reference is None or current is None:
                counts["unknown"] += 1
            elif current == reference:
                counts["unchanged"] += 1
            else:
                counts["changed"] += 1
        out.append({"compound": compound, **counts})
    return out
