"""Fit a 4T1 feature mask on training wells and apply it without refitting."""

import numpy as np
import pandas as pd


def low_cv(cv: float) -> bool:
    return cv < 0.001


def correlated(r: float) -> bool:
    return abs(r) > 0.95


def fit(
    wells: pd.DataFrame, features: pd.DataFrame, excluded: tuple[str, ...] = ()
) -> pd.DataFrame:
    """Return a priority-ordered audit, including dropped and excluded features."""
    features = features.assign(priority=pd.to_numeric(features.priority))
    if (
        not np.isfinite(features.priority).all()
        or features.priority.duplicated().any()
        or features.feature_id.duplicated().any()
    ):
        raise ValueError("Invalid or duplicate feature_id or priority")
    ids = features.sort_values("priority").feature_id.tolist()
    unknown = set(excluded).difference(ids)
    if unknown:
        raise ValueError(f"Unknown exclusions: {sorted(unknown)}")

    ordered = wells.sort_values("well")
    control = ordered.condition_id.eq("dmso")
    if ordered.loc[control, "well"].tolist() != ["B02", "B03", "B04", "B05"]:
        raise ValueError("Expected DMSO at B02–B05")
    values = ordered[ids].to_numpy(dtype=np.float64)
    if not np.isfinite(values).all() or ordered.well.duplicated().any():
        raise ValueError("Non-finite measurement or duplicate well")

    dmso = values[control.to_numpy()]
    variance = values.var(axis=0, ddof=1)
    # Avoid rounding errors in the sample variance of repeated decimal values.
    variance[np.ptp(values, axis=0) == 0] = 0
    mean, sd = dmso.mean(axis=0), dmso.std(axis=0, ddof=1)
    cv = np.divide(sd, abs(mean), out=np.full_like(sd, np.nan), where=mean != 0)
    reasons = []
    candidates = []
    for i, name in enumerate(ids):
        if name in excluded:
            reason = "excluded"
        elif variance[i] == 0:
            reason = "constant"
        elif mean[i] == 0 and sd[i] == 0:
            raise ValueError(f"{name}: both DMSO mean and SD are zero")
        elif low_cv(cv[i]):
            reason = "low_cv"
        else:
            reason = "zero_dmso_mean" if mean[i] == 0 else ""
            candidates.append(i)
        reasons.append(reason)

    audit = pd.DataFrame(
        {
            "feature_id": ids,
            "var_all": variance,
            "dmso_mean": mean,
            "dmso_sd": sd,
            "dmso_cv": cv,
            "decision": "drop",
            "reason": reasons,
            "conflict_id": "",
            "pearson_r": np.nan,
        }
    )
    if not candidates:
        return audit
    correlations = np.atleast_2d(np.corrcoef(values[:, candidates].T))
    if not np.isfinite(correlations).all():
        raise ValueError("Undefined Pearson correlation during selection")
    kept = []
    for j, i in enumerate(candidates):
        for k in kept:
            r = correlations[j, k]
            if correlated(r):
                audit.at[i, "reason"] = "correlated"
                audit.at[i, "conflict_id"] = ids[candidates[k]]
                audit.at[i, "pearson_r"] = r
                break
        else:
            kept.append(j)
            audit.at[i, "decision"] = "keep"
    return audit


def transform(wells: pd.DataFrame, selection: pd.DataFrame) -> pd.DataFrame:
    """Apply stored DMSO statistics, preserving row and selected-feature order."""
    unknown = selection.loc[~selection.decision.isin(["keep", "drop"]), "feature_id"]
    if not unknown.empty:
        raise ValueError(f"Unknown decision for features: {unknown.tolist()}")
    kept = selection.loc[selection.decision == "keep"].set_index("feature_id")
    params = kept[["dmso_mean", "dmso_sd"]]
    invalid = ~np.isfinite(params).all(axis=1) | (kept.dmso_sd <= 0)
    if invalid.any():
        raise ValueError(f"Invalid DMSO parameters: {kept.index[invalid].tolist()}")
    z = (wells[kept.index] - kept.dmso_mean) / kept.dmso_sd
    if not np.isfinite(z.to_numpy(dtype=np.float64)).all():
        raise ValueError("Non-finite z-score")
    return pd.concat([wells[["well", "condition_id"]], z], axis=1)
