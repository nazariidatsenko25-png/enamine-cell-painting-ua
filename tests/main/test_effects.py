"""P2.3 · dose shape, drivers and channel summary (B1, B2)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from enamine.main import effects

SHAPES = [
    ([1.0, 2.0, 3.0], "nondecreasing"),
    ([3.0, 2.0, 1.0], "nonincreasing"),
    ([1.0, 1.0, 1.0], "flat"),
    ([1.0, 3.0, 2.0], "peak"),
    ([2.0, 1.0, 3.0], "trough"),
    ([1.0, 1.0, 2.0], "nondecreasing"),
    ([2.0, 1.0, 1.0], "nonincreasing"),
]


def warmup_for(values: list[float], signal: str = "signal") -> pd.DataFrame:
    rows = [
        {
            "condition_id": "dmso",
            "compound": "DMSO",
            "ec": "",
            "count_pct_dmso": 100.0,
            "rms": 0.2,
            "median_r": 0.1,
            "signal": "weak",
            "n_features": 3,
        }
    ]
    for ec, rms in zip(("EC20", "EC50", "EC90"), values, strict=True):
        rows.append(
            {
                "condition_id": f"x_{ec.lower()}",
                "compound": "X",
                "ec": ec,
                "count_pct_dmso": 100.0 - rms,
                "rms": rms,
                "median_r": 0.9,
                "signal": signal,
                "n_features": 3,
            }
        )
    return pd.DataFrame(rows)


def profiles_for(index: list[str], width: int = 3) -> pd.DataFrame:
    data = {f"f{position + 1:03d}": [1.0] * len(index) for position in range(width)}
    out = pd.DataFrame(data, index=index)
    out.index.name = "condition_id"
    return out


@pytest.mark.parametrize("values,trend", SHAPES)
def test_trend_of_three_levels(values: list[float], trend: str) -> None:
    warmup = warmup_for(values)
    summary = effects.dose_summary(
        warmup, profiles_for([row for row in warmup["condition_id"]])
    )
    assert summary.loc[0, "trend"] == trend
    assert summary.loc[0, "d20_50"] == pytest.approx(values[1] - values[0])
    assert summary.loc[0, "d50_90"] == pytest.approx(values[2] - values[1])


def test_difference_below_tolerance_counts_as_zero() -> None:
    warmup = warmup_for([1.0, 1.0 + 1e-13, 1.0 + 2e-13])
    summary = effects.dose_summary(
        warmup, profiles_for([row for row in warmup["condition_id"]])
    )
    assert summary.loc[0, "trend"] == "flat"


def test_first_signal_ec_and_none() -> None:
    warmup = warmup_for([1.0, 2.0, 3.0])
    warmup.loc[warmup["ec"] == "EC20", "signal"] = "weak"
    summary = effects.dose_summary(
        warmup, profiles_for([row for row in warmup["condition_id"]])
    )
    assert summary.loc[0, "first_signal_ec"] == "EC50"
    silent = warmup_for([1.0, 2.0, 3.0], signal="weak")
    quiet = effects.dose_summary(
        silent, profiles_for([row for row in silent["condition_id"]])
    )
    assert quiet.loc[0, "first_signal_ec"] == "none"


def test_interpretation_carries_control_rms_and_leading_share() -> None:
    warmup = warmup_for([1.0, 2.0, 3.0])
    summary = effects.dose_summary(
        warmup, profiles_for([row for row in warmup["condition_id"]])
    )
    text = summary.loc[0, "interpretation"]
    assert "rms_dmso=0.2" in text
    assert "top_share=" in text
    assert "count_pct=" in text


def test_row_order_does_not_change_dose(monotone_warmup: pd.DataFrame) -> None:
    profiles = profiles_for(sorted(monotone_warmup["condition_id"]))
    straight = effects.dose_summary(monotone_warmup, profiles)
    shuffled = effects.dose_summary(
        monotone_warmup.sample(frac=1.0, random_state=7).reset_index(drop=True),
        profiles,
    )
    pd.testing.assert_frame_equal(straight, shuffled)
    assert straight["compound"].tolist() == ["down", "flat", "peak", "up"]
    assert straight.set_index("compound").at["up", "trend"] == "nondecreasing"
    assert straight.set_index("compound").at["peak", "trend"] == "peak"
    assert straight.set_index("compound").at["flat", "trend"] == "flat"


def test_share_of_second_coordinate(tiny_features: pd.DataFrame) -> None:
    profiles = pd.DataFrame({"f001": [3.0], "f002": [-4.0]}, index=["a_ec20"])
    profiles.index.name = "condition_id"
    drivers = effects.rank_drivers(profiles, tiny_features).set_index("feature_id")
    assert drivers.at["f002", "share"] == pytest.approx(0.64)
    assert drivers.at["f002", "median_z"] == pytest.approx(-4.0)
    assert drivers.at["f002", "rank"] == 1
    assert drivers.at["f001", "rank"] == 2
    assert drivers.at["f001", "share"] == pytest.approx(0.36)


def test_zero_sum_gives_na_share(tiny_features: pd.DataFrame) -> None:
    profiles = pd.DataFrame({"f001": [0.0], "f002": [0.0]}, index=["a_ec20"])
    profiles.index.name = "condition_id"
    drivers = effects.rank_drivers(profiles, tiny_features)
    assert drivers["share"].isna().all()
    assert drivers["rank"].isna().all()


def test_ties_resolve_by_feature_id(
    tie_profiles: pd.DataFrame, tiny_features: pd.DataFrame
) -> None:
    drivers = effects.rank_drivers(tie_profiles, tiny_features)
    first = drivers[drivers["condition_id"] == "a_ec20"].sort_values("rank")
    assert first["feature_id"].tolist()[:3] == ["f002", "f003", "f001"]
    reversed_columns = tie_profiles[tie_profiles.columns[::-1]]
    again = effects.rank_drivers(reversed_columns, tiny_features)
    pd.testing.assert_frame_equal(drivers, again)


def test_zero_coordinates_keep_a_row_without_rank(
    tie_profiles: pd.DataFrame, tiny_features: pd.DataFrame
) -> None:
    drivers = effects.rank_drivers(tie_profiles, tiny_features)
    assert len(drivers) == len(tie_profiles) * len(tiny_features)
    zeros = drivers[
        (drivers["condition_id"] == "a_ec20") & (drivers["median_z"] == 0.0)
    ]
    assert zeros["rank"].isna().all()
    assert (zeros["share"] == 0.0).all()


def test_dmso_is_not_a_driver_row(tiny_features: pd.DataFrame) -> None:
    profiles = pd.DataFrame(
        {"f001": [1.0, 2.0], "f002": [1.0, 2.0]}, index=["dmso", "a_ec20"]
    )
    profiles.index.name = "condition_id"
    drivers = effects.rank_drivers(profiles, tiny_features)
    assert set(drivers["condition_id"]) == {"a_ec20"}


def test_channel_summary_splits_mean_and_share(
    tie_profiles: pd.DataFrame, tiny_features: pd.DataFrame
) -> None:
    channels = effects.channel_summary(tie_profiles, tiny_features)
    row = channels.set_index(["condition_id", "channel"]).loc[("a_ec20", "wv1")]
    assert row["n_features"] == 2
    assert row["mean_z2"] == pytest.approx((0.25 + 4.0) / 2)
    total = 0.25 + 4.0 + 4.0
    assert row["share"] == pytest.approx(4.25 / total)
    assert channels.groupby("condition_id")["share"].sum().round(10).eq(1.0).all()


def test_channel_without_features_is_na(
    tie_profiles: pd.DataFrame, tiny_features: pd.DataFrame
) -> None:
    channels = effects.channel_summary(
        tie_profiles, tiny_features, channels=("wv1", "wv2")
    )
    empty = channels[channels["channel"] == "wv2"]
    assert (empty["n_features"] == 0).all()
    assert empty["mean_z2"].isna().all()
    assert empty["share"].isna().all()


def test_channel_summary_ignores_missing_profile_columns(
    tiny_features: pd.DataFrame,
) -> None:
    profiles = pd.DataFrame({"f001": [2.0], "f005": [0.0]}, index=["a_ec20"])
    profiles.index.name = "condition_id"
    channels = effects.channel_summary(profiles, tiny_features).set_index("channel")
    assert channels.at["wv1", "n_features"] == 1
    assert channels.at["wv3", "n_features"] == 0
    assert np.isnan(channels.at["wv3", "share"])
    assert channels.at["wv4", "share"] == pytest.approx(0.0)
