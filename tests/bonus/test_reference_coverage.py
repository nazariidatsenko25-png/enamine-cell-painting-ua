"""Reference coverage must survive archived reads and detect incomplete extracts."""

import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from enamine.bonus import run
from enamine.bonus.assessment import _reference_state

RAW = Path("data/raw/bonus-task")
CONFIG = Path("configs/bonus.toml")
REFERENCES = Path("references")
CACHE = REFERENCES / "cache"
PLATE = "CP1-SC1-01"
pytestmark = pytest.mark.skipif(
    not RAW.is_dir() or not CACHE.is_dir(), reason="real inputs absent"
)


def _copy_references(target):
    shutil.copytree(REFERENCES, target, ignore=shutil.ignore_patterns("cache"))
    for source in CACHE.glob("*/*.csv"):
        link = target / source.relative_to(REFERENCES)
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(source.resolve())
    return target


def _frame(stage, name):
    return pd.read_csv(stage / f"{name}.csv", dtype=str, keep_default_na=False)


def _assessment(stage):
    return json.loads((stage / "assessment.json").read_text())


@pytest.fixture(scope="module")
def complete_stage(tmp_path_factory):
    stage = tmp_path_factory.mktemp("coverage-full") / "bonus"
    run(RAW, stage, CONFIG)
    return stage


def test_table_coverage_detects_missing_plate_with_all_compounds(
    complete_stage, tmp_path
):
    have = {"joint_observations.csv", "reference_signs.csv"}
    for name in sorted(have):
        table = _frame(complete_stage, Path(name).stem)
        reduced = table.loc[table["plate_id"] != PLATE]
        if name == "joint_observations.csv":
            assert len(reduced) == 482
            assert reduced["edge_ok"].eq("1").sum() == 388
            pairs = ["dataset", "ref_compound"]
            assert set(reduced[pairs].itertuples(index=False, name=None)) == set(
                table[pairs].itertuples(index=False, name=None)
            )
        reduced.to_csv(tmp_path / name, index=False)
    state = _reference_state(tmp_path, REFERENCES, have)
    assert state["computed_signs"] == 2716
    assert state["status"] == "partial"


def test_archive_coverage_uses_provenance_without_local_cache(complete_stage, tmp_path):
    references = tmp_path / "references"
    shutil.copytree(REFERENCES, references, ignore=shutil.ignore_patterns("cache"))
    manifest = json.loads((complete_stage / "manifest.json").read_text())
    inputs = manifest["reference_inputs"]
    have = {"joint_observations.csv", "reference_signs.csv"}
    state = _reference_state(complete_stage, references, have, reference_inputs=inputs)
    assert state["status"] == "complete"
    assert state["computed_signs"] == 2758
    assert state["observations"] == 394
    assert state["edge_excluded_compounds"]

    cache_entry = next(name for name in inputs if name.startswith("cache/"))
    inputs[cache_entry] = "f" * 64
    state = _reference_state(complete_stage, references, have, reference_inputs=inputs)
    assert state["status"] == "partial"


@pytest.mark.parametrize(
    ("field", "value"),
    [("plate_id", "OTHER-PLATE"), ("slice", "OTHER-SLICE"), ("pct_x003", "")],
)
def test_equal_number_of_rows_cannot_hide_changes(
    complete_stage, tmp_path, field, value
):
    have = {"joint_observations.csv", "reference_signs.csv"}
    shutil.copy(complete_stage / "reference_signs.csv", tmp_path)
    observations = _frame(complete_stage, "joint_observations")
    observations.loc[0, field] = value
    observations.to_csv(tmp_path / "joint_observations.csv", index=False)
    state = _reference_state(tmp_path, REFERENCES, have)
    assert state["status"] == "partial"


@pytest.mark.parametrize("removed", [f"{PLATE}__etoposide.csv", f"{PLATE}__*.csv"])
def test_missing_extracts_in_real_run(complete_stage, tmp_path, removed):
    refs = _copy_references(tmp_path / "references")
    matches = list((refs / "cache" / "JUMP").glob(removed))
    assert matches
    for path in matches:
        path.unlink()
    stage = tmp_path / "run" / "bonus"
    run(RAW, stage, CONFIG, refs)
    expected = _frame(complete_stage, "joint_observations")
    found = _frame(stage, "joint_observations")
    fields = ["dataset", "ref_compound"]
    assert set(expected[fields].itertuples(index=False, name=None)) == set(
        found[fields].itertuples(index=False, name=None)
    )
    info = _assessment(stage)
    assert info["references"]["status"] == "partial"
    assert info["comparison"] == "done"
    assert info["expert_review"]["status"] == "withheld"
    assert not {"decision.csv", "joint_decision.csv", "moa.md"} & {
        path.name for path in stage.iterdir()
    }


def test_empty_cache_does_not_claim_comparison(tmp_path):
    refs = tmp_path / "references"
    shutil.copytree(REFERENCES, refs, ignore=shutil.ignore_patterns("cache"))
    (refs / "cache").mkdir()
    stage = tmp_path / "run" / "bonus"
    run(RAW, stage, CONFIG, refs)
    assert (stage / "evidence.csv").exists()
    info = _assessment(stage)
    assert info["references"]["computed_signs"] == 0
    assert info["references"]["status"] == "absent"
    assert info["comparison"] == "absent"
