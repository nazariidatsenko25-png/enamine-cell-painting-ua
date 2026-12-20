"""P2.5 · validation across EC levels without leakage (B3).

Every fold holds out one EC of all four compounds, refits the selection and the
normalisation on the remaining 36 wells and only transforms the 16 held-out
wells. Four replicates make one answer. Random wells in train and test are
forbidden: neighbouring replicates would leak.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from enamine.main import validation

REPO = Path(__file__).resolve().parents[2]
SNAPSHOT = json.loads(
    (REPO / "contracts" / "snapshot.json").read_text(encoding="utf-8")
)["main"]
LEVELS = ("EC20", "EC50", "EC90")
METHODS = ("count", "full", "no_counts")
EXPECTED_SIZES = {
    "full": {"EC20": 117, "EC50": 99, "EC90": 104},
    "no_counts": {"EC20": 116, "EC50": 98, "EC90": 104},
}


@pytest.fixture(scope="module")
def synthetic_outcome(
    synthetic_wells: pd.DataFrame, features: pd.DataFrame
) -> validation.Outcome:
    return validation.evaluate(synthetic_wells, features, validation.default_rules())


def fold_of(outcome: validation.Outcome, level: str) -> dict:
    return next(item for item in outcome.folds if item["heldout_ec"] == level)


def method_of(fold: dict, method: str) -> dict:
    return next(item for item in fold["methods"] if item["method"] == method)


def test_three_folds_and_twelve_attempts(synthetic_outcome: validation.Outcome) -> None:
    table = synthetic_outcome.validation
    assert len(synthetic_outcome.folds) == 3
    assert [fold["heldout_ec"] for fold in synthetic_outcome.folds] == list(LEVELS)
    assert len(table) == 36
    assert table.groupby("method").size().eq(12).to_dict() == dict.fromkeys(
        METHODS, True
    )
    assert not table[["method", "condition_id"]].duplicated().any()
    for fold in synthetic_outcome.folds:
        assert len(fold["test_wells"]) == 16
        assert len(fold["train_wells"]) == 36
        assert not set(fold["test_wells"]) & set(fold["train_wells"])


def test_count_method_uses_only_the_counter(
    synthetic_outcome: validation.Outcome,
) -> None:
    for level in LEVELS:
        entry = method_of(fold_of(synthetic_outcome, level), "count")
        assert entry["selected_ids"] == ["f001"]


def test_no_counts_excludes_both_counters_before_fit(
    synthetic_outcome: validation.Outcome,
) -> None:
    for level in LEVELS:
        entry = method_of(fold_of(synthetic_outcome, level), "no_counts")
        assert entry["excluded_ids"] == ["f001", "f088"]
        assert "f001" not in entry["selected_ids"]
        assert "f088" not in entry["selected_ids"]
        full = method_of(fold_of(synthetic_outcome, level), "full")
        assert full["excluded_ids"] == []
        assert "f238" not in entry["excluded_ids"]


def test_templates_ignore_the_values_of_the_held_out_wells(
    synthetic_wells: pd.DataFrame,
    features: pd.DataFrame,
    synthetic_outcome: validation.Outcome,
) -> None:
    """Rewriting all 16 held-out wells must not move a trained parameter."""
    numeric = [name for name in synthetic_wells.columns if name.startswith("f")]
    for level in LEVELS:
        altered = synthetic_wells.copy()
        altered[numeric] = altered[numeric].astype("float64")
        mask = altered["ec"] == level
        assert mask.sum() == 16
        altered.loc[mask, numeric] = altered.loc[mask, numeric] * 3.5 + 17.0
        outcome = validation.evaluate(altered, features, validation.default_rules())
        before, after = fold_of(synthetic_outcome, level), fold_of(outcome, level)
        assert before["train_wells"] == after["train_wells"]
        for method in METHODS:
            left, right = method_of(before, method), method_of(after, method)
            assert left["selected_ids"] == right["selected_ids"], method
            assert left["fit_sha256"] == right["fit_sha256"], method
            assert left["template_sha256"] == right["template_sha256"], method


def test_scores_do_move_when_the_held_out_wells_change(
    synthetic_wells: pd.DataFrame,
    features: pd.DataFrame,
    synthetic_outcome: validation.Outcome,
) -> None:
    """The complement of the leakage test: held-out values must still be read."""
    numeric = [name for name in synthetic_wells.columns if name.startswith("f")]
    altered = synthetic_wells.copy()
    altered[numeric] = altered[numeric].astype("float64")
    mask = altered["ec"] == "EC50"
    altered.loc[mask, numeric] = altered.loc[mask, numeric] * 3.5 + 17.0
    outcome = validation.evaluate(altered, features, validation.default_rules())
    left = synthetic_outcome.validation.set_index(["method", "condition_id"])
    right = outcome.validation.set_index(["method", "condition_id"])
    moved = [
        key
        for key in left.index
        if key[1].endswith("ec50")
        and not np.isclose(
            float(left.at[key, "score_piperine"]),
            float(right.at[key, "score_piperine"]),
            equal_nan=True,
        )
    ]
    assert moved


def test_training_data_does_change_the_fit(
    synthetic_wells: pd.DataFrame,
    features: pd.DataFrame,
    synthetic_outcome: validation.Outcome,
) -> None:
    numeric = [name for name in synthetic_wells.columns if name.startswith("f")]
    altered = synthetic_wells.copy()
    altered[numeric] = altered[numeric].astype("float64")
    mask = altered["condition_id"] == "dmso"
    altered.loc[mask, numeric] = altered.loc[mask, numeric] * 1.25 + 3.0
    outcome = validation.evaluate(altered, features, validation.default_rules())
    changed = [
        method
        for method in METHODS
        if method_of(fold_of(synthetic_outcome, "EC20"), method)["fit_sha256"]
        != method_of(fold_of(outcome, "EC20"), method)["fit_sha256"]
    ]
    assert set(changed) == set(METHODS)


def test_matrix_and_coverage(synthetic_outcome: validation.Outcome) -> None:
    matrix = validation.confusion(synthetic_outcome.validation)
    for method in METHODS:
        block = matrix[matrix["method"] == method]
        assert len(block) == 4
        assert list(block.columns[2:]) == [
            "Piperine",
            "Cmpd 1",
            "Cmpd 2",
            "Cmpd 3",
            "abstain",
        ]
        assert int(block[block.columns[2:]].to_numpy().sum()) == 12
    coverage = validation.coverage(synthetic_outcome.validation)
    for row in coverage:
        assert row["attempts"] == 12
        assert row["correct"] + row["wrong"] + row["abstain"] == 12
        if row["decided"]:
            assert 0.0 <= row["correct_of_decided"] <= 1.0
        else:
            assert row["correct_of_decided"] is None


def test_abstain_on_a_tie() -> None:
    wells = _count_wells(
        {"Piperine": 50.0, "Cmpd 1": 50.0, "Cmpd 2": 80.0, "Cmpd 3": 95.0}
    )
    rules = validation.default_rules()
    rules["methods"] = ["count"]
    outcome = validation.evaluate(wells, _count_features(), rules)
    row = outcome.validation.set_index("condition_id").loc["piperine_ec20"]
    assert row["status"] == "abstain"
    assert row["predicted"] == ""
    assert "tie" in row["reason"]
    assert float(row["gap"]) == pytest.approx(0.0)


def test_abstain_when_a_score_is_not_numeric() -> None:
    """A held-out profile that is flat in z units leaves the correlation undefined."""
    wells, features = _profile_design()
    rules = validation.default_rules()
    rules["methods"] = ["full"]
    outcome = validation.evaluate(wells, features, rules)
    entry = method_of(fold_of(outcome, "EC20"), "full")
    assert len(entry["selected_ids"]) >= 2
    table = outcome.validation.set_index("condition_id")
    row = table.loc["piperine_ec20"]
    assert row["status"] == "abstain"
    assert row["predicted"] == ""
    assert "constant_profile" in row["reason"]
    assert pd.isna(row["score_piperine"])
    assert table.loc["cmpd1_ec20", "status"] != "abstain"


def test_near_constant_profile_counts_as_constant() -> None:
    tiny = np.array([2.0, 2.0 + 1e-15, 2.0 - 1e-15])
    assert validation.is_constant(tiny, 1e-12)
    assert not validation.is_constant(np.array([2.0, 2.5, 3.0]), 1e-12)
    assert validation.is_constant(np.array([np.nan, 1.0]), 1e-12)


def test_every_outcome_has_a_reason_when_it_abstains(
    synthetic_outcome: validation.Outcome,
) -> None:
    table = synthetic_outcome.validation
    abstained = table[table["status"] == "abstain"]
    assert abstained["reason"].ne("").all()
    assert (abstained["predicted"] == "").all()
    decided = table[table["status"] != "abstain"]
    assert decided["predicted"].ne("").all()
    assert set(table["status"]) <= {"correct", "wrong", "abstain"}


def test_fit_hash_is_not_the_hash_of_the_whole_input(
    synthetic_outcome: validation.Outcome, synthetic_wells: pd.DataFrame
) -> None:
    whole = hashlib.sha256(
        synthetic_wells.to_csv(index=False).encode("utf-8")
    ).hexdigest()
    for fold in synthetic_outcome.folds:
        for entry in fold["methods"]:
            assert entry["fit_sha256"] != whole
            assert entry["template_sha256"] != whole
            assert "dmso_mean" in entry["fit"]


@pytest.mark.skipif(
    not (REPO / "data" / "raw" / "main-task" / SNAPSHOT["file"]).is_file(),
    reason="blocker: organizer CSV absent, fold feature sizes stay unverified, owner Person 1",
)
@pytest.mark.parametrize("method", sorted(EXPECTED_SIZES))
def test_fold_sizes_on_the_checked_input(method: str) -> None:
    from tests.main.test_warmup_audit import read_raw

    features = pd.read_csv(REPO / "contracts" / "main_features.csv")
    mapping = pd.read_csv(REPO / "contracts" / "main_map.csv")
    wells = read_raw(
        REPO / "data" / "raw" / "main-task" / SNAPSHOT["file"], features, mapping
    )
    outcome = validation.evaluate(wells, features, validation.default_rules())
    for level, expected in EXPECTED_SIZES[method].items():
        entry = method_of(fold_of(outcome, level), method)
        assert len(entry["selected_ids"]) == expected, (method, level)


DEVIATIONS = {
    ("Piperine", "EC50"): (1.0, -2.0, 0.5, 2.5),
    ("Piperine", "EC90"): (2.0, -3.0, 1.0, 3.0),
    ("Cmpd 1", "EC20"): (-1.0, 2.0, -2.5, 0.5),
    ("Cmpd 1", "EC50"): (-2.0, 2.5, -1.0, 1.5),
    ("Cmpd 1", "EC90"): (-3.0, 3.0, -0.5, 2.0),
    ("Cmpd 2", "EC20"): (0.5, 0.5, 3.0, -2.0),
    ("Cmpd 2", "EC50"): (1.5, -0.5, 2.0, -3.0),
    ("Cmpd 2", "EC90"): (2.5, 1.0, 2.5, -1.0),
    ("Cmpd 3", "EC20"): (-0.5, -1.5, -3.0, -0.5),
    ("Cmpd 3", "EC50"): (-1.5, -2.5, -2.0, -2.5),
    ("Cmpd 3", "EC90"): (-2.5, -1.0, -1.5, -1.5),
}
CONTROL_VALUES = {
    "f001": [100.0, 110.0, 90.0, 100.0],
    "f002": [50.0, 52.0, 48.0, 54.0],
    "f003": [20.0, 25.0, 15.0, 24.0],
    "f004": [7.0, 9.0, 6.0, 8.0],
}


def _profile_design() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Four features where Piperine EC20 sits exactly two SD away on every axis."""
    features = pd.DataFrame(
        {
            "feature_id": ["f001", "f002", "f003", "f004"],
            "source_label": [
                "Nuclei Nuclei Count wv1",
                "Nuclei Area wv1",
                "Cells Area wv3",
                "Cells Intensity wv5",
            ],
            "object": ["Nuclei", "Nuclei", "Cells", "Cells"],
            "measurement": ["Nuclei Count", "Area", "Area", "Intensity"],
            "channel": ["wv1", "wv1", "wv3", "wv5"],
            "priority": [1, 2, 3, 4],
            "is_direct_count": [1, 0, 0, 0],
        }
    )
    names = list(CONTROL_VALUES)
    mean = {name: float(np.mean(CONTROL_VALUES[name])) for name in names}
    sd = {name: float(np.std(CONTROL_VALUES[name], ddof=1)) for name in names}
    rows = []
    for position, well in enumerate(("B02", "B03", "B04", "B05")):
        rows.append(
            {
                "well": well,
                "condition_id": "dmso",
                "compound": "DMSO",
                "ec": "",
                "replicate": position + 1,
                **{name: CONTROL_VALUES[name][position] for name in names},
            }
        )
    keys = {
        "Piperine": "piperine",
        "Cmpd 1": "cmpd1",
        "Cmpd 2": "cmpd2",
        "Cmpd 3": "cmpd3",
    }
    letters = dict(zip(keys, "CFIL", strict=True))
    for compound, key in keys.items():
        for index, level in enumerate(LEVELS):
            for replicate in range(4):
                if (compound, level) in DEVIATIONS:
                    shift = DEVIATIONS[(compound, level)]
                    jitter = 0.05 * replicate
                    values = {
                        name: mean[name] + (shift[position] + jitter) * sd[name]
                        for position, name in enumerate(names)
                    }
                else:
                    values = {name: mean[name] + 2.0 * sd[name] for name in names}
                rows.append(
                    {
                        "well": f"{letters[compound]}{index}{replicate}",
                        "condition_id": f"{key}_{level.lower()}",
                        "compound": compound,
                        "ec": level,
                        "replicate": replicate + 1,
                        **values,
                    }
                )
    return pd.DataFrame(rows), features


def _count_features() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "feature_id": ["f001", "f088"],
            "source_label": ["Nuclei Nuclei Count wv1", "Cells Cell Count wv3"],
            "object": ["Nuclei", "Cells"],
            "measurement": ["Nuclei Count", "Cell Count"],
            "channel": ["wv1", "wv3"],
            "priority": [1, 88],
            "is_direct_count": [1, 1],
        }
    )


def _count_wells(percent: dict[str, float]) -> pd.DataFrame:
    """Four compounds whose counts give two identical count templates."""
    rows = []
    for position, well in enumerate(("B02", "B03", "B04", "B05")):
        rows.append(
            {
                "well": well,
                "condition_id": "dmso",
                "compound": "DMSO",
                "ec": "",
                "replicate": position + 1,
                "f001": 100.0 + position,
                "f088": 200.0 + position * 3,
            }
        )
    keys = {
        "Piperine": "piperine",
        "Cmpd 1": "cmpd1",
        "Cmpd 2": "cmpd2",
        "Cmpd 3": "cmpd3",
    }
    letters = dict(zip(keys, "CFIL", strict=True))
    for compound, value in percent.items():
        for index, level in enumerate(LEVELS):
            for replicate in range(4):
                rows.append(
                    {
                        "well": f"{letters[compound]}{index}{replicate}",
                        "condition_id": f"{keys[compound]}_{level.lower()}",
                        "compound": compound,
                        "ec": level,
                        "replicate": replicate + 1,
                        "f001": value + replicate * 0.1,
                        "f088": value * 2 + replicate * 0.2,
                    }
                )
    return pd.DataFrame(rows)


def test_score_columns_preserve_labels_under_permutation(
    synthetic_wells, features, synthetic_outcome
):
    rules = validation.default_rules()
    rules["compounds"] = list(reversed(validation.CANONICAL_COMPOUNDS))
    actual = validation.evaluate(synthetic_wells, features, rules)
    pd.testing.assert_frame_equal(actual.validation, synthetic_outcome.validation)


@pytest.mark.parametrize(
    "order",
    [
        ["Piperine", "Cmpd 1", "Cmpd 2"],
        ["Piperine", "Cmpd 1", "Cmpd 2", "Cmpd 3", "Cmpd 3"],
        ["Piperine", "Cmpd 1", "Cmpd 2", "Unknown"],
    ],
)
def test_score_columns_reject_invalid_label_set(synthetic_wells, features, order):
    with pytest.raises(ValueError, match="compound"):
        validation.evaluate(synthetic_wells, features, {"compounds": order})


@pytest.mark.skipif(
    not (REPO / "data" / "raw" / "main-task" / SNAPSHOT["file"]).is_file(),
    reason="organizer CSV absent",
)
def test_real_heldout_values_cannot_change_trained_parameters(features):
    from tests.main.test_warmup_audit import read_raw

    mapping = pd.read_csv(REPO / "contracts" / "main_map.csv")
    path = REPO / "data" / "raw" / "main-task" / SNAPSHOT["file"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == SNAPSHOT["sha256"]
    wells = read_raw(path, features, mapping)
    original = validation.evaluate(wells, features)
    numeric = list(features.feature_id)
    for level in LEVELS:
        altered = wells.copy()
        heldout = altered.ec == level
        assert heldout.sum() == 16
        altered.loc[heldout, numeric] = 3.5 * altered.loc[heldout, numeric] + 17
        modified = validation.evaluate(altered, features)
        for method in METHODS:
            before = method_of(fold_of(original, level), method)
            after = method_of(fold_of(modified, level), method)
            assert before == after
