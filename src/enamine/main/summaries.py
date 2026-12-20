"""Supplemental descriptive summaries; the v1 tables remain unchanged."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import validation
from .selection import CONTROL_CONDITION, retained_ids


def rms_ranges(warmup: pd.DataFrame, sensitivity: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for condition in warmup.itertuples(index=False):
        if condition.condition_id == CONTROL_CONDITION:
            continue
        block = sensitivity[sensitivity.condition_id == condition.condition_id]
        valid = block[(block.valid == 1) & np.isfinite(block.rms)]
        lower, upper = valid.rms.min(), valid.rms.max()
        rows.append(
            {
                "condition_id": condition.condition_id,
                "rms": condition.rms,
                "rms_min": lower,
                "rms_max": upper,
                "n_valid": len(valid),
                "n_missing": len(block) - len(valid),
                "baseline_below_min": bool(condition.rms < lower)
                if len(valid)
                else None,
                "reason": "|".join(
                    f"{row.omitted_well}:{row.reason}"
                    for row in block.itertuples(index=False)
                    if row.omitted_well not in set(valid.omitted_well)
                ),
            }
        )
    return pd.DataFrame(rows).sort_values("condition_id", ignore_index=True)


def method_summary(table: pd.DataFrame) -> pd.DataFrame:
    rows = validation.coverage(table)
    for row in rows:
        row["chance_expected_correct"] = row["attempts"] / len(
            validation.CANONICAL_COMPOUNDS
        )
        row["role"] = {
            "count": "count_only",
            "full": "main_profile",
            "no_counts": "sensitivity",
        }[row["method"]]
    return pd.DataFrame(rows)


def method_agreement(table: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for summary in validation.pairwise_methods(table):
        left, right = summary["left"], summary["right"]
        a = table[table.method == left].set_index("condition_id")
        b = table[table.method == right].set_index("condition_id")
        shared = a.index.intersection(b.index)
        rows.append(
            {
                "left": left,
                "right": right,
                "total": summary["total"],
                "same_prediction": int(
                    (a.loc[shared, "predicted"] == b.loc[shared, "predicted"]).sum()
                ),
                "both_correct": summary["both_correct"],
                "only_left_correct": summary[f"only_{left}"],
                "only_right_correct": summary[f"only_{right}"],
                "both_wrong": summary["both_wrong"],
                "has_abstain": summary["has_abstain"],
            }
        )
    return pd.DataFrame(rows)


def density_correlations(
    wells: pd.DataFrame, selection: pd.DataFrame, count_feature: str
) -> pd.DataFrame:
    rows = []
    for name in retained_ids(selection):
        if name == count_feature:
            continue
        r = wells[count_feature].corr(wells[name])
        rows.append(
            {
                "feature_id": name,
                "count_feature": count_feature,
                "n_wells": len(wells),
                "r": r,
                "abs_r_gt_0_5": abs(r) > 0.5,
                "abs_r_gt_0_7": abs(r) > 0.7,
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "feature_id",
            "count_feature",
            "n_wells",
            "r",
            "abs_r_gt_0_5",
            "abs_r_gt_0_7",
        ],
    )


def feature_groups(
    drivers: pd.DataFrame, features: pd.DataFrame, group: str
) -> pd.DataFrame:
    """Sum squared-z contributions by dictionary group, without double counting AGP."""
    groups = sorted(features[group].unique())
    annotated = (
        drivers.merge(
            features[["feature_id", group]], on="feature_id", validate="many_to_one"
        )
        if group not in drivers
        else drivers
    )
    rows = []
    for condition, block in annotated.groupby("condition_id"):
        for name in groups:
            members = block[block[group] == name]
            rank = members.dropna(subset=["rank"]).sort_values("rank")
            leading = rank.iloc[0] if len(rank) else None
            rows.append(
                {
                    "condition_id": condition,
                    group: name,
                    "n_features": len(members),
                    "share": members.share.sum(min_count=1),
                    "mean_z2": members.median_z.pow(2).mean(),
                    "leading_feature": leading.feature_id
                    if leading is not None
                    else "",
                    "leading_z": leading.median_z if leading is not None else np.nan,
                    "limitation": "AGP: актин/Гольджі/мембрана нероздільні"
                    if name == "AGP"
                    else "",
                }
            )
    return pd.DataFrame(rows)
