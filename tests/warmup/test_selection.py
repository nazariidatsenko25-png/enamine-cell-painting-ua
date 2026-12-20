import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from enamine.warmup.select import correlated, fit, low_cv, transform


@pytest.fixture
def wells():
    return pd.read_csv("tests/fixtures/synthetic/main/wells.csv")


@pytest.fixture
def features():
    return pd.read_csv("contracts/main_features.csv")


def test_unrounded_thresholds():
    assert low_cv(np.nextafter(0.001, 0))
    assert not low_cv(0.001)
    assert not low_cv(np.nextafter(0.001, 1))
    for sign in (-1, 1):
        assert not correlated(sign * np.nextafter(0.95, 0))
        assert not correlated(sign * 0.95)
        assert correlated(sign * np.nextafter(0.95, 1))


def test_audit_and_priority(wells, features):
    selection = fit(wells, features)
    schema = json.loads(Path("contracts/io.json").read_text())["csv"]
    assert list(selection) == schema["main/selection.csv"]
    audit = selection.set_index("feature_id")
    assert audit.index.tolist() == features.feature_id.tolist()
    assert audit.loc["f001", "decision"] == "keep"
    assert audit.loc["f001", "dmso_sd"] == pytest.approx(np.sqrt(800 / 3))
    assert audit.loc["f002":"f006", "reason"].tolist() == [
        "constant",
        "low_cv",
        "low_cv",
        "",
        "correlated",
    ]
    assert audit.loc["f006", "conflict_id"] == "f005"
    assert audit.loc["f088", "conflict_id"] == "f001"
    pd.testing.assert_frame_equal(
        selection, fit(wells.iloc[::-1, ::-1], features.iloc[::-1]), check_exact=True
    )


def test_negative_conflict_and_prior_exclusion(wells, features):
    wells["f006"] = -wells.f005
    audit = fit(wells, features, excluded=("f001", "f002")).set_index("feature_id")
    assert audit.loc["f002", "reason"] == "excluded"
    assert audit.loc["f006", "pearson_r"] == pytest.approx(-1)
    assert audit.loc["f006", "conflict_id"] == "f005"
    assert audit.loc["f088", "decision"] == "keep"


@pytest.mark.parametrize("ec", ["EC20", "EC50", "EC90"])
def test_apply_training_fit_to_heldout(wells, features, ec):
    heldout = wells.ec.eq(ec)
    train, test = wells[~heldout], wells[heldout].copy()
    assert (len(train), len(test)) == (36, 16)
    selection = fit(train, features, excluded=("f001", "f088"))
    before = selection.copy()
    test["f005"] = 999
    z = transform(test, selection)
    assert z.columns.tolist() == [
        "well",
        "condition_id",
        *selection.loc[selection.decision == "keep", "feature_id"],
    ]
    assert {"f001", "f088"}.isdisjoint(z.columns)
    assert z.well.tolist() == test.well.tolist()
    ctrl = train.loc[train.condition_id == "dmso", "f005"]
    np.testing.assert_allclose(z.f005, (999 - ctrl.mean()) / ctrl.std(ddof=1))
    pd.testing.assert_frame_equal(selection, before, check_exact=True)


def test_zero_control_mean_and_sd(wells, features):
    control = wells.condition_id == "dmso"
    wells.loc[control, "f005"] = [-2, -1, 1, 2]
    selection = fit(wells, features)
    row = selection.set_index("feature_id").loc["f005"]
    assert row.decision == "keep" and row.reason == "zero_dmso_mean"
    assert pd.isna(row.dmso_cv)
    assert np.isfinite(transform(wells, selection).f005).all()
    selection.loc[selection.feature_id == "f005", "dmso_sd"] = 0
    with pytest.raises(ValueError, match="f005"):
        transform(wells, selection)
    wells.loc[control, "f005"] = 0
    with pytest.raises(ValueError, match="f005"):
        fit(wells, features)
    wells["f005"] = 0
    assert (
        fit(wells, features).set_index("feature_id").loc["f005", "reason"] == "constant"
    )


def test_controls_are_exact(wells, features):
    wells.loc[wells.well == "B02", "condition_id"] = "wrong"
    with pytest.raises(ValueError, match="DMSO"):
        fit(wells, features)


def test_text_priority_is_numeric(wells, features):
    string_features = features.astype(str)
    pd.testing.assert_frame_equal(
        fit(wells, features), fit(wells, string_features), check_exact=True
    )
    string_features.loc[1, "priority"] = "01"
    with pytest.raises(ValueError, match="priority"):
        fit(wells, string_features)
    string_features.loc[1, "priority"] = None
    with pytest.raises(ValueError, match="priority"):
        fit(wells, string_features)


def test_unknown_decision_does_not_silently_drop_a_feature(wells, features):
    selection = fit(wells, features)
    selection.loc[selection.feature_id == "f001", "decision"] = "keeep"
    with pytest.raises(ValueError, match="f001"):
        transform(wells, selection)
