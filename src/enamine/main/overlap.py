"""B2 · do two compounds move the same features in the same direction.

A shared rank says the same measurement changed, nothing more: the same
feature can move in opposite directions, and the rank itself depends on K.
Thirty-six rows are six pairs on three levels at two values of K, not
thirty-six independent comparisons.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import combinations

import numpy as np
import pandas as pd

from .selection import pearson

LEVELS = ("EC20", "EC50", "EC90")
CONTROL_CONDITION = "dmso"
OVERLAP_COLUMNS = (
    "ec",
    "compound_a",
    "compound_b",
    "k",
    "common_ids",
    "n_common",
    "n_union",
    "jaccard",
    "sign_agreement",
    "profile_r",
    "reason",
)


def top_features(profile: pd.Series, top_k: int) -> tuple[str, ...]:
    """Up to ``top_k`` leading non-zero coordinates, ties resolved by id."""
    values = profile.astype("float64")
    non_zero = [
        name
        for name in values.index
        if values[name] != 0.0 and np.isfinite(values[name])
    ]
    ordered = sorted(non_zero, key=lambda name: (-abs(float(values[name])), name))
    return tuple(ordered[:top_k])


def parse_condition(condition_id: str) -> tuple[str, str]:
    """Split ``cmpd2_ec20`` into the compound key and the upper-case level."""
    text = str(condition_id)
    if "_" not in text:
        return text, ""
    head, _, tail = text.rpartition("_")
    return head, tail.upper()


def condition_labels(
    profiles: pd.DataFrame, warmup: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Map every condition to a readable compound name and its EC level."""
    index = [name for name in profiles.index if name != CONTROL_CONDITION]
    rows = []
    known: dict[str, tuple[str, str]] = {}
    if warmup is not None:
        for _, row in warmup.iterrows():
            ec = "" if pd.isna(row.get("ec")) else str(row["ec"])
            known[str(row["condition_id"])] = (str(row["compound"]), ec.upper())
    for condition in index:
        compound, ec = known.get(condition, parse_condition(condition))
        rows.append({"condition_id": condition, "compound": compound, "ec": ec})
    return pd.DataFrame(rows)


def nearest_count_pairs(warmup: pd.DataFrame) -> dict[str, tuple[str, str, float]]:
    """Per level, the compound pair with the closest cell count in points of DMSO."""
    table = warmup.copy()
    table["ec"] = table["ec"].fillna("").astype(str).str.upper()
    out: dict[str, tuple[str, str, float]] = {}
    for level in LEVELS:
        block = table[table["ec"] == level]
        if block.empty:
            continue
        counts = dict(
            zip(block["compound"].astype(str), block["count_pct_dmso"], strict=True)
        )
        candidates = []
        for left, right in combinations(sorted(counts), 2):
            gap = abs(float(counts[left]) - float(counts[right]))
            if np.isfinite(gap):
                candidates.append((gap, left, right))
        if not candidates:
            continue
        gap, left, right = min(candidates, key=lambda item: (item[0], item[1], item[2]))
        out[level] = (left, right, gap)
    return out


def compare_profiles(
    profiles: pd.DataFrame,
    features: pd.DataFrame,
    top_k: Sequence[int] = (10, 5),
    *,
    warmup: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Jaccard, sign agreement and full-profile correlation for every pair."""
    table = profiles
    if "condition_id" in table.columns:
        table = table.set_index("condition_id")
    known = set(features["feature_id"].astype(str))
    columns = sorted(name for name in table.columns if str(name) in known)
    table = table[columns]
    labels = condition_labels(table, warmup).set_index("condition_id")
    nearest = nearest_count_pairs(warmup) if warmup is not None else {}

    rows: list[dict[str, object]] = []
    for k in top_k:
        for level in LEVELS:
            block = labels[labels["ec"] == level]
            names = sorted(block["compound"].astype(str).unique())
            by_compound = {
                str(row["compound"]): index for index, row in block.iterrows()
            }
            for left, right in combinations(names, 2):
                a = table.loc[by_compound[left]].astype("float64")
                b = table.loc[by_compound[right]].astype("float64")
                set_a, set_b = set(top_features(a, k)), set(top_features(b, k))
                union, common = set_a | set_b, set_a & set_b
                reasons: list[str] = []
                jaccard = len(common) / len(union) if union else float("nan")
                if not union:
                    reasons.append("empty_union")
                if not common:
                    reasons.append("empty_intersection")
                    agreement = float("nan")
                else:
                    matches = sum(
                        1 for name in common if np.sign(a[name]) == np.sign(b[name])
                    )
                    agreement = matches / len(common)
                r = pearson(a.to_numpy(), b.to_numpy())
                if not np.isfinite(r):
                    reasons.append("constant_profile")
                if nearest.get(level, ("", "", 0.0))[:2] == (left, right):
                    reasons.append(f"nearest_count_pair={nearest[level][2]:.6g}pp")
                rows.append(
                    {
                        "ec": level,
                        "compound_a": left,
                        "compound_b": right,
                        "k": int(k),
                        "common_ids": "|".join(sorted(common)),
                        "n_common": len(common),
                        "n_union": len(union),
                        "jaccard": jaccard,
                        "sign_agreement": agreement,
                        "profile_r": r,
                        "reason": "|".join(reasons),
                    }
                )
    out = pd.DataFrame(rows, columns=list(OVERLAP_COLUMNS))
    return out.sort_values(["k", "ec", "compound_a", "compound_b"], ignore_index=True)


def diverging_features(
    profiles: pd.DataFrame,
    left: str,
    right: str,
    features: pd.DataFrame,
    limit: int = 2,
) -> list[dict[str, object]]:
    """Features that separate two conditions most, with direction and object."""
    table = profiles
    if "condition_id" in table.columns:
        table = table.set_index("condition_id")
    if left not in table.index or right not in table.index:
        return []
    a = table.loc[left].astype("float64")
    b = table.loc[right].astype("float64")
    gap = (a - b).abs()
    meta = features.set_index("feature_id")
    order = sorted(gap.index, key=lambda name: (-float(gap[name]), name))[:limit]
    out = []
    for name in order:
        out.append(
            {
                "feature_id": name,
                "object": meta.at[name, "object"] if name in meta.index else "",
                "channel": meta.at[name, "channel"] if name in meta.index else "",
                "measurement": meta.at[name, "measurement"]
                if name in meta.index
                else "",
                "z_a": float(a[name]),
                "z_b": float(b[name]),
                "direction": "a>b" if a[name] > b[name] else "a<b",
            }
        )
    return out
