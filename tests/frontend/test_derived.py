"""Descriptive values the page shows but no stage table holds: computed at build time."""

import math

import pytest

from enamine.frontend import build
from enamine.frontend.build import load_run


def _cond(cid, rms, pct, wells=()):
    comp = "dmso" if cid == "dmso" else cid.split("_")[0]
    return {
        "condition_id": cid,
        "compound_id": comp,
        "ec": "" if cid == "dmso" else cid.split("_")[1].upper(),
        "rms": rms,
        "count_pct_dmso": pct,
        "wells": list(wells),
        "pairs": [],
    }


def test_edge_check_counts_conditions_where_column_two_is_lower():
    wells = []
    for row, counts in (("B", (80, 100, 110, 120)), ("C", (130, 100, 110, 120))):
        for col, n in zip((2, 3, 4, 5), counts):
            wells.append(
                {
                    "well": f"{row}0{col}",
                    "row": row,
                    "col": col,
                    "count": n,
                    "condition_id": "dmso" if row == "B" else "piperine_ec90",
                }
            )
    out = build._edge_check(wells)
    assert out["n_conditions"] == 2 and out["n_lower"] == 1 and out["n_lowest"] == 1
    assert out["rows"][0]["ratio"] == pytest.approx(80 / 110)
    assert out["median_ratio"] == pytest.approx((80 / 110 + 130 / 110) / 2)
    assert out["source"] == "main/wells.csv"


def test_edge_check_skips_conditions_without_the_four_columns():
    wells = [
        {"well": "B02", "row": "B", "col": 2, "count": None, "condition_id": "dmso"}
    ]
    assert build._edge_check(wells)["n_conditions"] == 0


def test_count_rms_correlations_use_treated_conditions_only():
    conds = [_cond("dmso", 0.2, 100.0)] + [
        _cond(f"piperine_ec{e}", r, p)
        for e, r, p in ((20, 1.0, 90.0), (50, 2.0, 70.0), (90, 4.0, 65.0))
    ]
    out = build._count_rms(conds)
    assert out["n"] == 3
    assert out["spearman"] == pytest.approx(-1.0)
    assert -1.0 < out["pearson"] < -0.8


def test_count_rms_is_na_with_fewer_than_three_points():
    out = build._count_rms([_cond("piperine_ec20", 1.0, 90.0)])
    assert out["pearson"] is None and out["spearman"] is None


def test_profile_corr_is_symmetric_ordered_and_skips_missing_values():
    profiles = {
        "piperine_ec20": [1.0, 2.0, 3.0, None],
        "piperine_ec50": [2.0, 4.0, 6.0, 5.0],
        "cmpd1_ec20": [3.0, 2.0, 1.0, 0.0],
        "dmso": [0.0, 0.0, 0.0, 0.0],
    }
    conds = [
        _cond(c, 1.0, 1.0)
        for c in ("dmso", "cmpd1_ec20", "piperine_ec50", "piperine_ec20")
    ]
    out = build._profile_corr(profiles, conds)
    assert out["order"] == ["piperine_ec20", "piperine_ec50", "cmpd1_ec20"]
    r = out["r"]
    assert r[0][0] == pytest.approx(1.0) and r[0][1] == pytest.approx(1.0)
    assert r[0][2] == pytest.approx(-1.0) and r[2][0] == r[0][2]


def test_sens_shift_names_the_well_with_the_largest_change():
    conds = [_cond("piperine_ec20", 2.0, 90.0), _cond("piperine_ec50", 4.0, 80.0)]
    rows = [
        {
            "condition_id": "piperine_ec20",
            "omitted_well": "B02",
            "rms": 6.0,
            "valid": True,
        },
        {
            "condition_id": "piperine_ec20",
            "omitted_well": "B03",
            "rms": 2.2,
            "valid": True,
        },
        {
            "condition_id": "piperine_ec50",
            "omitted_well": "B02",
            "rms": 8.0,
            "valid": True,
        },
        {
            "condition_id": "piperine_ec50",
            "omitted_well": "B03",
            "rms": None,
            "valid": False,
        },
    ]
    out = build._sens_shift(rows, conds)
    assert out["max_ratio"] == pytest.approx(3.0)
    assert out["max_well"] == "B02" and out["max_condition"] == "piperine_ec20"
    assert (
        out["largest_well"] == "B02"
        and out["largest_n"] == 2
        and out["n_conditions"] == 2
    )
    assert out["per_well"]["B02"]["median_ratio"] == pytest.approx(2.5)
    assert out["per_well"]["B03"]["n_valid"] == 1


def test_built_payload_carries_derived_block(make_run):
    data = load_run(make_run())
    d = data["derived"]
    assert set(d) == {
        "edge",
        "count_rms",
        "profile_corr",
        "sens_shift",
        "shared",
        "methods",
        "density",
    }
    assert set(d["methods"]["methods"]) == {"count", "full", "no_counts"}
    assert "piperine_ec" not in str(d["methods"])
    assert len(d["profile_corr"]["order"]) == 12
    assert all(len(row) == 12 for row in d["profile_corr"]["r"])
    for row in d["profile_corr"]["r"]:
        assert all(
            v is None or (math.isfinite(v) and -1.0001 <= v <= 1.0001) for v in row
        )
    assert d["edge"]["n_conditions"] == 13


def test_derived_block_without_analysis_has_no_sensitivity(make_run):
    data = load_run(make_run(analysis=False))
    assert data["derived"]["sens_shift"] is None


def test_shared_features_counts_pairs_holding_the_three_most_frequent():
    rows = [
        {"k": 5, "ec": "EC50", "common_ids": ["f1", "f2", "f3"]},
        {"k": 5, "ec": "EC50", "common_ids": ["f1", "f2", "f3", "f9"]},
        {"k": 5, "ec": "EC20", "common_ids": ["f1"]},
        {"k": 10, "ec": "EC20", "common_ids": ["f1", "f2", "f3"]},
    ]
    out = build._shared_features(rows)
    assert out["features"] == ["f1", "f2", "f3"]
    assert (out["n_pairs"], out["of"]) == (2, 3)
    assert out["by_ec"] == {"EC20": [0, 1], "EC50": [2, 2], "EC90": [0, 0]}


def test_shared_features_is_none_without_three_shared():
    assert build._shared_features([{"k": 5, "ec": "EC20", "common_ids": []}]) is None


def test_profile_corr_names_the_closest_and_the_farthest_pair():
    conds = [
        {"condition_id": f"{c}_ec{e}", "compound_id": c, "ec": f"EC{e}"}
        for c in ("piperine", "cmpd1")
        for e in (20, 50)
    ]
    profiles = {
        "piperine_ec20": [1.0, 2.0, 3.0, 4.0],
        "piperine_ec50": [1.0, 2.0, 3.0, 4.5],
        "cmpd1_ec20": [4.0, 3.0, 2.0, 1.0],
        "cmpd1_ec50": [1.0, 2.1, 2.9, 4.0],
    }
    out = build._profile_corr(profiles, conds)
    assert out["n_pairs"] == 6
    assert {out["low"]["a"], out["low"]["b"]} & {"cmpd1_ec20"}
    assert out["low"]["r"] == out["min"] < 0
    assert out["top"]["r"] > 0.99
    assert out["n_high"] == 3
    assert out["n_high_cross"] == 2
