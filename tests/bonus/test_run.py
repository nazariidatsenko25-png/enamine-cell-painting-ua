"""P3.5 · the bonus stage writes a folder the shared verifier accepts."""

import hashlib
import json
from pathlib import Path

import pytest

from enamine.bonus import run
from enamine.pack.manifest import read_manifest
from enamine.pack.verify import verify_stage

FIXTURE = Path("tests/fixtures/synthetic/bonus")
CONFIG = Path("configs/bonus.toml")
REAL = Path("data/raw/bonus-task")
CACHE = Path("references/cache")
CORE = {"wells.csv", "x_profiles.csv", "x_counts.csv", "x_effects.csv",
        "assessment.json", "figures/x.png"}  # fmt: skip
FULL = CORE | {"reference_plan.csv", "reference_signs.csv", "evidence.csv",
               "joint_observations.csv", "joint_compounds.csv", "joint_summary.csv",
               "joint_sensitivity.csv", "joint_ranking.csv", "joint_magnitude.csv",
               "joint_discrimination.csv",
               "decision.csv", "joint_decision.csv", "moa.md", "extended_v4.json"}  # fmt: skip


def synthetic_config(tmp_path: Path) -> Path:
    path = tmp_path / "base.toml"
    path.write_text(Path("configs/base.toml").read_text() + "\nsynthetic = true\n")
    return path


def test_synthetic_run_is_core_only_and_verifies(tmp_path: Path) -> None:
    out = tmp_path / "run01" / "bonus"
    manifest = run(FIXTURE, out, CONFIG)
    assert manifest == out / "manifest.json"
    info = read_manifest(manifest)
    assert info["stage"] == "bonus" and info["synthetic"] is True
    assert info["status"] == "incomplete"
    assert any("synthetic" in warning for warning in info["warnings"])
    assert {item["path"] for item in info["artifacts"]} == CORE
    rows = {item["path"]: item["rows"] for item in info["artifacts"]}
    assert (rows["wells.csv"], rows["x_profiles.csv"], rows["x_counts.csv"]) == (
        20,
        57,
        4,
    )
    verify_stage(out, config=synthetic_config(tmp_path))


def test_repeat_run_gives_identical_artifacts(tmp_path: Path) -> None:
    first = read_manifest(run(FIXTURE, tmp_path / "a" / "bonus", CONFIG))
    second = read_manifest(run(FIXTURE, tmp_path / "b" / "bonus", CONFIG))
    assert first["artifacts"] == second["artifacts"]
    assert first["input_sha256"] == second["input_sha256"]


def test_existing_folder_is_not_overwritten(tmp_path: Path) -> None:
    out = tmp_path / "run01" / "bonus"
    run(FIXTURE, out, CONFIG)
    with pytest.raises(FileExistsError):
        run(FIXTURE, out, CONFIG)


def test_missing_input_is_reported(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="bonus"):
        run(tmp_path, tmp_path / "run01" / "bonus", CONFIG)


def test_altered_organiser_table_is_refused(tmp_path: Path) -> None:
    """A file under the organiser name with another hash is an error, not a fixture."""
    snapshot = json.loads(Path("contracts/snapshot.json").read_text())["bonus"]
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / snapshot["file"]).write_bytes((FIXTURE / "input.csv").read_bytes())
    out = tmp_path / "run01" / "bonus"
    with pytest.raises(ValueError, match=snapshot["file"]):
        run(raw, out, CONFIG)
    assert not out.exists()


@pytest.mark.skipif(not REAL.is_dir(), reason="organiser table absent")
def test_real_table_with_appended_newline_is_refused_with_both_hashes(
    tmp_path: Path,
) -> None:
    """One extra byte on the real table is a version error naming file and both hashes."""
    snapshot = json.loads(Path("contracts/snapshot.json").read_text())["bonus"]
    raw = tmp_path / "raw"
    raw.mkdir()
    altered = (REAL / snapshot["file"]).read_bytes() + b"\n"
    (raw / snapshot["file"]).write_bytes(altered)
    actual = hashlib.sha256(altered).hexdigest()
    out = tmp_path / "run01" / "bonus"
    with pytest.raises(ValueError) as caught:
        run(raw, out, CONFIG)
    message = str(caught.value)
    assert snapshot["file"] in message
    assert snapshot["sha256"] in message and actual in message
    assert not out.exists()


@pytest.mark.skipif(
    not REAL.is_dir() or not CACHE.is_dir(),
    reason="real table or reference extracts absent",
)
def test_real_run_carries_the_full_comparison(tmp_path: Path) -> None:
    out = tmp_path / "real01" / "bonus"
    info = read_manifest(run(REAL, out, CONFIG))
    snapshot = json.loads(Path("contracts/snapshot.json").read_text())["bonus"]
    assert info["synthetic"] is False and info["input_sha256"] == snapshot["sha256"]
    assert {item["path"] for item in info["artifacts"]} == FULL
    assert info["status"] == "incomplete"
    verify_stage(out, config=Path("configs/base.toml"))
    from enamine.bonus import verify_comparison

    (out / "moa.md").write_text("invented mechanism")
    with pytest.raises(ValueError, match="note differs"):
        verify_comparison(out)


@pytest.mark.skipif(not REAL.is_dir(), reason="organiser table absent")
@pytest.mark.parametrize("empty", [False, True])
def test_missing_or_empty_cache_never_publishes_expert_decision(tmp_path, empty):
    import shutil

    references = tmp_path / "references"
    shutil.copytree("references", references, ignore=shutil.ignore_patterns("cache"))
    if empty:
        (references / "cache").mkdir()
    out = tmp_path / "negative" / "bonus"
    info = read_manifest(run(REAL, out, CONFIG, references))
    assert info["status"] == "incomplete"
    assert not (out / "decision.csv").exists()
    assert not (out / "moa.md").exists()
    import pandas as pd

    evidence = pd.read_csv(out / "evidence.csv")
    assert len(evidence) == 285
    assert set(evidence["relation"]) == {"unmapped"}
    # no references, no joint analysis, no hypothesis: only the X profile remains
    assert not list(out.glob("joint_*.csv"))
    import json

    info = json.loads((out / "assessment.json").read_text())
    assert info["profile"]["status"] == "complete"
    assert info["references"]["status"] == "absent"
    assert info["joint_analysis"] == "absent"
    assert info["leading_hypothesis"] is None and info["main_alternative"] is None


@pytest.mark.skipif(
    not REAL.is_dir() or not CACHE.is_dir(), reason="real inputs absent"
)
def test_partial_cache_recomputes_reference_signs_and_withholds_decision(tmp_path):
    import shutil

    import pandas as pd

    from enamine.bonus import verify_comparison

    references = tmp_path / "references"
    shutil.copytree("references", references, ignore=shutil.ignore_patterns("cache"))
    shutil.copytree(CACHE / "LINCS", references / "cache/LINCS")
    out = tmp_path / "partial" / "bonus"
    run(REAL, out, CONFIG, references)
    assert not (out / "decision.csv").exists()
    assert not (out / "moa.md").exists()
    assert not (out / "joint_decision.csv").exists()
    assert (out / "joint_summary.csv").exists()
    import json

    info = json.loads((out / "assessment.json").read_text())
    assert info["references"]["status"] == "partial"
    assert info["leading_hypothesis"] is None
    assert info["expert_review"]["status"] == "withheld"
    verify_comparison(out, references)
    signs = pd.read_csv(out / "reference_signs.csv")
    index = signs.index[signs["review_status"] == "computed"][0]
    signs.loc[index, "delta"] *= 2
    signs.to_csv(out / "reference_signs.csv", index=False)
    with pytest.raises(ValueError, match="reference signs differ"):
        verify_comparison(out, references)


@pytest.mark.skipif(not REAL.is_dir(), reason="real input absent")
def test_corrupt_cache_preserves_profile_but_blocks_comparison(tmp_path):
    import shutil

    references = tmp_path / "references"
    shutil.copytree("references", references, ignore=shutil.ignore_patterns("cache"))
    folder = references / "cache/LINCS"
    folder.mkdir(parents=True)
    (folder / "bad.csv").write_text("wrong,columns\n1,2\n")
    out = tmp_path / "corrupt" / "bonus"
    info = read_manifest(run(REAL, out, CONFIG, references))
    assert info["status"] == "incomplete"
    assert {item["path"] for item in info["artifacts"]} == CORE
    assert any("blocked" in warning for warning in info["warnings"])
