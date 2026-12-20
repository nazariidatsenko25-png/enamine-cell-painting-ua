"""Independent re-implementation of the warm-up selection rules of Plan A2.

Plan B needs the selection twice: to audit Plan A without calling its code
(P2.2) and to re-fit inside every validation fold (B3). The interface matches
``warmup/select.py`` so the shared implementation of Person 1 can replace it
without touching the analysis. Nothing here filters wells.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import partial

import numpy as np
import pandas as pd

META = ("well", "condition_id", "compound", "ec", "replicate")
SELECTION_COLUMNS = (
    "feature_id",
    "var_all",
    "dmso_mean",
    "dmso_sd",
    "dmso_cv",
    "decision",
    "reason",
    "conflict_id",
    "pearson_r",
)
CONTROL_CONDITION = "dmso"


@dataclass(frozen=True)
class Rules:
    """Team conventions of Plan A2. Values come from ``configs/base.toml``."""

    ddof: int = 1
    cv_min: float = 0.001
    abs_r_max: float = 0.95
    signal_min: float = 0.8
    count_feature: str = "f001"

    @classmethod
    def from_config(cls, config: dict[str, object]) -> Rules:
        return cls(
            ddof=int(config.get("ddof", 1)),
            cv_min=float(config.get("cv_min", 0.001)),
            abs_r_max=float(config.get("abs_r_max", 0.95)),
            signal_min=float(config.get("signal_min", 0.8)),
            count_feature=str(config.get("count_feature", "f001")),
        )


def feature_columns(wells: pd.DataFrame, features: pd.DataFrame) -> list[str]:
    """Feature ids in contract priority order, restricted to present columns."""
    ordered = features.sort_values("priority")["feature_id"].tolist()
    missing = [name for name in ordered if name not in wells.columns]
    if missing:
        raise ValueError(
            f"wells.csv is missing {len(missing)} features, first {missing[0]}"
        )
    return ordered


def control_mask(
    wells: pd.DataFrame, controls: Sequence[str] | None = None
) -> pd.Series:
    if controls is None:
        return wells["condition_id"].astype(str) == CONTROL_CONDITION
    return wells["well"].isin(list(controls))


def pearson(left: np.ndarray, right: np.ndarray) -> float:
    """Pearson r that returns NaN instead of raising on a constant vector."""
    left = np.asarray(left, dtype=float)
    right = np.asarray(right, dtype=float)
    if left.size < 2 or right.size < 2:
        return float("nan")
    dl = left - left.mean()
    dr = right - right.mean()
    denominator = float(np.sqrt((dl * dl).sum() * (dr * dr).sum()))
    if denominator == 0.0:
        return float("nan")
    return float((dl * dr).sum() / denominator)


def fit(
    wells: pd.DataFrame,
    features: pd.DataFrame,
    excluded: tuple[str, ...] = (),
    *,
    rules: Rules | None = None,
    controls: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Return the selection table with the DMSO parameters of every feature.

    Steps follow A2: drop constants over all supplied wells, drop features
    whose control CV is zero or below ``cv_min``, then walk the priority order
    and drop the current feature at the first ``abs(r) > abs_r_max`` against an
    already retained one. Boundary values pass.
    """
    rules = rules or Rules()
    order = feature_columns(wells, features)
    excluded_set = set(excluded)
    control = control_mask(wells, controls)
    if not control.any():
        raise ValueError("no control wells: condition_id 'dmso' absent from the input")

    values = wells[order].astype("float64")
    control_values = values[control.to_numpy()]
    var_all = values.var(ddof=rules.ddof)
    spread = values.max() - values.min()
    dmso_mean = control_values.mean()
    dmso_sd = control_values.std(ddof=rules.ddof)

    rows: list[dict[str, object]] = []
    retained: list[str] = []
    retained_values: list[np.ndarray] = []
    for name in order:
        mean = float(dmso_mean[name])
        sd = float(dmso_sd[name])
        cv = abs(sd / mean) if mean != 0 else float("nan")
        row: dict[str, object] = {
            "feature_id": name,
            "var_all": float(var_all[name]),
            "dmso_mean": mean,
            "dmso_sd": sd,
            "dmso_cv": cv,
            "decision": "keep",
            "reason": "",
            "conflict_id": "",
            "pearson_r": float("nan"),
        }
        if name in excluded_set:
            row["decision"], row["reason"] = "drop", "excluded"
            rows.append(row)
            continue
        if float(spread[name]) == 0.0:
            row["decision"], row["reason"] = "drop", "constant"
            rows.append(row)
            continue
        if mean == 0.0 and sd == 0.0:
            raise ValueError(
                f"{name}: control mean and SD are both zero after constant removal, "
                "Plan A2 stops the release instead of inventing a rule"
            )
        if mean == 0.0:
            # CV is undefined, not small: this is a note, not a new exclusion rule.
            row["reason"] = "zero_dmso_mean"
        elif sd == 0.0 or cv < rules.cv_min:
            row["decision"], row["reason"] = "drop", "low_cv"
            rows.append(row)
            continue
        current = values[name].to_numpy()
        for other, other_values in zip(retained, retained_values, strict=True):
            r = pearson(current, other_values)
            if np.isfinite(r) and abs(r) > rules.abs_r_max:
                row["decision"] = "drop"
                row["reason"] = "correlated"
                row["conflict_id"] = other
                row["pearson_r"] = r
                break
        if row["decision"] == "keep":
            retained.append(name)
            retained_values.append(current)
        rows.append(row)
    return pd.DataFrame(rows, columns=list(SELECTION_COLUMNS))


def retained_ids(selection: pd.DataFrame) -> list[str]:
    return selection.loc[selection["decision"] == "keep", "feature_id"].tolist()


def transform(wells: pd.DataFrame, selection: pd.DataFrame) -> pd.DataFrame:
    """Apply only the stored control parameters. No new statistics are learned."""
    kept = selection[selection["decision"] == "keep"]
    ids = kept["feature_id"].tolist()
    missing = [name for name in ids if name not in wells.columns]
    if missing:
        raise ValueError(f"cannot transform, missing retained feature {missing[0]}")
    mean = kept.set_index("feature_id")["dmso_mean"].astype("float64")
    sd = kept.set_index("feature_id")["dmso_sd"].astype("float64")
    if (sd == 0).any():
        zero = sd[sd == 0].index.tolist()
        raise ValueError(f"cannot transform, zero control SD for {zero[0]}")
    numbers = wells[ids].astype("float64")
    z = (numbers - mean) / sd
    head = [name for name in ("well", "condition_id") if name in wells.columns]
    return pd.concat(
        [wells[head].reset_index(drop=True), z.reset_index(drop=True)], axis=1
    )


def profiles(z_wells: pd.DataFrame) -> pd.DataFrame:
    """Median z per condition and feature. Median first, square later."""
    ids = [name for name in z_wells.columns if name not in META]
    grouped = z_wells.groupby("condition_id", sort=True)[ids].median()
    grouped.index.name = "condition_id"
    return grouped


def rms(profile: pd.Series | np.ndarray) -> float:
    values = np.asarray(profile, dtype=float)
    if values.size == 0:
        return float("nan")
    return float(np.sqrt(np.square(values).sum() / values.size))


def pair_table(z_wells: pd.DataFrame) -> pd.DataFrame:
    """Six unordered pairs per condition with ``well_a < well_b``."""
    ids = [name for name in z_wells.columns if name not in META]
    rows: list[dict[str, object]] = []
    for condition, block in z_wells.groupby("condition_id", sort=True):
        block = block.sort_values("well")
        wells_list = block["well"].tolist()
        matrix = block[ids].to_numpy(dtype=float)
        for i in range(len(wells_list)):
            for j in range(i + 1, len(wells_list)):
                r = pearson(matrix[i], matrix[j])
                rows.append(
                    {
                        "condition_id": condition,
                        "well_a": wells_list[i],
                        "well_b": wells_list[j],
                        "r": r,
                        "reason": "" if np.isfinite(r) else "constant_profile",
                    }
                )
    return pd.DataFrame(
        rows, columns=["condition_id", "well_a", "well_b", "r", "reason"]
    )


def warmup_table(
    wells: pd.DataFrame,
    selection: pd.DataFrame,
    z_wells: pd.DataFrame,
    pairs: pd.DataFrame,
    *,
    rules: Rules | None = None,
) -> pd.DataFrame:
    """Rebuild ``main/warmup.csv`` from the raw matrix, all conditions kept."""
    rules = rules or Rules()
    kept = retained_ids(selection)
    medians = profiles(z_wells)
    counts = wells[rules.count_feature].astype("float64")
    control = control_mask(wells)
    control_mean = float(counts[control.to_numpy()].mean())

    labels = (
        wells[
            [
                name
                for name in ("condition_id", "compound", "ec")
                if name in wells.columns
            ]
        ]
        .drop_duplicates("condition_id")
        .set_index("condition_id")
    )
    rows: list[dict[str, object]] = []
    for condition, block in wells.groupby("condition_id", sort=True):
        group = counts[block.index]
        mean = float(group.mean())
        sd = float(group.std(ddof=rules.ddof))
        reasons: list[str] = []
        cv = abs(sd / mean) if mean != 0 else float("nan")
        if mean == 0:
            reasons.append("count_mean_zero")
        pct = 100.0 * mean / control_mean if control_mean != 0 else float("nan")
        if control_mean == 0:
            reasons.append("dmso_count_zero")
        block_pairs = pairs[pairs["condition_id"] == condition]
        valid = block_pairs["r"].dropna()
        # The median of five pairs is not the median of six: an incomplete set
        # leaves the reproducibility undefined instead of quietly shrinking it.
        if len(valid) == len(block_pairs) and not valid.empty:
            median_r = float(valid.median())
        else:
            median_r = float("nan")
            reasons.append("incomplete_pairs")
        if not np.isfinite(median_r):
            signal = "unknown"
        elif median_r >= rules.signal_min:
            signal = "signal"
        else:
            signal = "weak"
        rows.append(
            {
                "condition_id": condition,
                "compound": labels.at[condition, "compound"]
                if "compound" in labels
                else "",
                "ec": labels.at[condition, "ec"] if "ec" in labels else "",
                "n_wells": len(block),
                "count_mean": mean,
                "count_cv": cv,
                "count_pct_dmso": pct,
                "n_features": len(kept),
                "rms": rms(medians.loc[condition])
                if condition in medians.index
                else float("nan"),
                "median_r": median_r,
                "valid_pairs": len(valid),
                "signal": signal,
                "reason": "|".join(reasons),
            }
        )
    return pd.DataFrame(rows)


def recompute(
    wells: pd.DataFrame,
    features: pd.DataFrame,
    *,
    excluded: Iterable[str] = (),
    rules: Rules | None = None,
    fit_fn: Callable[..., pd.DataFrame] | None = None,
    transform_fn: Callable[..., pd.DataFrame] | None = None,
) -> dict[str, pd.DataFrame]:
    """Run the whole warm-up chain and return every intermediate table."""
    rules = rules or Rules()
    fit_fn = fit_fn or partial(fit, rules=rules)
    transform_fn = transform_fn or transform
    selection = fit_fn(wells, features, tuple(excluded))
    z_wells = transform_fn(wells, selection)
    pairs = pair_table(z_wells)
    return {
        "selection": selection,
        "z_wells": z_wells,
        "profiles": profiles(z_wells),
        "pairs": pairs,
        "warmup": warmup_table(wells, selection, z_wells, pairs, rules=rules),
    }
