"""Additional release diagnostics, recomputed from the checked organizer input."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from enamine.main import effects, selection, sensitivity, summaries, validation
from tests.main.test_warmup_audit import RAW, SNAPSHOT, read_raw, skip_without_raw


@skip_without_raw
def test_real_diagnostics(features):
    mapping = pd.read_csv(Path("contracts/main_map.csv"))
    wells = read_raw(RAW / SNAPSHOT["file"], features, mapping)
    assert len(wells) == 52
    assert "I03" in set(wells.well)
    tables = selection.recompute(wells, features)
    warmup = tables["warmup"]
    assert warmup.signal.value_counts().to_dict() == {"signal": 8, "weak": 5}
    control = sensitivity.evaluate_controls(wells, tables["selection"])
    ranges = summaries.rms_ranges(warmup, control)
    assert len(control) == 48
    assert len(ranges) == 12
    assert ranges.n_valid.eq(4).all()
    assert ranges.n_missing.eq(0).all()
    assert ranges.baseline_below_min.sum() == 8
    assert all(
        row["unchanged"] == 4 for row in sensitivity.order_summary(control, warmup)
    )
    assert ranges.set_index("condition_id").loc[
        "cmpd2_ec90", "rms_min"
    ] == pytest.approx(17.249, abs=0.001)

    outcome = validation.evaluate(wells, features)
    summary = summaries.method_summary(outcome.validation).set_index("method")
    assert summary.correct.to_dict() == {"count": 4, "full": 3, "no_counts": 3}
    assert summary.chance_expected_correct.eq(3).all()
    assert summary.attempts.eq(12).all()
    assert summary.abstain.eq(0).all()
    agreement = summaries.method_agreement(outcome.validation).set_index(
        ["left", "right"]
    )
    assert agreement.at[("full", "no_counts"), "same_prediction"] == 12
    assert agreement.at[("count", "full"), "same_prediction"] == 6

    density = summaries.density_correlations(wells, tables["selection"], "f001")
    assert len(density) == 107
    assert density.abs_r_gt_0_5.sum() == 59
    assert density.abs_r_gt_0_7.sum() == 31
    assert abs(density.set_index("feature_id").at["f113", "r"]) == pytest.approx(
        0.872, abs=0.001
    )

    drivers = effects.rank_drivers(tables["profiles"], features)
    for group in ("structure", "object"):
        groups = summaries.feature_groups(drivers, features, group)
        assert groups.groupby("condition_id").n_features.sum().eq(108).all()
        assert np.allclose(groups.groupby("condition_id").share.sum(), 1)


def test_missing_and_zero_groups_are_not_reported_as_effect():
    features = pd.DataFrame({"feature_id": ["a", "b"], "structure": ["DNA", "Mito"]})
    drivers = pd.DataFrame(
        {
            "condition_id": ["a_ec20"],
            "feature_id": ["a"],
            "rank": [pd.NA],
            "median_z": [0.0],
            "share": [np.nan],
        }
    )
    groups = summaries.feature_groups(drivers, features, "structure").set_index(
        "structure"
    )
    assert groups.at["DNA", "n_features"] == 1
    assert groups.at["Mito", "n_features"] == 0
    assert groups.share.isna().all()
    assert pd.isna(groups.at["Mito", "mean_z2"])
    assert groups.at["DNA", "leading_feature"] == ""


def test_missing_rms_reasons_are_preserved():
    warmup = pd.DataFrame({"condition_id": ["a_ec20"], "rms": [5.0]})
    sensitivity_table = pd.DataFrame(
        {
            "condition_id": ["a_ec20"] * 2,
            "omitted_well": ["B02", "B03"],
            "rms": [3.0, np.nan],
            "valid": [1, 0],
            "reason": ["", "zero_sd=f002"],
        }
    )
    row = summaries.rms_ranges(warmup, sensitivity_table).iloc[0]
    assert row.n_valid == 1
    assert row.n_missing == 1
    assert row.reason == "B03:zero_sd=f002"
