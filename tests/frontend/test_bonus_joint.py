"""The joint-pattern part of the Bonus X page: loading, consistency, withholding.

A hypothesis may reach the page only when every table that carries it passes the
manifest hash check and agrees with the others. Otherwise the page shows no
hypothesis at all (never an old one), and the build still succeeds.
"""

import csv
import json

import pytest
from frontend_synthetic_run import remanifest

from enamine.frontend.build import BuildError, build_demo, load_run

RUN = "syn-dev01"


def _rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.reader(stream))


def _save(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream, lineterminator="\n").writerows(rows)


def _edit(run, name, change):
    path = run / "bonus" / name
    header, *body = _rows(path)
    change(header, body)
    _save(path, [header, *body])
    remanifest(run / "bonus", RUN, status="complete")


def _assert_withheld(bonus, why=None):
    assert bonus["integrity"]["state"] == "failed"
    if why:
        assert why in bonus["integrity"]["message"]
    for key in ("assessment", "joint", "moa", "extended_v4"):
        assert bonus[key] is None
    assert bonus["decision"] == [] and bonus["evidence"] == []
    # the measured profile of X is not a verdict and stays
    assert len(bonus["x_profiles"]) == 57 and len(bonus["well_map"]) == 20


def test_joint_payload_complete(make_run):
    bonus = load_run(make_run())["bonus"]
    assert bonus["integrity"] == {"state": "ok", "message": ""}
    a = bonus["assessment"]
    assert (a["leading_hypothesis"], a["confidence"], a["main_alternative"]) == (
        "A",
        "low",
        "B",
    )
    assert a["formally_rejected"] == 4 and a["of"] == 4
    joint = bonus["joint"]
    assert {r["class_id"] for r in joint["decision"]} == set("ABCDE")
    assert len(joint["ranking"]) == 5
    assert joint["summary"]["cols"][-2:] == ["ci_low", "ci_high"]
    assert len(bonus["x_effects"]) == 57
    assert {w["condition_id"] for w in bonus["well_map"]} == {
        "dmso",
        "x_ec20",
        "x_ec50",
        "x_ec80",
    }
    assert sum(r["unit"] == "x_ec80" for r in joint["discrimination"]) == 1


def test_v1_run_without_joint_keeps_working(make_run):
    bonus = load_run(make_run(joint=False))["bonus"]
    assert bonus["integrity"]["state"] == "legacy"
    assert bonus["assessment"] is None and bonus["joint"] is None
    assert len(bonus["decision"]) == 5


def test_expert_review_withheld_shows_no_hypothesis(make_run):
    bonus = load_run(make_run(bonus="incomplete", joint="no-review"))["bonus"]
    assert bonus["integrity"]["state"] == "ok"
    a = bonus["assessment"]
    assert (
        a["leading_hypothesis"] is None and a["expert_review"]["status"] == "withheld"
    )
    assert bonus["joint"]["decision"] == [] and bonus["decision"] == []


def test_wrong_hash_of_joint_table_withholds(make_run):
    run = make_run()
    path = run / "bonus" / "joint_summary.csv"
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    _assert_withheld(load_run(run)["bonus"], "sha256")


@pytest.mark.parametrize("reason", ["JUMP 999/3", "JUMP 12/12"])
def test_unbound_expert_fraction_withholds(make_run, reason):
    run = make_run()

    def change(header, rows):
        rows[0][header.index("reason")] = reason

    _edit(run, "joint_decision.csv", change)
    _assert_withheld(load_run(run)["bonus"], f"quotes {reason.split()[-1]}")


def test_summary_count_contradicting_compounds_withholds(make_run):
    run = make_run()

    def change(header, rows):
        i, j = header.index("unit"), header.index("passed")
        row = next(r for r in rows if r[i] == "compound")
        row[j] = str(int(row[j]) + 1 if int(row[j]) < 2 else int(row[j]) - 1)

    _edit(run, "joint_summary.csv", change)
    _assert_withheld(load_run(run)["bonus"])


def test_share_above_total_withholds(make_run):
    run = make_run()

    def change(header, rows):
        rows[0][header.index("passed")] = str(int(rows[0][header.index("total")]) + 1)

    _edit(run, "joint_summary.csv", change)
    _assert_withheld(load_run(run)["bonus"], "invalid count")


@pytest.mark.parametrize("unit", ["well", "compound"])
def test_summary_plate_count_disagreement_withholds(make_run, unit):
    run = make_run()

    def change(header, rows):
        i, j, k = (header.index(name) for name in ("unit", "dataset", "n_plates"))
        row = next(r for r in rows if r[i] == unit and r[j] == "LINCS")
        row[k] = str(int(row[k]) + 1)

    _edit(run, "joint_summary.csv", change)
    _assert_withheld(load_run(run)["bonus"], "plate count")


def test_dose_rule_contradiction_withholds(make_run):
    run = make_run()

    def change(header, rows):
        j = header.index("passed")
        rows[0][j] = "1" if rows[0][j] == "0" else "0"

    _edit(run, "joint_compounds.csv", change)
    _assert_withheld(load_run(run)["bonus"], "dose rule")


def test_assessment_naming_another_class_withholds(make_run):
    run = make_run()
    path = run / "bonus" / "assessment.json"
    a = json.loads(path.read_text(encoding="utf-8"))
    a["leading_hypothesis"] = "B"
    path.write_text(json.dumps(a), encoding="utf-8")
    remanifest(run / "bonus", RUN, status="complete")
    _assert_withheld(load_run(run)["bonus"], "disagrees")


def test_assessment_missing_with_joint_tables_withholds(make_run):
    run = make_run()
    (run / "bonus" / "assessment.json").unlink()
    remanifest(run / "bonus", RUN, status="complete")
    _assert_withheld(load_run(run)["bonus"], "assessment")


def test_assessment_rejected_count_must_match_decision(make_run):
    run = make_run()
    path = run / "bonus" / "assessment.json"
    a = json.loads(path.read_text(encoding="utf-8"))
    a["formally_rejected"] = 2
    path.write_text(json.dumps(a), encoding="utf-8")
    remanifest(run / "bonus", RUN, status="complete")
    _assert_withheld(load_run(run)["bonus"], "formally_rejected")


def test_decision_key_naming_missing_row_withholds(make_run):
    run = make_run()

    def change(header, rows):
        j = header.index("joint_keys")
        rows[0][j] = rows[0][j] + "|A:LINCS:no_such_pattern:well"

    _edit(run, "joint_decision.csv", change)
    _assert_withheld(load_run(run)["bonus"], "names no summary row")


def test_discrimination_must_match_assessment(make_run):
    run = make_run()

    def change(header, rows):
        j = header.index("correct")
        row = next(r for r in rows if r[j] != "")
        row[j] = "0" if row[j] == "1" else "1"
        row[header.index("predicted")] = (
            row[header.index("class_id")]
            if row[j] == "1"
            else ("A" if row[header.index("class_id")] != "A" else "B")
        )

    _edit(run, "joint_discrimination.csv", change)
    _assert_withheld(load_run(run)["bonus"], "discrimination")


def test_partial_joint_set_withholds(make_run):
    run = make_run()
    (run / "bonus" / "joint_magnitude.csv").unlink()
    remanifest(run / "bonus", RUN, status="complete")
    _assert_withheld(load_run(run)["bonus"], "incomplete set")


def test_damaged_core_table_still_stops_the_build(make_run):
    run = make_run()

    def change(header, rows):
        rows.pop()

    _edit(run, "x_profiles.csv", change)
    with pytest.raises(BuildError, match="57 rows"):
        load_run(run)


def test_failed_verification_is_reported_in_demo_manifest(make_run):
    run = make_run()
    path = run / "bonus" / "joint_ranking.csv"
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    html = build_demo(run, run / "demo")
    info = json.loads((run / "demo" / "manifest.json").read_text(encoding="utf-8"))
    assert any("hypothesis withheld" in w for w in info["warnings"])
    page = html.read_text(encoding="utf-8")
    assert '"assessment":null' in page


def test_partial_references_show_state_but_no_hypothesis(make_run):
    bonus = load_run(make_run(bonus="incomplete", joint="partial"))["bonus"]
    assert bonus["integrity"]["state"] == "ok"
    a = bonus["assessment"]
    assert a["joint_analysis"] == "absent" and a["leading_hypothesis"] is None
    assert bonus["joint"] is None and bonus["decision"] == []
    assert len(bonus["x_effects"]) == 57


def test_extended_v4_loads_when_valid_and_withholds_on_tamper(make_run):
    run = make_run()
    v4 = {"version": "v4-extended", "slices": []}
    (run / "bonus" / "extended_v4.json").write_text(json.dumps(v4), encoding="utf-8")
    remanifest(run / "bonus", RUN, status="complete")
    bonus = load_run(run)["bonus"]
    assert bonus["integrity"]["state"] == "ok"
    assert bonus["extended_v4"] == v4
    # tampering joint_summary.csv must withhold extended_v4 too
    path = run / "bonus" / "joint_summary.csv"
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    _assert_withheld(load_run(run)["bonus"], "sha256")
