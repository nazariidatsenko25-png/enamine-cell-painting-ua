"""P3.3 · the X branch stands alone and never borrows the 4T1 warm-up rules."""

import ast
import math
import re
import shutil
import statistics
import sys
import types
from pathlib import Path

import pandas as pd
import pytest

from enamine.bonus.profile import count_summary, summarize
from enamine.bonus.read import BonusInputError, read_bonus

CONTRACTS = Path("contracts")
FIXTURE = Path("tests/fixtures/synthetic/bonus")
PACKAGE = Path("src/enamine/bonus")
FEATURES = [f"x{i:03d}" for i in range(1, 20)]
LEVELS = ["EC20", "EC50", "EC80"]
PROFILE_COLUMNS = [
    "ec",
    "feature_id",
    "raw_1",
    "raw_2",
    "raw_3",
    "ctrl_mean",
    "ctrl_sd",
    "median_raw",
    "delta",
    "median_z",
    "direction",
    "n_same",
    "reason",
]
COUNT_COLUMNS = [
    "condition_id",
    "n_wells",
    "nuclei_mean",
    "nuclei_pct_dmso",
    "cells_mean",
    "cells_pct_dmso",
    "comment",
]
FORBIDDEN_IMPORTS = ("enamine.warmup", "enamine.main", "enamine.ingest")
FORBIDDEN_NAMES = ("rms", "signal_min", "abs_r_max", "cv_min", "median_r")


@pytest.fixture
def wells() -> pd.DataFrame:
    return read_bonus(FIXTURE / "input.csv", CONTRACTS)


def with_values(
    wells: pd.DataFrame, feature: str, values: dict[str, float]
) -> pd.DataFrame:
    column = wells["well"].map(values).fillna(wells[feature]).astype("float64")
    return wells.assign(**{feature: column})


def test_runs_without_any_4t1_file(tmp_path):
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    for name in ("bonus_map.csv", "bonus_features.csv"):
        shutil.copy(CONTRACTS / name, contracts / name)
    wells = read_bonus(FIXTURE / "input.csv", contracts)
    assert len(summarize(wells)) == 57
    assert len(count_summary(wells)) == 4


def test_bonus_package_does_not_import_4t1_code():
    for path in sorted(PACKAGE.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                prefix = "enamine." if node.level == 2 else ""
                names = [prefix + (node.module or "")]
            else:
                continue
            for name in names:
                assert not name.startswith(FORBIDDEN_IMPORTS), f"{path}: {name}"


def test_bonus_package_has_no_warmup_rules():
    for path in sorted(PACKAGE.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = {
            node.id.lower() for node in ast.walk(tree) if isinstance(node, ast.Name)
        }
        names |= {
            node.attr.lower()
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute)
        }
        names |= {
            node.name.lower()
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
        }
        for word in FORBIDDEN_NAMES:
            pattern = re.compile(rf"(^|_){re.escape(word)}(_|$)")
            assert not any(pattern.search(name) for name in names), f"{path}: {word}"
        numbers = {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, float)
        }
        assert 0.8 not in numbers and 0.95 not in numbers, path


def test_warmup_fit_is_never_called(monkeypatch, wells):
    def explode(*args, **kwargs):
        raise AssertionError("4T1 warm-up must not be used for X")

    fake = types.ModuleType("enamine.warmup.select")
    fake.fit = explode
    fake.transform = explode
    monkeypatch.setitem(sys.modules, "enamine.warmup.select", fake)
    assert len(summarize(wells)) == 57


def test_profile_shape_and_keys(wells):
    profiles = summarize(wells)
    assert list(profiles.columns) == PROFILE_COLUMNS
    assert len(profiles) == 57
    assert not profiles.duplicated(["ec", "feature_id"]).any()
    assert profiles["ec"].tolist() == [ec for ec in LEVELS for _ in FEATURES]
    assert profiles["feature_id"].tolist() == FEATURES * 3
    assert set(profiles["direction"]) <= {"up", "down", "flat"}
    assert profiles["n_same"].between(0, 3).all()


def test_numbers_follow_c3(wells):
    profiles = summarize(wells).set_index(["ec", "feature_id"])
    control = wells[wells["condition_id"] == "dmso"]
    for ec in LEVELS:
        treated = wells[wells["ec"] == ec].sort_values("replicate")
        for feature in ("x002", "x011", "x018"):
            row = profiles.loc[(ec, feature)]
            raw = treated[feature].tolist()
            ctrl = control[feature].tolist()
            assert [row["raw_1"], row["raw_2"], row["raw_3"]] == raw
            assert row["ctrl_mean"] == pytest.approx(statistics.fmean(ctrl))
            assert row["ctrl_sd"] == pytest.approx(statistics.stdev(ctrl))
            assert row["median_raw"] == statistics.median(raw)
            assert row["delta"] == pytest.approx(
                statistics.median(raw) - statistics.median(ctrl)
            )
            assert row["median_z"] == pytest.approx(
                (statistics.median(raw) - statistics.fmean(ctrl))
                / statistics.stdev(ctrl)
            )


def test_replicates_follow_i_j_k_order(wells):
    marked = with_values(wells, "x002", {"I16": 1.0, "J16": 2.0, "K16": 3.0})
    shuffled = marked.sample(frac=1.0, random_state=7).reset_index(drop=True)
    row = summarize(shuffled).set_index(["ec", "feature_id"]).loc[("EC50", "x002")]
    assert [row["raw_1"], row["raw_2"], row["raw_3"]] == [1.0, 2.0, 3.0]


def test_direction_and_n_same_use_control_median(wells):
    control_wells = wells.loc[wells["condition_id"] == "dmso", "well"].tolist()
    values = dict(zip(control_wells, [10.0] * 6 + [20.0] * 5, strict=True))
    values |= {"I15": 30.0, "J15": 5.0, "K15": 40.0}
    values |= {"I16": 1.0, "J16": 2.0, "K16": 50.0}
    values |= {"I17": 10.0, "J17": 10.0, "K17": 99.0}
    profiles = summarize(with_values(wells, "x003", values)).set_index(
        ["ec", "feature_id"]
    )

    up = profiles.loc[("EC80", "x003")]
    assert (up["delta"], up["direction"], up["n_same"]) == (20.0, "up", 2)
    down = profiles.loc[("EC50", "x003")]
    assert (down["delta"], down["direction"], down["n_same"]) == (-8.0, "down", 2)
    flat = profiles.loc[("EC20", "x003")]
    assert (flat["delta"], flat["direction"], flat["n_same"]) == (0.0, "flat", 2)


def test_constant_control_keeps_delta_and_explains_missing_z(wells):
    control_wells = wells.loc[wells["condition_id"] == "dmso", "well"].tolist()
    values = dict.fromkeys(control_wells, 7.0) | {"I15": 9.0, "J15": 10.0, "K15": 11.0}
    profiles = summarize(with_values(wells, "x004", values)).set_index(
        ["ec", "feature_id"]
    )
    row = profiles.loc[("EC80", "x004")]
    assert row["ctrl_sd"] == 0.0
    assert row["delta"] == 3.0
    assert row["direction"] == "up"
    assert math.isnan(row["median_z"])
    assert "ctrl_sd=0" in row["reason"]


def test_sign_conflict_between_z_and_delta_is_reported(wells):
    control_wells = wells.loc[wells["condition_id"] == "dmso", "well"].tolist()
    values = dict(zip(control_wells, [10.0] * 6 + [100.0] * 5, strict=True))
    values |= {"I15": 20.0, "J15": 20.0, "K15": 20.0}
    profiles = summarize(with_values(wells, "x006", values)).set_index(
        ["ec", "feature_id"]
    )
    row = profiles.loc[("EC80", "x006")]
    assert row["delta"] > 0 > row["median_z"]
    assert "sign" in row["reason"]


def test_counts_are_reported_separately(wells):
    counts = count_summary(wells)
    assert list(counts.columns) == COUNT_COLUMNS
    assert counts["condition_id"].tolist() == ["dmso", "x_ec20", "x_ec50", "x_ec80"]
    assert counts["n_wells"].tolist() == [11, 3, 3, 3]
    control = wells[wells["condition_id"] == "dmso"]
    for _, row in counts.iterrows():
        group = wells[wells["condition_id"] == row["condition_id"]]
        assert row["nuclei_mean"] == pytest.approx(group["x001"].mean())
        assert row["cells_mean"] == pytest.approx(group["x005"].mean())
        assert row["nuclei_pct_dmso"] == pytest.approx(
            100 * group["x001"].mean() / control["x001"].mean()
        )
        assert row["cells_pct_dmso"] == pytest.approx(
            100 * group["x005"].mean() / control["x005"].mean()
        )
    assert counts.loc[0, "nuclei_pct_dmso"] == pytest.approx(100.0)


def test_zero_control_count_blocks_percentages(wells):
    control_wells = wells.loc[wells["condition_id"] == "dmso", "well"].tolist()
    zeroed = with_values(wells, "x001", dict.fromkeys(control_wells, 0.0))
    counts = count_summary(zeroed)
    assert counts["nuclei_pct_dmso"].isna().all()
    assert counts["cells_pct_dmso"].notna().all()
    assert counts["comment"].str.contains("nuclei").all()


def test_lost_replicate_blocks(wells):
    with pytest.raises(BonusInputError, match="EC80"):
        summarize(wells[wells["well"] != "K15"])


def test_input_is_not_mutated(wells):
    before = wells.copy(deep=True)
    summarize(wells)
    count_summary(wells)
    pd.testing.assert_frame_equal(wells, before)
