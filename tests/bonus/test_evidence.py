"""P3.4 · signs against each source's own DMSO, and decisions that need proof."""

from pathlib import Path

import pandas as pd
import pytest

from enamine.bonus.compare import (
    compare_references,
    reference_dilution,
    reference_signs,
    x_dilution,
)
from enamine.bonus.decision import validate_decision
from enamine.bonus.read import BonusInputError

EVIDENCE_COLUMNS = [
    "class_id", "ec", "feature_id", "x_delta", "x_sign", "ref_ids", "ref_sign",
    "relation", "contradiction", "count_context", "alternative", "limitation",
]  # fmt: skip
SIGN_COLUMNS = [
    "ref_id", "plate_id", "delta", "direction", "n_treated", "n_control",
    "source_sha256", "review_status",
]  # fmt: skip
AREA = "Nuclei_AreaShape_Area"
LEVELS = ["EC20", "EC50", "EC80"]


def plan_row(
    dataset, compound, class_id, dose, feature="x002", ref=AREA, match="exact"
):
    return {
        "ref_id": f"{dataset.lower()}.{compound}.{dose}.{feature}",
        "dataset": dataset, "version": "v", "url": "u", "ref_compound": compound,
        "annotation_url": "a", "class_id": class_id, "cell_line": "L", "dose": dose,
        "timepoint": "48h", "feature_id": feature, "ref_feature": ref,
        "match": match, "reason": "" if match == "exact" else "different mask",
    }  # fmt: skip


def unmapped_row(dataset, feature):
    row = plan_row(dataset, "", "", "", feature, "", "unmapped")
    return row | {"ref_id": f"{dataset.lower()}.unmapped.{feature}", "reason": "no analogue",
                  "version": "", "url": "", "annotation_url": "", "cell_line": "",
                  "timepoint": ""}  # fmt: skip


def write_plate(cache, dataset, plate, compound, doses, treated, control=100.0):
    """One extract: four DMSO wells at ``control`` and one treated well per dose."""
    rows = [
        {"dataset": dataset, "slice": "s", "plate_id": plate, "well": f"A0{i}",
         "role": "dmso", "ref_compound": "", "dose": "", AREA: control + i - 2.5}
        for i in range(1, 5)
    ]  # fmt: skip
    rows += [
        {"dataset": dataset, "slice": "s", "plate_id": plate, "well": f"B0{i}",
         "role": "treated", "ref_compound": compound, "dose": dose, AREA: value}
        for i, (dose, value) in enumerate(zip(doses, treated, strict=True), 1)
    ]  # fmt: skip
    folder = cache / dataset
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(folder / f"{plate}__{compound}.csv", index=False)


def profiles(delta_by_ec, feature="x002"):
    rows = []
    for ec in LEVELS:
        delta = delta_by_ec[ec]
        rows.append(
            {"ec": ec, "feature_id": feature, "raw_1": 1.0, "raw_2": 2.0, "raw_3": 3.0,
             "ctrl_mean": 0.0, "ctrl_sd": 1.0, "median_raw": 2.0, "delta": delta,
             "median_z": delta,
             "direction": "flat" if delta == 0 else ("up" if delta > 0 else "down"),
             "n_same": 3, "reason": ""}
        )  # fmt: skip
    return pd.DataFrame(rows)


def counts():
    return pd.DataFrame(
        {"condition_id": ["dmso", "x_ec20", "x_ec50", "x_ec80"], "n_wells": [11, 3, 3, 3],
         "nuclei_mean": [100.0, 95.0, 90.0, 80.0], "nuclei_pct_dmso": [100.0, 95.0, 90.0, 80.0],
         "cells_mean": [100.0] * 4, "cells_pct_dmso": [100.0] * 4, "comment": [""] * 4}
    )  # fmt: skip


def compounds(*entries):
    return pd.DataFrame(
        [{"dataset": d, "class_id": c, "subgroup": s, "ref_compound": name}
         for d, c, s, name in entries]
    )  # fmt: skip


@pytest.fixture
def world(tmp_path):
    """Class A grows the nucleus in both sources, class E shrinks it in both."""
    cache = tmp_path / "cache"
    plan_rows = []
    for dataset in ("LINCS", "JUMP"):
        for compound, class_id, values in (("grow", "A", (130.0, 150.0)),
                                           ("shrink", "E", (80.0, 60.0))):  # fmt: skip
            for plate in ("P1", "P2", "P3"):
                write_plate(cache, dataset, plate, compound, ("1", "10"), values)
            plan_rows += [plan_row(dataset, compound, class_id, d) for d in ("1", "10")]
        plan_rows.append(unmapped_row(dataset, "x018"))
    plan = pd.DataFrame(plan_rows)
    chosen = compounds(
        ("LINCS", "A", "a", "grow"), ("JUMP", "A", "a", "grow"),
        ("LINCS", "E", "e", "shrink"), ("JUMP", "E", "e", "shrink"),
    )  # fmt: skip
    return cache, plan, chosen


def test_sign_is_taken_against_the_same_plate_control(world):
    cache, plan, _ = world
    signs = reference_signs(plan, cache)
    assert list(signs.columns) == SIGN_COLUMNS
    assert not signs.duplicated(["ref_id", "plate_id"]).any()
    row = signs[(signs["ref_id"] == "lincs.grow.10.x002") & (signs["plate_id"] == "P1")]
    assert row["delta"].iloc[0] == pytest.approx(50.0)
    assert row["direction"].iloc[0] == "up"
    assert (row["n_treated"].iloc[0], row["n_control"].iloc[0]) == (1, 4)
    assert len(row["source_sha256"].iloc[0]) == 64
    assert row["review_status"].iloc[0] == "computed"


def test_other_plates_never_leak_into_a_plate_control(tmp_path):
    cache = tmp_path / "cache"
    write_plate(cache, "LINCS", "P1", "grow", ("10",), (150.0,), control=100.0)
    write_plate(cache, "LINCS", "P2", "grow", ("10",), (150.0,), control=1000.0)
    plan = pd.DataFrame([plan_row("LINCS", "grow", "A", "10")])
    signs = reference_signs(plan, cache).set_index("plate_id")
    assert signs.loc["P1", "direction"] == "up"
    assert signs.loc["P2", "direction"] == "down"


def test_missing_reference_is_recorded_with_a_reason(world):
    cache, plan, _ = world
    extra = pd.concat([plan, pd.DataFrame([plan_row("JUMP", "ghost", "B", "10")])])
    signs = reference_signs(extra, cache)
    ghost = signs[signs["ref_id"] == "jump.ghost.10.x002"]
    assert len(ghost) == 1
    assert ghost["review_status"].iloc[0].startswith("unavailable")
    assert ghost["direction"].iloc[0] == ""
    assert not signs["ref_id"].str.contains("unmapped").any()


def test_evidence_relations(world):
    cache, plan, chosen = world
    signs = reference_signs(plan, cache)
    evidence = compare_references(
        plan, signs, profiles({"EC20": 0.0, "EC50": 5.0, "EC80": 9.0}),
        counts=counts(), compounds=chosen, classes=("A", "E"),
    )  # fmt: skip
    assert list(evidence.columns) == EVIDENCE_COLUMNS
    assert not evidence.duplicated(["class_id", "ec", "feature_id"]).any()
    by_key = evidence.set_index(["class_id", "ec", "feature_id"])
    assert by_key.loc[("A", "EC80", "x002"), "relation"] == "support"
    conflict = by_key.loc[("E", "EC80", "x002")]
    assert conflict["relation"] == "conflict"
    assert "LINCS" in conflict["contradiction"] and "JUMP" in conflict["contradiction"]
    assert "80" in conflict["count_context"]
    assert "jump.shrink.10.x002" in conflict["ref_ids"].split("|")
    assert by_key.loc[("E", "EC20", "x002"), "relation"] == "mixed"
    assert by_key.loc[("E", "EC20", "x002"), "contradiction"] == ""


def test_disagreeing_sources_are_mixed_not_conflict(tmp_path):
    cache = tmp_path / "cache"
    for plate in ("P1", "P2", "P3"):
        write_plate(cache, "LINCS", plate, "c", ("10",), (60.0,))
        write_plate(cache, "JUMP", plate, "c", ("10",), (150.0,))
    plan = pd.DataFrame([plan_row(d, "c", "E", "10") for d in ("LINCS", "JUMP")])
    chosen = compounds(("LINCS", "E", "e", "c"), ("JUMP", "E", "e", "c"))
    evidence = compare_references(
        plan, reference_signs(plan, cache), profiles(dict.fromkeys(LEVELS, 9.0)),
        counts=counts(), compounds=chosen, classes=("E",),
    )  # fmt: skip
    assert set(evidence["relation"]) == {"mixed"}
    assert (evidence["contradiction"] == "").all()


def test_unstable_reference_sign_is_mixed(tmp_path):
    cache = tmp_path / "cache"
    for plate, value in (("P1", 150.0), ("P2", 150.0), ("P3", 60.0), ("P4", 60.0)):
        write_plate(cache, "LINCS", plate, "c", ("10",), (value,))
    plan = pd.DataFrame([plan_row("LINCS", "c", "E", "10")])
    evidence = compare_references(
        plan, reference_signs(plan, cache), profiles(dict.fromkeys(LEVELS, -9.0)),
        counts=counts(), compounds=compounds(("LINCS", "E", "e", "c")), classes=("E",),
    )  # fmt: skip
    assert set(evidence["relation"]) == {"mixed"}


def test_one_supporting_subgroup_protects_the_class(tmp_path):
    cache = tmp_path / "cache"
    for plate in ("P1", "P2", "P3"):
        write_plate(cache, "LINCS", plate, "aurora", ("10",), (150.0,))
        write_plate(cache, "LINCS", plate, "plk", ("10",), (60.0,))
    plan = pd.DataFrame([plan_row("LINCS", c, "D", "10") for c in ("aurora", "plk")])
    chosen = compounds(("LINCS", "D", "Aurora", "aurora"), ("LINCS", "D", "PLK", "plk"))
    evidence = compare_references(
        plan, reference_signs(plan, cache), profiles(dict.fromkeys(LEVELS, 9.0)),
        counts=counts(), compounds=chosen, classes=("D",),
    )  # fmt: skip
    assert set(evidence["relation"]) == {"support"}
    assert evidence["ref_sign"].str.contains("PLK=down").all()


def test_unmapped_feature_is_neither_support_nor_conflict(world):
    cache, plan, chosen = world
    evidence = compare_references(
        plan, reference_signs(plan, cache), profiles(dict.fromkeys(LEVELS, -9.0), "x018"),
        counts=counts(), compounds=chosen, classes=("A", "E"),
    )  # fmt: skip
    assert set(evidence["relation"]) == {"unmapped"}
    assert (evidence["contradiction"] == "").all()
    assert (evidence["limitation"].str.len() > 0).all()


def evidence_and_plan(world):
    cache, plan, chosen = world
    evidence = compare_references(
        plan, reference_signs(plan, cache), profiles(dict.fromkeys(LEVELS, 9.0)),
        counts=counts(), compounds=chosen, classes=("A", "E"),
    )  # fmt: skip
    return evidence, plan


def decision(**verdicts):
    keys = {"E": "E+EC80+x002", "A": "A+EC80+x002"}
    return pd.DataFrame(
        [{"class_id": c, "verdict": v, "evidence_keys": keys[c], "reason": "r",
          "confidence": "low"} for c, v in verdicts.items()]
    )  # fmt: skip


def test_valid_complete_decision(world):
    evidence, plan = evidence_and_plan(world)
    status = validate_decision(evidence, decision(A="selected", E="rejected"), plan,
                               classes=("A", "E"))  # fmt: skip
    assert status == "complete"


def test_unresolved_class_makes_the_decision_incomplete(world):
    evidence, plan = evidence_and_plan(world)
    status = validate_decision(evidence, decision(A="selected", E="unresolved"), plan,
                               classes=("A", "E"))  # fmt: skip
    assert status == "incomplete"


def test_two_selected_classes_are_refused(world):
    evidence, plan = evidence_and_plan(world)
    with pytest.raises(BonusInputError, match="selected"):
        validate_decision(evidence, decision(A="selected", E="selected"), plan,
                          classes=("A", "E"))  # fmt: skip


def test_rejection_needs_a_real_contradiction(world):
    evidence, plan = evidence_and_plan(world)
    with pytest.raises(BonusInputError, match="A"):
        validate_decision(evidence, decision(A="rejected", E="selected"), plan,
                          classes=("A", "E"))  # fmt: skip
    hollow = evidence.assign(contradiction="")
    with pytest.raises(BonusInputError, match="contradiction"):
        validate_decision(hollow, decision(A="selected", E="rejected"), plan,
                          classes=("A", "E"))  # fmt: skip


def test_missing_evidence_key_or_ref_id_is_refused(world):
    evidence, plan = evidence_and_plan(world)
    broken = decision(A="selected", E="rejected").assign(evidence_keys="E+EC80+x777")
    with pytest.raises(BonusInputError, match="x777"):
        validate_decision(evidence, broken, plan, classes=("A", "E"))
    ghost = evidence.assign(ref_ids=evidence["ref_ids"] + "|lincs.ghost.10.x002")
    with pytest.raises(BonusInputError, match="ghost"):
        validate_decision(ghost, decision(A="selected", E="rejected"), plan,
                          classes=("A", "E"))  # fmt: skip


def test_unmapped_cannot_be_relabelled_as_conflict(world):
    cache, plan, chosen = world
    evidence = compare_references(
        plan, reference_signs(plan, cache), profiles(dict.fromkeys(LEVELS, 9.0), "x018"),
        counts=counts(), compounds=chosen, classes=("A", "E"),
    )  # fmt: skip
    forged = evidence.assign(relation="conflict", contradiction="invented")
    verdicts = decision(A="selected", E="rejected").assign(evidence_keys="E+EC80+x018")
    with pytest.raises(BonusInputError, match="unmapped"):
        validate_decision(forged, verdicts, plan, classes=("A", "E"))


def test_approximate_match_alone_cannot_reject(tmp_path):
    cache = tmp_path / "cache"
    for plate in ("P1", "P2", "P3"):
        write_plate(cache, "LINCS", plate, "c", ("10",), (60.0,))
    plan = pd.DataFrame([plan_row("LINCS", "c", "E", "10", match="approximate")])
    evidence = compare_references(
        plan, reference_signs(plan, cache), profiles(dict.fromkeys(LEVELS, 9.0)),
        counts=counts(), compounds=compounds(("LINCS", "E", "e", "c")), classes=("E",),
    )  # fmt: skip
    assert set(evidence["relation"]) == {"conflict"}
    verdicts = decision(E="rejected")
    with pytest.raises(BonusInputError, match="exact"):
        validate_decision(
            evidence, verdicts, plan, classes=("E",), require_selected=False
        )


def test_real_reference_tables_have_no_orphans():
    from enamine.bonus.references import load_reference_plan

    plan = load_reference_plan(Path("references"))
    chosen = pd.read_csv("references/compounds.csv", dtype=str, keep_default_na=False)
    mapped = plan[plan["match"] != "unmapped"]
    known = set(zip(chosen["dataset"], chosen["ref_compound"], strict=True))
    assert set(zip(mapped["dataset"], mapped["ref_compound"], strict=True)) == known


# Rules added on 19.12.2026 after the first comparison (methodology, section 10).


def one_class_world(tmp_path):
    cache = tmp_path / "cache"
    for plate in ("P1", "P2", "P3"):
        write_plate(cache, "LINCS", plate, "c", ("10",), (60.0,))
    plan = pd.DataFrame([plan_row("LINCS", "c", "E", "10")])
    return plan, reference_signs(plan, cache), compounds(("LINCS", "E", "e", "c"))


def test_weak_x_shift_is_not_evidence(tmp_path):
    plan, signs, chosen = one_class_world(tmp_path)
    evidence = compare_references(
        plan, signs, profiles({"EC20": 0.4, "EC50": 0.99, "EC80": 9.0}),
        counts=counts(), compounds=chosen, classes=("E",),
    ).set_index("ec")  # fmt: skip
    assert evidence.loc["EC80", "relation"] == "conflict"
    for level in ("EC20", "EC50"):
        assert evidence.loc[level, "relation"] == "mixed"
        assert evidence.loc[level, "contradiction"] == ""
        assert "below" in evidence.loc[level, "limitation"]


def test_split_replicates_are_not_evidence(tmp_path):
    plan, signs, chosen = one_class_world(tmp_path)
    split = profiles(dict.fromkeys(LEVELS, 9.0)).assign(n_same=2)
    evidence = compare_references(
        plan, signs, split, counts=counts(), compounds=chosen, classes=("E",)
    )
    assert set(evidence["relation"]) == {"mixed"}
    assert evidence["limitation"].str.contains("2 of 3").all()


def test_replicate_inside_control_range_is_not_evidence(tmp_path):
    plan, signs, chosen = one_class_world(tmp_path)
    shifted = profiles(dict.fromkeys(LEVELS, 9.0))  # replicates are 1, 2, 3
    outside = compare_references(
        plan, signs, shifted, counts=counts(), compounds=chosen, classes=("E",),
        control_range={"x002": (-1.0, 0.5)},
    )  # fmt: skip
    inside = compare_references(
        plan, signs, shifted, counts=counts(), compounds=chosen, classes=("E",),
        control_range={"x002": (-1.0, 1.5)},
    )  # fmt: skip
    assert set(outside["relation"]) == {"conflict"}
    assert set(inside["relation"]) == {"mixed"}
    assert inside["limitation"].str.contains("control range").all()


def test_control_range_comes_from_dmso_wells_only():
    from enamine.bonus.compare import control_range

    wells = pd.DataFrame(
        {"condition_id": ["dmso", "dmso", "x_ec80"], "x002": [1.0, 3.0, 99.0],
         "x003": [5.0, 4.0, 0.0]}
    )  # fmt: skip
    assert control_range(wells, ("x002", "x003")) == {
        "x002": (1.0, 3.0),
        "x003": (4.0, 5.0),
    }


def test_rejection_needs_the_decisive_level(world):
    evidence, plan = evidence_and_plan(world)
    low_dose = decision(A="selected", E="rejected").assign(
        evidence_keys=["A+EC80+x002", "E+EC20+x002"]
    )
    with pytest.raises(BonusInputError, match="EC80"):
        validate_decision(evidence, low_dose, plan, classes=("A", "E"))


INTENSITY = "Nuclei_Intensity_MeanIntensity_DNA"


def write_layout(cache, plate, controls, treated, compound="edge"):
    """One LINCS extract with explicit wells: ``{well: (area, intensity)}``."""
    rows = [
        {"dataset": "LINCS", "slice": "s", "plate_id": plate, "well": well, "role": "dmso",
         "ref_compound": "", "dose": "", AREA: area, INTENSITY: light}
        for well, (area, light) in controls.items()
    ]  # fmt: skip
    rows += [
        {"dataset": "LINCS", "slice": "s", "plate_id": plate, "well": well, "role": "treated",
         "ref_compound": compound, "dose": "10", AREA: area, INTENSITY: light}
        for well, (area, light) in treated.items()
    ]  # fmt: skip
    folder = cache / "LINCS"
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(folder / f"{plate}.csv", index=False)


INNER_CONTROLS = {"F07": (100.0, 1.0), "F08": (102.0, 1.0), "J13": (98.0, 1.0)}


def test_edge_well_without_control_on_that_edge_is_excluded(tmp_path):
    cache = tmp_path / "cache"
    write_layout(cache, "P1", INNER_CONTROLS, {"P20": (150.0, 0.4)})
    plan = pd.DataFrame([plan_row("LINCS", "edge", "C", "10")])
    row = reference_signs(plan, cache).iloc[0]
    assert row["review_status"].startswith("excluded")
    assert row["direction"] == "" and row["n_treated"] == 0


def test_edge_well_with_control_on_that_edge_is_kept(tmp_path):
    cache = tmp_path / "cache"
    write_layout(
        cache, "P1", INNER_CONTROLS | {"P02": (100.0, 1.0)}, {"P20": (150.0, 0.4)}
    )
    plan = pd.DataFrame([plan_row("LINCS", "edge", "C", "10")])
    row = reference_signs(plan, cache).iloc[0]
    assert row["review_status"] == "computed" and row["direction"] == "up"


def test_corner_well_needs_a_control_on_both_edges(tmp_path):
    cache = tmp_path / "cache"
    write_layout(
        cache, "P1", INNER_CONTROLS | {"P02": (100.0, 1.0)}, {"P24": (150.0, 0.4)}
    )
    plan = pd.DataFrame([plan_row("LINCS", "edge", "C", "10")])
    assert reference_signs(plan, cache).iloc[0]["review_status"].startswith("excluded")


def test_inner_replicate_survives_when_its_edge_twin_is_dropped(tmp_path):
    cache = tmp_path / "cache"
    write_layout(cache, "P1", INNER_CONTROLS, {"P20": (10.0, 0.4), "H10": (150.0, 1.0)})
    plan = pd.DataFrame([plan_row("LINCS", "edge", "C", "10")])
    row = reference_signs(plan, cache).iloc[0]
    assert (row["review_status"], row["direction"], row["n_treated"]) == (
        "computed",
        "up",
        1,
    )


def test_excluded_reference_gives_no_sign_to_its_class(tmp_path):
    cache = tmp_path / "cache"
    write_layout(cache, "P1", INNER_CONTROLS, {"P20": (150.0, 0.4)})
    plan = pd.DataFrame([plan_row("LINCS", "edge", "C", "10")])
    evidence = compare_references(
        plan, reference_signs(plan, cache), profiles({"EC20": 0.0, "EC50": 0.0, "EC80": 5.0}),
        counts=counts(), compounds=compounds(("LINCS", "C", "topo", "edge")), classes=("C",),
    )  # fmt: skip
    assert set(evidence["relation"]) <= {"unmapped", "mixed"}
    assert "support" not in set(evidence["relation"])


def test_dilution_is_intensity_change_per_area_change(tmp_path):
    cache = tmp_path / "cache"
    write_layout(
        cache, "P1", INNER_CONTROLS, {"H10": (200.0, 0.5), "P20": (200.0, 0.1)}
    )
    table = reference_dilution(cache, compounds(("LINCS", "C", "topo", "edge")))
    assert len(table) == 1  # the uncontrolled edge well is not used
    row = table.iloc[0]
    assert (row["class_id"], row["ref_compound"], row["plate_id"]) == (
        "C",
        "edge",
        "P1",
    )
    assert row["area_log2fc"] == pytest.approx(1.0)
    assert row["intensity_log2fc"] == pytest.approx(-1.0)
    assert row["ratio"] == pytest.approx(-1.0)


def test_dilution_skips_references_without_a_clear_area_shift(tmp_path):
    cache = tmp_path / "cache"
    write_layout(cache, "P1", INNER_CONTROLS, {"H10": (105.0, 0.5)})
    assert reference_dilution(cache, compounds(("LINCS", "C", "topo", "edge"))).empty


def test_x_dilution_uses_only_the_named_level():
    wells = pd.DataFrame(
        {
            "well": ["H14", "H15", "I15", "I16"],
            "condition_id": ["dmso", "dmso", "x_ec80", "x_ec50"],
            "ec": ["", "", "EC80", "EC50"],
            "x002": [100.0, 100.0, 200.0, 400.0],
            "x003": [8.0, 8.0, 4.0, 8.0],
        }
    )
    table = x_dilution(wells)
    assert table["well"].tolist() == ["I15"]
    assert table["ratio"].iloc[0] == pytest.approx(-1.0)


def test_duplicate_ref_plate_cannot_be_silently_collapsed(world):
    cache, plan, _ = world
    import shutil

    original = cache / "LINCS/P1__grow.csv"
    shutil.copy(original, cache / "LINCS/P1__duplicate.csv")
    with pytest.raises(BonusInputError, match="duplicate reference"):
        reference_signs(plan, cache)


def test_reference_citation_must_match_class_and_feature(world):
    evidence, plan = evidence_and_plan(world)
    forged = evidence.copy()
    forged.loc[forged["class_id"] == "A", "ref_ids"] = "lincs.shrink.10.x002"
    with pytest.raises(BonusInputError, match="another class"):
        validate_decision(
            forged, decision(A="selected", E="unresolved"), plan, classes=("A", "E")
        )


def test_selected_without_support_is_refused(world):
    evidence, plan = evidence_and_plan(world)
    forged = evidence.assign(relation="mixed")
    with pytest.raises(BonusInputError, match="selected without support"):
        validate_decision(
            forged, decision(A="selected", E="unresolved"), plan, classes=("A", "E")
        )


def test_original_rules_keep_mixed_compounds_and_cross_source_disagreement_visible():
    from enamine.bonus.compare import _combine, _subgroup_sign

    assert _subgroup_sign(["mixed", "down"]) == "down"
    assert _subgroup_sign(["up", "down"]) == "mixed"
    assert _subgroup_sign(["none"]) == "none"
    assert _combine(["none", "support"]) == "support"
    assert _combine(["conflict", "support"]) == "mixed"
