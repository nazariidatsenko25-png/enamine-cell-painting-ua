"""Assessment, expert review binding and regression of the reviewed numbers.

Control numbers below are *expectations of a reviewed version of the data*, used
only to detect drift; no code path reads them.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from enamine.bonus import assessment, effects, joint, review, run, verify_comparison
from enamine.bonus.read import BonusInputError, read_bonus

REAL = Path("data/raw/bonus-task")
CACHE = Path("references/cache")
CONFIG = Path("configs/bonus.toml")
needs_real = pytest.mark.skipif(
    not REAL.is_dir() or not CACHE.is_dir(), reason="real inputs absent"
)
CLASSES = ("A", "B", "C", "D", "E")


@pytest.fixture(scope="module")
def stage(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("assess") / "run" / "bonus"
    run(REAL, out, CONFIG)
    return out


def table(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def copy_references(tmp_path: Path) -> Path:
    target = tmp_path / "references"
    shutil.copytree("references", target, ignore=shutil.ignore_patterns("cache"))
    (target / "cache").symlink_to(Path("references/cache").resolve())
    return target


# ------------------------------------------------------------ regression
@needs_real
def test_reviewed_joint_counts_reproduce(stage):
    summary = table(stage / "joint_summary.csv")
    wells = summary[
        (summary["edge_rule"] == "applied") & (summary["scope"] == "class")
        & (summary["unit"] == "well") & (summary["dataset"] != "ALL")
        & (summary["pattern"] == "triplet")
    ]  # fmt: skip
    got = {
        (r.class_id, r.dataset): (int(r.passed), int(r.total))
        for r in wells.itertuples()
    }
    assert got == {
        ("A", "LINCS"): (60, 90), ("A", "JUMP"): (0, 13),
        ("B", "LINCS"): (1, 15), ("B", "JUMP"): (1, 13),
        ("C", "LINCS"): (12, 12), ("C", "JUMP"): (15, 15),
        ("D", "LINCS"): (64, 110), ("D", "JUMP"): (4, 21),
        ("E", "LINCS"): (29, 75), ("E", "JUMP"): (1, 30),
    }  # fmt: skip
    pooled = summary[
        (summary["edge_rule"] == "applied") & (summary["scope"] == "class")
        & (summary["unit"] == "well") & (summary["dataset"] == "ALL")
        & (summary["pattern"].isin(["with_max", "outside_pair"]))
    ]  # fmt: skip
    by = {
        (r.pattern, r.class_id): (int(r.passed), int(r.total))
        for r in pooled.itertuples()
    }
    assert [by[("with_max", c)][0] for c in CLASSES] == [0, 2, 26, 16, 28]
    assert [by[("outside_pair", c)][0] for c in CLASSES] == [19, 1, 25, 38, 1]
    assert [by[("with_max", c)][1] for c in CLASSES] == [103, 28, 27, 131, 105]
    observations = table(stage / "joint_observations.csv")
    assert (observations["edge_ok"] == "1").sum() == 394
    assert (
        observations["dataset"].eq("LINCS").sum()
        + observations["dataset"].eq("JUMP").sum()
        == 488
    )


@needs_real
def test_reference_signs_count_is_394_by_7(stage):
    signs = table(stage / "reference_signs.csv")
    assert (signs["review_status"] == "computed").sum() == 2758 == 394 * 7


@needs_real
def test_x_effects_reproduce_reviewed_changes():
    wells = read_bonus(
        REAL / "CP_MDA_MB_231_summary_by_well_bonus_task.csv", Path("contracts")
    )
    frame = effects.x_effects(wells).set_index(["ec", "feature_id"])
    expect = {
        ("EC20", "x002"): 0.38, ("EC50", "x002"): 3.42, ("EC80", "x002"): 8.89,
        ("EC20", "x003"): -0.28, ("EC50", "x003"): 0.46, ("EC80", "x003"): -7.65,
        ("EC20", "x006"): 1.09, ("EC50", "x006"): 4.20, ("EC80", "x006"): 14.25,
        ("EC80", "x010"): 23.25, ("EC80", "x014"): 25.14,
    }  # fmt: skip
    for key, value in expect.items():
        assert frame.loc[key, "median_pct"] == pytest.approx(value, abs=0.006)
    assert frame.loc[("EC80", "x002"), "n_above_max"] == 3
    assert frame.loc[("EC80", "x003"), "n_below_min"] == 3
    assert frame.loc[("EC80", "x006"), "n_above_max"] == 3


@needs_real
def test_ranking_and_assessment(stage):
    ranking = table(stage / "joint_ranking.csv")
    assert ranking["class_id"].tolist()[:2] == ["C", "D"]
    assert ranking["rank"].tolist()[0] == "1"
    info = json.loads((stage / "assessment.json").read_text())
    assert info["leading_hypothesis"] == "C" and info["confidence"] == "low"
    assert info["main_alternative"] == "D"
    assert (info["formally_rejected"], info["of"]) == (0, 4)
    assert info["expert_review"]["status"] == "verified"
    assert info["references"]["observations"] == 394
    assert info["count_regime"]["x_nuclei_pct_dmso_ec80"] == 85.6
    assert info["count_regime"]["references_retained_pct"]["C"] == {
        "JUMP": [37.8, 43.8], "LINCS": [6.6, 14.9],
    }  # fmt: skip
    assert "alternatives_not_formally_rejected" in info["limitations"]


@needs_real
def test_complete_stage_verifies_and_stays_incomplete(stage):
    verify_comparison(stage)
    manifest = json.loads((stage / "manifest.json").read_text())
    assert manifest["status"] == "incomplete"
    assert manifest["method_version"] == joint.METHOD_VERSION


# ----------------------------------------------- tampering is detected
@needs_real
@pytest.mark.parametrize(
    ("name", "edit"),
    [
        ("assessment.json", lambda t: t.replace('"C"', '"D"', 1)),
        ("joint_summary.csv", lambda t: t.replace(",12,12,", ",11,12,", 1)),
        ("joint_ranking.csv", lambda t: t.replace("1,C,", "1,D,", 1)),
        ("joint_decision.csv", lambda t: t.replace("Робоча", "Усталена", 1)),
        ("x_effects.csv", lambda t: t.replace("EC80,x002,8.8", "EC80,x002,9.8", 1)),
    ],
)
def test_altered_stage_file_is_rejected(stage, tmp_path, name, edit):
    copy = tmp_path / "bonus"
    shutil.copytree(stage, copy)
    path = copy / name
    text = path.read_text()
    changed = edit(text)
    assert changed != text, name
    path.write_text(changed)
    with pytest.raises(ValueError):
        verify_comparison(copy)


@needs_real
def test_missing_joint_table_is_rejected(stage, tmp_path):
    copy = tmp_path / "bonus"
    shutil.copytree(stage, copy)
    (copy / "joint_magnitude.csv").unlink()
    with pytest.raises(ValueError):
        verify_comparison(copy)


@needs_real
def test_joint_decision_must_travel_with_decision(stage, tmp_path):
    copy = tmp_path / "bonus"
    shutil.copytree(stage, copy)
    (copy / "joint_decision.csv").unlink()
    with pytest.raises(BonusInputError, match="travel together"):
        verify_comparison(copy)


# ------------------------------------------ expert approval is bound
@needs_real
@pytest.mark.parametrize("name", ["joint_review.csv", "decision.csv", "compounds.csv"])
def test_changed_expert_or_curated_file_withholds_the_decision(tmp_path, name):
    references = copy_references(tmp_path)
    path = references / name
    edits = {
        "joint_review.csv": ("Робоча гіпотеза", "Усталена гіпотеза"),
        "decision.csv": ("Working hypothesis,", "Settled hypothesis,"),
        "compounds.csv": ("topoisomerase inhibitor", "topoisomerase inhibitor "),
    }
    old, new = edits[name]
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))
    out = tmp_path / "run" / "bonus"
    run(REAL, out, CONFIG, references)
    assert not (out / "decision.csv").exists()
    assert not (out / "joint_decision.csv").exists()
    info = json.loads((out / "assessment.json").read_text())
    assert info["expert_review"]["status"] == "withheld"
    assert info["leading_hypothesis"] is None and info["main_alternative"] is None
    status = json.loads((out / "manifest.json").read_text())["status"]
    assert status == "incomplete"


@needs_real
def test_old_flat_review_record_is_never_accepted(tmp_path):
    """A record without method version and algorithm hash cannot approve anything."""
    references = copy_references(tmp_path)
    record = json.loads((references / "reviewed.json").read_text())
    old = {
        k: v
        for k, v in record.items()
        if k not in ("method_version", "algorithm_sha256")
    }
    (references / "reviewed.json").write_text(json.dumps(old))
    out = tmp_path / "run" / "bonus"
    run(REAL, out, CONFIG, references)
    assert not (out / "decision.csv").exists()


@needs_real
def test_changed_algorithm_with_identical_inputs_invalidates_the_record(
    stage, tmp_path
):
    """Same files, one rule edited: the stored approval must not carry over."""
    package = tmp_path / "package"
    shutil.copytree(Path(review.__file__).parent, package)
    assert review.algorithm_sha256(package) == review.algorithm_sha256()
    source = package / "joint.py"
    source.write_text(
        source.read_text().replace(
            "COUNT_WINDOW = (-40.0, 10.0)", "COUNT_WINDOW = (-40.0, 11.0)"
        )
    )
    assert review.algorithm_sha256(package) != review.algorithm_sha256()
    record = review.expected_record(stage)
    assert (
        record is not None and record["algorithm_sha256"] == review.algorithm_sha256()
    )


@needs_real
def test_stale_method_version_is_not_reviewed(stage, tmp_path):
    references = copy_references(tmp_path)
    record = json.loads((references / "reviewed.json").read_text())
    assert review.reviewed_inputs(stage, references)
    record["method_version"] = "joint-0"
    (references / "reviewed.json").write_text(json.dumps(record))
    assert not review.reviewed_inputs(stage, references)


@needs_real
def test_damaged_review_record_is_not_reviewed(stage, tmp_path):
    references = copy_references(tmp_path)
    (references / "reviewed.json").write_text("{broken")
    assert not review.reviewed_inputs(stage, references)
    (references / "reviewed.json").unlink()
    assert not review.reviewed_inputs(stage, references)


# --------------------------------------------- expert statement checks
@pytest.fixture
def parts(stage):
    return (
        table(stage / "joint_summary.csv"),
        table(stage / "joint_ranking.csv"),
        table(stage / "joint_decision.csv"),
        table(stage / "decision.csv"),
    )


@pytest.fixture
def proposed_parts(stage):
    return (
        table(stage / "joint_summary.csv"),
        table(stage / "joint_ranking.csv"),
        table(Path("references/joint_review.csv")),
        table(Path("references/decision.csv")),
    )


def check(parts, review_frame, decision=None):
    summary, ranking, _, verdicts = parts
    return assessment.validate_joint_review(
        summary, ranking, review_frame,
        verdicts if decision is None else decision,
        classes=CLASSES,
    )  # fmt: skip


@needs_real
def test_reviewed_statement_passes(parts):
    facts = check(parts, parts[2])
    assert facts["leading"] == "C" and facts["main_alternative"] == "D"
    assert facts["disfavoured"] == ["A", "B"]


@needs_real
def test_statement_naming_another_leader_is_refused(parts):
    frame = parts[2].copy()
    frame.loc[frame["class_id"] == "C", "stance"] = "unresolved"
    frame.loc[frame["class_id"] == "D", "stance"] = "leading"
    frame.loc[frame["class_id"] == "E", "stance"] = "main_alternative"
    with pytest.raises(BonusInputError, match="current computation leads"):
        check(parts, frame)


@needs_real
def test_statement_with_wrong_alternative_is_refused(parts):
    frame = parts[2].copy()
    frame.loc[frame["class_id"] == "D", "stance"] = "unresolved"
    frame.loc[frame["class_id"] == "A", "stance"] = "main_alternative"
    with pytest.raises(BonusInputError, match="main alternative"):
        check(parts, frame)


@needs_real
def test_quoted_count_that_is_not_in_the_tables_is_refused(parts):
    frame = parts[2].copy()
    frame.loc[frame["class_id"] == "C", "reason"] += " LINCS 13/13."
    with pytest.raises(BonusInputError, match="quotes 13/13"):
        check(parts, frame)


@needs_real
def test_confidence_above_low_needs_three_compounds_per_source(parts):
    frame = parts[2].copy()
    frame.loc[frame["class_id"] == "C", "confidence"] = "moderate"
    with pytest.raises(BonusInputError, match="confidence above low"):
        check(parts, frame)


@needs_real
def test_disfavoured_needs_a_share_below_the_leader(parts):
    frame = parts[2].copy()
    # D passes less often than C, but a key where the leader is not better is not an argument
    frame.loc[frame["class_id"] == "A", "joint_keys"] = "A:LINCS:dna_up:well"
    with pytest.raises(BonusInputError):
        check(parts, frame)


@needs_real
def test_statement_citing_a_foreign_or_unknown_key_is_refused(parts):
    frame = parts[2].copy()
    frame.loc[frame["class_id"] == "B", "joint_keys"] = "C:LINCS:triplet:well"
    with pytest.raises(BonusInputError, match="another class"):
        check(parts, frame)
    frame.loc[frame["class_id"] == "B", "joint_keys"] = "B:LINCS:triplet:nothing"
    with pytest.raises(BonusInputError, match="unknown row"):
        check(parts, frame)


@needs_real
def test_statement_that_disagrees_with_decision_csv_is_refused(parts):
    verdicts = parts[3].copy()
    verdicts.loc[verdicts["class_id"] == "C", "verdict"] = "unresolved"
    verdicts.loc[verdicts["class_id"] == "D", "verdict"] = "selected"
    with pytest.raises(BonusInputError, match="different leading classes"):
        check(parts, parts[2], verdicts)


@needs_real
def test_two_leaders_or_blank_reason_is_refused(parts):
    frame = parts[2].copy()
    frame.loc[frame["class_id"] == "D", "stance"] = "leading"
    with pytest.raises(BonusInputError, match="one leading class"):
        check(parts, frame)
    frame = parts[2].copy()
    frame.loc[frame["class_id"] == "E", "reason"] = " "
    with pytest.raises(BonusInputError, match="no written reason"):
        check(parts, frame)


def test_tied_ranking_gives_no_leader_and_no_alternative():
    tied = pd.DataFrame({"rank": ["1", "1", "3"], "class_id": ["A", "B", "C"]})
    assert assessment.computed_leader(tied) is None
    assert assessment.computed_alternative(tied) is None
    single = pd.DataFrame({"rank": ["1", "2", "2"], "class_id": ["A", "B", "C"]})
    assert assessment.computed_leader(single) == "A"
    assert assessment.computed_alternative(single) is None


def test_assessment_without_references_reports_absent(tmp_path):
    """A stage with only the X profile has no hypothesis and says so."""
    out = tmp_path / "run" / "bonus"
    run(Path("tests/fixtures/synthetic/bonus"), out, CONFIG)
    info = json.loads((out / "assessment.json").read_text())
    assert info["profile"]["status"] == "complete"
    assert info["references"]["status"] == "absent"
    assert info["comparison"] == "absent" and info["joint_analysis"] == "absent"
    assert (
        info["leading_hypothesis"] is None
        and info["expert_review"]["status"] == "absent"
    )
    assert (info["formally_rejected"], info["of"]) == (0, 4)


def test_effects_without_leak_from_the_other_wells():
    """x_effects rely on the 20 scoped wells; the shape is 19 features x 3 levels."""
    wells = pd.read_csv("tests/fixtures/synthetic/bonus/wells.csv")
    frame = effects.x_effects(wells)
    assert len(frame) == 57 and set(frame["ec"]) == {"EC20", "EC50", "EC80"}
    assert np.isfinite(frame[["median_pct", "min_pct", "max_pct"]].to_numpy()).all()


@pytest.mark.parametrize(
    "reason",
    [
        "JUMP 999/3",
        "JUMP 12/12",
        "JUMP 1/1 лунок",
        "LINCS 26/27",
        "JUMP 15/15; LINCS 12/12",
        "JUMP 15 ⁄ 15",
    ],
)
@needs_real
def test_unbound_fraction_is_refused(proposed_parts, reason):
    frame = proposed_parts[2].copy()
    frame.loc[frame["class_id"] == "C", "reason"] = reason
    with pytest.raises(BonusInputError, match="joint review"):
        check(proposed_parts, frame)
