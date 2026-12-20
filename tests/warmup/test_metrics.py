import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from enamine.ingest.read import read_main
from enamine.warmup.metrics import reproducibility, rms, run


@pytest.fixture
def wells():
    return read_main(Path("tests/fixtures/synthetic/main/input.csv"), Path("contracts"))


def test_rms_and_six_pair_median():
    assert rms([3, -4]) == pytest.approx(np.sqrt(12.5))
    median, valid, signal, reason = reproducibility([1, 0.75, 0.2, 0.85, 1, 0])
    assert (median, valid, signal, reason) == (0.8, 6, "signal", "")
    for direction, expected in ((0, "weak"), (1, "signal")):
        assert reproducibility([np.nextafter(0.8, direction)] * 6)[2] == expected
    median, valid, signal, reason = reproducibility([1, 1, 1, 1, 1, np.nan])
    assert np.isnan(median) and valid == 5 and signal == "unknown" and reason


def test_synthetic_tables(wells, tmp_path):
    out = tmp_path / "main"
    manifest = run(wells, out)
    assert manifest == out / "manifest.json"
    info = json.loads(manifest.read_text())
    assert info["synthetic"] and len(info["artifacts"]) == 6
    schema = json.loads(Path("contracts/io.json").read_text())["csv"]
    selection = pd.read_csv(out / "selection.csv")
    retained = selection.loc[selection.decision == "keep", "feature_id"].tolist()
    assert len(retained) == info["n_features"]
    for table in ["wells", "selection", "pairs", "warmup"]:
        assert list(pd.read_csv(out / f"{table}.csv")) == schema[f"main/{table}.csv"]
    z = pd.read_csv(out / "z_wells.csv")
    profiles = pd.read_csv(out / "profiles.csv")
    assert list(z) == ["well", "condition_id", *retained]
    assert list(profiles) == ["condition_id", *retained]
    expected = z.groupby("condition_id")[retained].median()
    pd.testing.assert_frame_equal(
        profiles.set_index("condition_id").sort_index(), expected
    )
    summary = pd.read_csv(out / "warmup.csv").set_index("condition_id")
    assert len(summary) == 13
    assert summary.loc["dmso", "count_cv"] == pytest.approx(np.sqrt(800 / 3) / 100)
    assert summary.loc["dmso", "count_pct_dmso"] == 100
    assert summary.loc["dmso", "rms"] == pytest.approx(rms(expected.loc["dmso"]))
    pairs = pd.read_csv(out / "pairs.csv")
    assert len(pairs) == 78 and (pairs.well_a < pairs.well_b).all()
    assert not pairs.duplicated(["well_a", "well_b"]).any()
    assert pairs.groupby("condition_id").size().eq(6).all()
    with pytest.raises(FileExistsError):
        run(wells, out)


def test_count_before_selection_and_zero_group(wells, tmp_path):
    wells.loc[wells.condition_id == "dmso", "f001"] = 100
    wells.loc[wells.condition_id == "cmpd2_ec20", "f001"] = 0
    out = tmp_path / "main"
    run(wells, out)
    assert "f001" not in pd.read_csv(out / "z_wells.csv")
    summary = pd.read_csv(out / "warmup.csv").set_index("condition_id")
    row = summary.loc["cmpd2_ec20"]
    assert row.count_mean == row.count_pct_dmso == 0
    assert pd.isna(row.count_cv) and "zero" in row.reason
    assert summary.loc["dmso", "count_cv"] == 0


def test_zero_control_count_blocks_run(wells, tmp_path):
    wells.loc[wells.condition_id == "dmso", "f001"] = 0
    with pytest.raises(ValueError, match="DMSO"):
        run(wells, tmp_path / "main")


def test_constant_replicate_keeps_invalid_pairs(wells, tmp_path):
    ids = wells.columns[5:]
    wells.loc[wells.well == "O02", ids] = (
        wells.loc[wells.condition_id == "dmso", ids].mean().to_numpy()
    )
    out = tmp_path / "main"
    run(wells, out)
    pairs = pd.read_csv(out / "pairs.csv")
    invalid = pairs[pairs.well_a == "O02"]
    assert len(invalid) == 3 and invalid.r.isna().all() and invalid.reason.notna().all()
    summary = pd.read_csv(out / "warmup.csv").set_index("condition_id")
    row = summary.loc["cmpd2_ec20"]
    assert row.signal == "unknown" and row.valid_pairs == 3
    assert pd.isna(row.median_r) and pd.notna(row.reason)
