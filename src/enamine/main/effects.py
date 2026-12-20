"""B1 and B2 · distance from the control, dose shape and what changed.

The effect size is the RMS of the median z profile against zero, that is the
centre of DMSO. Signs do not cancel because every coordinate is squared after
the median. Dividing by the number of retained features keeps the value
readable as a mean deviation in control SD units.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

LEVELS = ("EC20", "EC50", "EC90")
CONTROL_CONDITION = "dmso"
TIE_TOLERANCE = 1e-12
DOSE_COLUMNS = (
    "compound",
    "rms20",
    "rms50",
    "rms90",
    "d20_50",
    "d50_90",
    "trend",
    "first_signal_ec",
    "interpretation",
)
DRIVER_COLUMNS = (
    "condition_id",
    "feature_id",
    "rank",
    "median_z",
    "share",
    "channel",
    "object",
)
CHANNEL_COLUMNS = ("condition_id", "channel", "n_features", "mean_z2", "share")


def _sign(value: float, tolerance: float) -> float:
    if not np.isfinite(value):
        return float("nan")
    return 0.0 if abs(value) <= tolerance else float(np.sign(value))


def trend_of(d1: float, d2: float, tolerance: float = TIE_TOLERANCE) -> str:
    """Shape of three measured levels. Boundary differences count as zero."""
    s1, s2 = _sign(d1, tolerance), _sign(d2, tolerance)
    if not (np.isfinite(s1) and np.isfinite(s2)):
        return "unknown"
    if s1 == 0 and s2 == 0:
        return "flat"
    if s1 >= 0 and s2 >= 0:
        return "nondecreasing"
    if s1 <= 0 and s2 <= 0:
        return "nonincreasing"
    return "peak" if s1 > 0 else "trough"


def feature_values(profiles: pd.DataFrame) -> list[str]:
    return [name for name in profiles.columns if name != "condition_id"]


def _ordered_profiles(profiles: pd.DataFrame) -> pd.DataFrame:
    """Profiles indexed by condition_id with columns in a deterministic order."""
    out = profiles
    if "condition_id" in out.columns:
        out = out.set_index("condition_id")
    out = out[sorted(out.columns)]
    return out.sort_index()


def _treated(profiles: pd.DataFrame) -> pd.DataFrame:
    return profiles[profiles.index != CONTROL_CONDITION]


def leading_share(profile: pd.Series) -> tuple[str, float]:
    """Feature with the largest contribution, ties resolved by feature id."""
    squares = np.square(profile.astype("float64"))
    total = float(squares.sum())
    if not np.isfinite(total) or total == 0.0:
        return "", float("nan")
    order = sorted(squares.index, key=lambda name: (-float(squares[name]), name))
    top = order[0]
    return str(top), float(squares[top] / total)


def dose_summary(
    warmup: pd.DataFrame,
    profiles: pd.DataFrame,
    *,
    tie_tolerance: float = TIE_TOLERANCE,
    compounds: Sequence[str] | None = None,
) -> pd.DataFrame:
    """One row per compound: three RMS values, two differences and the shape."""
    table = _ordered_profiles(profiles)
    rows_in = warmup.copy()
    rows_in["ec"] = rows_in["ec"].fillna("").astype(str)
    control = rows_in[rows_in["condition_id"] == CONTROL_CONDITION]
    control_rms = float(control["rms"].iloc[0]) if not control.empty else float("nan")
    treated = rows_in[rows_in["condition_id"] != CONTROL_CONDITION]
    names = (
        list(compounds)
        if compounds
        else sorted(treated["compound"].astype(str).unique())
    )

    rows: list[dict[str, object]] = []
    for compound in names:
        block = treated[treated["compound"].astype(str) == compound].set_index("ec")
        values: dict[str, float] = {}
        counts: dict[str, float] = {}
        signal_ec = "none"
        for level in LEVELS:
            if level in block.index:
                values[level] = float(block.at[level, "rms"])
                counts[level] = float(block.at[level, "count_pct_dmso"])
            else:
                values[level] = float("nan")
                counts[level] = float("nan")
        for level in LEVELS:
            if level in block.index and str(block.at[level, "signal"]) == "signal":
                signal_ec = level
                break
        d1 = values["EC50"] - values["EC20"]
        d2 = values["EC90"] - values["EC50"]
        condition_ids = [
            str(block.at[level, "condition_id"])
            for level in LEVELS
            if level in block.index
        ]
        strongest = max(
            (cid for cid in condition_ids if cid in table.index),
            key=lambda cid: (float(np.square(table.loc[cid]).sum()), cid),
            default="",
        )
        top_id, top_share = (
            leading_share(table.loc[strongest]) if strongest else ("", float("nan"))
        )
        pieces = [
            f"rms_dmso={control_rms:.6g}",
            f"top_feature={top_id or 'na'}",
            f"top_share={top_share:.6g}" if np.isfinite(top_share) else "top_share=na",
            "count_pct="
            + "/".join(
                f"{counts[level]:.6g}" if np.isfinite(counts[level]) else "na"
                for level in LEVELS
            ),
            f"strongest={strongest or 'na'}",
        ]
        rows.append(
            {
                "compound": compound,
                "rms20": values["EC20"],
                "rms50": values["EC50"],
                "rms90": values["EC90"],
                "d20_50": d1,
                "d50_90": d2,
                "trend": trend_of(d1, d2, tie_tolerance),
                "first_signal_ec": signal_ec,
                "interpretation": "|".join(pieces),
            }
        )
    return pd.DataFrame(rows, columns=list(DOSE_COLUMNS))


def rank_drivers(profiles: pd.DataFrame, features: pd.DataFrame) -> pd.DataFrame:
    """Signed median z, rank by absolute value and share of the sum of squares.

    Every retained feature keeps a row. Only non-zero coordinates are ranked,
    so the top-K sets of B2 never depend on a zero coordinate.
    """
    table = _treated(_ordered_profiles(profiles))
    meta = features.set_index("feature_id")[["channel", "object"]]
    rows: list[dict[str, object]] = []
    for condition in table.index:
        profile = table.loc[condition].astype("float64")
        squares = np.square(profile)
        total = float(squares.sum())
        order = sorted(
            profile.index, key=lambda name: (-abs(float(profile[name])), name)
        )
        ranks = {
            name: position + 1
            for position, name in enumerate(order)
            if profile[name] != 0.0
        }
        for name in sorted(profile.index):
            value = float(profile[name])
            share = float(squares[name] / total) if total > 0.0 else float("nan")
            rows.append(
                {
                    "condition_id": condition,
                    "feature_id": name,
                    "rank": ranks.get(name, pd.NA),
                    "median_z": value,
                    "share": share,
                    "channel": meta.at[name, "channel"] if name in meta.index else "",
                    "object": meta.at[name, "object"] if name in meta.index else "",
                }
            )
    out = pd.DataFrame(rows, columns=list(DRIVER_COLUMNS))
    out["rank"] = out["rank"].astype("Int64")
    return out.sort_values(["condition_id", "feature_id"], ignore_index=True)


def channel_summary(
    profiles: pd.DataFrame,
    features: pd.DataFrame,
    *,
    channels: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Group size, mean square z and share of the total per channel.

    ``mean_z2`` accounts for the different width of the five groups, ``share``
    shows the part of the whole sum. A channel without retained features is NA,
    which is not the same statement as an absent change.
    """
    table = _treated(_ordered_profiles(profiles))
    groups = (
        list(channels) if channels else sorted(features["channel"].astype(str).unique())
    )
    channel_of = features.set_index("feature_id")["channel"].astype(str)
    rows: list[dict[str, object]] = []
    for condition in table.index:
        profile = table.loc[condition].astype("float64")
        squares = np.square(profile)
        total = float(squares.sum())
        for group in groups:
            members = [
                name
                for name in profile.index
                if name in channel_of.index and channel_of[name] == group
            ]
            if not members:
                rows.append(
                    {
                        "condition_id": condition,
                        "channel": group,
                        "n_features": 0,
                        "mean_z2": float("nan"),
                        "share": float("nan"),
                    }
                )
                continue
            part = float(squares[members].sum())
            rows.append(
                {
                    "condition_id": condition,
                    "channel": group,
                    "n_features": len(members),
                    "mean_z2": part / len(members),
                    "share": part / total if total > 0.0 else float("nan"),
                }
            )
    return pd.DataFrame(rows, columns=list(CHANNEL_COLUMNS))
