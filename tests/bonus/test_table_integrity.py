"""Bonus facts are checked against X wells independently of the inventory."""

import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from enamine.bonus import run
from enamine.pack.manifest import inventory
from enamine.pack.verify import verify_stage

REAL = Path("data/raw/bonus-task")
CACHE = Path("references/cache")
pytestmark = pytest.mark.skipif(
    not REAL.is_dir() or not CACHE.is_dir(), reason="real table or extracts absent"
)


@pytest.fixture(scope="module")
def unrevised_stage(tmp_path_factory):
    repo = Path.cwd()
    root = tmp_path_factory.mktemp("bonus_without_review")
    for name in ("contracts", "configs", "uv.lock", "docs"):
        (root / name).symlink_to(repo / name)
    (root / "references").mkdir()
    for item in (repo / "references").iterdir():
        if item.name != "reviewed.json":
            (root / "references" / item.name).symlink_to(item)
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(root)
        out = root / "run" / "bonus"
        run(repo / REAL, out, Path("configs/bonus.toml"))
        verify_stage(out)
        assert (out / "joint_summary.csv").is_file()
        assert not (out / "decision.csv").exists()
        assessment = json.loads((out / "assessment.json").read_text())
        assert assessment["expert_review"]["status"] == "withheld"
    return root, out


@pytest.fixture
def stage_copy(unrevised_stage, tmp_path, monkeypatch):
    root, source = unrevised_stage
    monkeypatch.chdir(root)
    out = tmp_path / source.parent.name / "bonus"
    shutil.copytree(source, out)
    yield out
    shutil.rmtree(out)


@pytest.mark.parametrize(
    ("table_name", "field", "value"),
    [
        ("x_counts", "nuclei_mean", "987654321"),
        ("x_counts", "cells_mean", "987654321"),
        ("x_counts", "nuclei_pct_dmso", "91"),
        ("x_counts", "cells_pct_dmso", "NaN"),
        ("x_counts", "n_wells", "11.0"),
        ("x_counts", "comment", "invented comment"),
        ("x_counts", "condition_id", "x_ec99"),
        ("x_counts", None, "drop"),
        ("x_counts", None, "add"),
        ("x_profiles", "feature_id", "x999"),
        ("x_profiles", "direction", "invented"),
        ("x_profiles", "delta", "987654321"),
        ("x_profiles", "delta", ""),
        ("x_effects", "feature_id", "x999"),
        ("x_effects", "ec", "EC80"),
        ("x_effects", None, "reorder"),
        ("x_effects", "median_pct", "broken"),
        ("x_effects", "paired_row_pct", "Inf"),
        ("wells", "compound", "X"),
        ("wells", "replicate", "1.0"),
    ],
)
def test_rehashed_table_tampering_is_rejected(stage_copy, table_name, field, value):
    path = stage_copy / f"{table_name}.csv"
    rows = pd.read_csv(path, dtype=str, keep_default_na=False)
    if value == "drop":
        rows = rows.iloc[1:]
    elif value == "add":
        rows.loc[len(rows)] = rows.iloc[0]
        rows.loc[len(rows) - 1, "condition_id"] = "x_ec99"
    elif value == "reorder":
        rows = rows.iloc[::-1]
    else:
        assert rows.loc[0, field] != value
        rows.loc[0, field] = value
    rows.to_csv(path, index=False)

    with pytest.raises(ValueError, match="Artifact mismatch"):
        verify_stage(stage_copy)
    manifest = stage_copy / "manifest.json"
    metadata = json.loads(manifest.read_text())
    metadata["artifacts"] = inventory(stage_copy)
    manifest.write_text(json.dumps(metadata))
    with pytest.raises(
        ValueError,
        match="differs from the X wells|differs from the scope map|Wrong keys|duplicate key",
    ):
        verify_stage(stage_copy)
