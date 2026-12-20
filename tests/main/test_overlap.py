"""P2.4 · similarity of the leading features between compounds (B2)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from enamine.main import overlap


def profiles_from(
    rows: dict[str, dict[str, float]], features: list[str]
) -> pd.DataFrame:
    frame = pd.DataFrame(
        [[rows[condition].get(name, 0.0) for name in features] for condition in rows],
        index=list(rows),
        columns=features,
    )
    frame.index.name = "condition_id"
    return frame


@pytest.fixture
def ab_bc_features() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "feature_id": ["fa", "fb", "fc"],
            "channel": ["wv1", "wv1", "wv2"],
            "object": ["Nuclei", "Nuclei", "Cells"],
            "priority": [1, 2, 3],
        }
    )


def test_jaccard_one_third_and_opposite_signs(ab_bc_features: pd.DataFrame) -> None:
    profiles = profiles_from(
        {
            "a_ec20": {"fa": 2.0, "fb": 1.0},
            "b_ec20": {"fb": -1.0, "fc": 2.0},
        },
        ["fa", "fb", "fc"],
    )
    table = overlap.compare_profiles(profiles, ab_bc_features, top_k=(2,))
    row = table.iloc[0]
    assert row["n_common"] == 1
    assert row["n_union"] == 3
    assert row["jaccard"] == pytest.approx(1 / 3)
    assert row["common_ids"] == "fb"
    assert row["sign_agreement"] == pytest.approx(0.0)


def test_empty_intersection_leaves_agreement_undefined(
    ab_bc_features: pd.DataFrame,
) -> None:
    profiles = profiles_from(
        {
            "a_ec20": {"fa": 2.0},
            "b_ec20": {"fc": 2.0},
        },
        ["fa", "fb", "fc"],
    )
    table = overlap.compare_profiles(profiles, ab_bc_features, top_k=(1,))
    row = table.iloc[0]
    assert row["n_common"] == 0
    assert row["jaccard"] == pytest.approx(0.0)
    assert np.isnan(row["sign_agreement"])
    assert "empty_intersection" in row["reason"]


def test_constant_profile_gives_na_correlation(ab_bc_features: pd.DataFrame) -> None:
    profiles = profiles_from(
        {
            "a_ec20": {"fa": 1.0, "fb": 1.0, "fc": 1.0},
            "b_ec20": {"fa": 1.0, "fb": 2.0, "fc": 3.0},
        },
        ["fa", "fb", "fc"],
    )
    table = overlap.compare_profiles(profiles, ab_bc_features, top_k=(2,))
    assert np.isnan(table.iloc[0]["profile_r"])
    assert "constant_profile" in table.iloc[0]["reason"]


def test_all_zero_profile_gives_empty_union(ab_bc_features: pd.DataFrame) -> None:
    profiles = profiles_from(
        {"a_ec20": {}, "b_ec20": {}},
        ["fa", "fb", "fc"],
    )
    table = overlap.compare_profiles(profiles, ab_bc_features, top_k=(2,))
    row = table.iloc[0]
    assert row["n_union"] == 0
    assert np.isnan(row["jaccard"])
    assert "empty_union" in row["reason"]


def test_top_k_selection_breaks_ties_by_feature_id(
    tie_profiles: pd.DataFrame, tiny_features: pd.DataFrame
) -> None:
    sets = overlap.top_features(tie_profiles.loc["a_ec20"], top_k=2)
    assert sets == ("f002", "f003")
    reordered = tie_profiles[tie_profiles.columns[::-1]]
    assert overlap.top_features(reordered.loc["a_ec20"], top_k=2) == ("f002", "f003")


def test_top_k_never_takes_a_zero_coordinate(tie_profiles: pd.DataFrame) -> None:
    assert overlap.top_features(tie_profiles.loc["b_ec20"], top_k=4) == ("f004", "f005")


def test_full_grid_is_thirty_six_rows(
    synthetic_profiles: pd.DataFrame, features: pd.DataFrame
) -> None:
    table = overlap.compare_profiles(synthetic_profiles, features, top_k=(10, 5))
    assert len(table) == 36
    assert set(table["k"]) == {10, 5}
    assert table.groupby(["ec", "k"]).size().eq(6).all()
    key = table[["ec", "compound_a", "compound_b", "k"]]
    assert not key.duplicated().any()
    assert (table["compound_a"] < table["compound_b"]).all()


def test_nearest_count_pair_is_marked(
    synthetic_profiles: pd.DataFrame,
    features: pd.DataFrame,
    synthetic_warmup: pd.DataFrame,
) -> None:
    table = overlap.compare_profiles(
        synthetic_profiles, features, top_k=(10, 5), warmup=synthetic_warmup
    )
    marked = table[table["reason"].str.contains("nearest_count_pair")]
    assert set(marked["ec"]) == {"EC20", "EC50", "EC90"}
    assert marked.groupby("ec")["k"].nunique().eq(len(set(table["k"]))).all()


def test_nearest_count_pair_resolves_ties_by_id(synthetic_warmup: pd.DataFrame) -> None:
    warmup = synthetic_warmup.copy()
    warmup.loc[warmup["ec"] == "EC20", "count_pct_dmso"] = 50.0
    pairs = overlap.nearest_count_pairs(warmup)
    assert pairs["EC20"][:2] == ("Cmpd 1", "Cmpd 2")
    assert pairs["EC20"][2] == pytest.approx(0.0)
