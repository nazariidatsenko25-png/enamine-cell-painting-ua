"""Compute the 4T1 warm-up and retain the complete audit trail."""

from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from enamine.pack.manifest import build_main_manifest

from .select import fit, transform


def rms(profile) -> float:
    return float(np.sqrt(np.mean(np.square(np.asarray(profile, dtype=np.float64)))))


def reproducibility(correlations: list[float]) -> tuple[float, int, str, str]:
    valid = int(np.isfinite(correlations).sum())
    if valid != 6:
        return np.nan, valid, "unknown", "incomplete_pairs"
    median = float(np.median(correlations))
    return median, valid, "signal" if median >= 0.8 else "weak", ""


def _summarize(wells, z, control_count):
    ids = z.columns[2:]
    profiles = z.groupby("condition_id", sort=False)[ids].median()
    rows, pairs = [], []
    for condition, group in wells.groupby("condition_id", sort=False):
        counts = group.f001
        mean = counts.mean()
        reasons = [] if mean else ["zero_count_mean"]
        vectors = z.loc[group.index, ids].to_numpy()
        correlations = []
        for i, j in combinations(range(len(group)), 2):
            a, b = vectors[i], vectors[j]
            r = np.nan if np.ptp(a) == 0 or np.ptp(b) == 0 else np.corrcoef(a, b)[0, 1]
            reason = "" if np.isfinite(r) else "undefined_pearson"
            pairs.append((condition, group.well.iloc[i], group.well.iloc[j], r, reason))
            correlations.append(r)
        median, valid, signal, reason = reproducibility(correlations)
        if reason:
            reasons.append(reason)
        rows.append(
            {
                "condition_id": condition,
                "compound": group.compound.iloc[0],
                "ec": group.ec.iloc[0],
                "n_wells": len(group),
                "count_mean": mean,
                "count_cv": counts.std(ddof=1) / abs(mean) if mean else np.nan,
                "count_pct_dmso": 100 * mean / control_count,
                "n_features": len(ids),
                "rms": rms(profiles.loc[condition]),
                "median_r": median,
                "valid_pairs": valid,
                "signal": signal,
                "reason": "|".join(reasons),
            }
        )
    pair_table = pd.DataFrame(
        pairs, columns=["condition_id", "well_a", "well_b", "r", "reason"]
    )
    return profiles.reset_index(), pair_table, pd.DataFrame(rows)


def run(wells: pd.DataFrame, out: Path) -> Path:
    """Write all six tables in the main stage directory and return its manifest."""
    if out.is_symlink() or (out.exists() and any(out.iterdir())):
        raise FileExistsError(out)
    contracts = Path(wells.attrs.get("contracts", "contracts"))
    features = pd.read_csv(contracts / "main_features.csv").sort_values("priority")
    metadata = ["well", "condition_id", "compound", "ec", "replicate"]
    wells = (
        wells[[*metadata, *features.feature_id]]
        .sort_values("well")
        .reset_index(drop=True)
    )
    if len(wells) != 52 or wells.groupby("condition_id").size().tolist() != [4] * 13:
        raise ValueError("Expected 13 conditions with four wells each")
    control_count = wells.loc[wells.condition_id == "dmso", "f001"].mean()
    if not control_count:
        raise ValueError("DMSO count mean is zero")
    selection = fit(wells, features)
    z = transform(wells, selection)
    if z.shape[1] == 2:
        raise ValueError("No retained features for warm-up")
    profiles, pairs, warmup = _summarize(wells, z, control_count)
    tables = {
        "wells": wells,
        "selection": selection,
        "z_wells": z,
        "profiles": profiles,
        "pairs": pairs,
        "warmup": warmup,
    }
    out.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(out / f"{name}.csv", mode="x", index=False, encoding="utf-8")
    return build_main_manifest(wells, out, selection)
