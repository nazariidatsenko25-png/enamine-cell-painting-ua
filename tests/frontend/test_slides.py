"""Slide data: template without numbers, synthetic marking, sources for every value."""

from __future__ import annotations

import csv
import importlib.util
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from enamine.bonus import FLOAT_FORMAT, count_summary, summarize, x_effects
from enamine.frontend import slides
from enamine.pack.manifest import inventory

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_run.py"
_spec = importlib.util.spec_from_file_location("frontend_synthetic_run", FIXTURE)
synthetic_run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(synthetic_run)

# Facts fixed by the official task; they may carry digits in the template.
TASK_FACTS = {
    "52",
    "13",
    "238",
    "19",
    "≈ 3/12",
    "4: B02, B03, B04, B05",
    "4: O02, O03, O04, O05",
}


def _claims(data: dict) -> list[dict]:
    return [c for s in data["slides"] for c in s["claims"]]


def _rewrite_manifest(stage_dir: Path, **changes) -> None:
    path = stage_dir / "manifest.json"
    info = json.loads(path.read_text(encoding="utf-8"))
    info.update(changes)
    path.write_text(json.dumps(info), encoding="utf-8")


@pytest.fixture
def run(tmp_path: Path) -> Path:
    return synthetic_run.make_run(tmp_path, "syn-dev01", bonus="complete")


def test_template_has_no_run_numbers():
    data = slides.slide_data(None)
    assert data["mode"] == "template" and data["run_id"] == "pending"
    assert [s["n"] for s in data["slides"]] == [1, 2, 3, 4, 5]
    for claim in _claims(data):
        if claim["status"] == "template":
            assert claim["value"] == slides.PLACEHOLDER, claim
        else:
            assert claim["status"] == "task", claim
            assert claim["value"] in TASK_FACTS, claim
    for slide in data["slides"]:
        text = re.sub(
            r"final01|P\d", "", slide["conclusion"]
        )  # run name and owners P1–P4
        numbers = set(re.findall(r"\d+", text))
        assert numbers <= {"12"}, (
            slide["n"],
            numbers,
        )  # "з 12 випадків" is a task fact
        assert slide["limitation"] and slide["notes"]
        for chart in slide["visual"].get("charts", []):
            assert chart["ready"] is False and chart["pending"] == slides.TEMPLATE_FRAME
    assert {row["run_id"] for row in data["sources"]} == {"pending"}


def test_sources_header_is_exact(tmp_path: Path):
    _, csv_path = slides.write_outputs(slides.slide_data(None), tmp_path)
    header = csv_path.read_text(encoding="utf-8").splitlines()[0]
    assert (
        header
        == "slide,claim_id,run_id,artifact,row_key,field,display_value,source_url"
    )
    assert slides.SOURCES_HEADER == header.split(",")


def test_synthetic_run_is_marked(run: Path):
    data = slides.slide_data(run)
    assert data["mode"] == "synthetic" and data["run_id"] == "syn-dev01"
    assert data["label"] == slides.SYNTHETIC_LABEL
    assert "синтетика" in data["footer"]
    for claim in _claims(data):
        # the fixture has no bonus/reference_plan.csv, so only LINCS/JUMP wait for P3
        expected = (
            ("ok", "na", "task", "pending")
            if claim["group"] == "refs"
            else ("ok", "na", "task")
        )
        assert claim["status"] in expected, claim


@pytest.mark.parametrize(
    "valid_x_tables, error",
    [
        (False, "x_profiles differs from the X wells"),
        (True, "incomplete comparison table set"),
    ],
)
def test_real_flag_alone_cannot_publish_synthetic_bonus(
    run: Path, valid_x_tables: bool, error: str
):
    if valid_x_tables:
        bonus = run / "bonus"
        wells = pd.read_csv(bonus / "wells.csv", keep_default_na=False)
        for name, calculate in (
            ("x_profiles", summarize),
            ("x_counts", count_summary),
            ("x_effects", x_effects),
        ):
            calculate(wells).to_csv(
                bonus / f"{name}.csv", index=False, float_format=FLOAT_FORMAT
            )
        _rewrite_manifest(bonus, artifacts=inventory(bonus))
    for stage in ("main", "analysis", "bonus"):
        _rewrite_manifest(run / stage, synthetic=False)
    with pytest.raises(ValueError, match=error):
        slides.slide_data(run)


def test_mixed_synthetic_flags_raise(run: Path):
    _rewrite_manifest(run / "analysis", synthetic=False)
    with pytest.raises(ValueError, match="mixed synthetic"):
        slides.slide_data(run)


def test_run_id_mismatch_raises(run: Path):
    _rewrite_manifest(run / "bonus", run_id="final01")
    with pytest.raises(ValueError, match="run_id mismatch"):
        slides.slide_data(run)


def test_changed_artifact_raises(run: Path):
    path = run / "analysis" / "dose.csv"
    path.write_text(
        path.read_text(encoding="utf-8").replace("piperine", "piperine ", 1),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="sha256"):
        slides.slide_data(run)


def test_stage_without_manifest_raises(run: Path):
    (run / "bonus" / "manifest.json").unlink()
    with pytest.raises(ValueError, match="no manifest"):
        slides.slide_data(run)


def test_every_value_has_existing_source(run: Path):
    data = slides.slide_data(run)
    by_id = {(r["slide"], r["claim_id"]): r for r in data["sources"]}
    for slide in data["slides"]:
        for claim in slide["claims"]:
            if claim["kind"] == "const" or claim["status"] == "pending":
                continue  # pending = artifact not delivered yet (checked separately)
            row = by_id[(slide["n"], claim["claim_id"])]
            assert row["run_id"] == "syn-dev01"
            artifact = run / row["artifact"]
            assert artifact.exists(), row
            fields = re.sub(r"\[\d+\]$", "", row["field"]).split(";")
            if artifact.suffix == ".csv":
                with artifact.open(encoding="utf-8", newline="") as stream:
                    reader = csv.DictReader(stream)
                    rows = list(reader)
                    header = reader.fieldnames
                assert set(fields) <= set(header), row
                if row["row_key"] != "*" and claim["aggregate"] is None:
                    keys = dict(p.split("=", 1) for p in row["row_key"].split(";"))
                    assert any(all(r[k] == v for k, v in keys.items()) for r in rows), (
                        row
                    )
            else:
                obj = json.loads(artifact.read_text(encoding="utf-8"))
                items = obj if isinstance(obj, list) else [obj]
                assert all(f in items[0] for f in fields), row
            if claim["status"] == "ok":
                assert row["display_value"].startswith(claim["value"]), row


def test_values_are_picked_not_computed(run: Path):
    data = slides.slide_data(run)
    claims = {c["claim_id"]: c for c in _claims(data)}
    with (run / "main" / "warmup.csv").open(encoding="utf-8", newline="") as stream:
        o_row = next(
            r for r in csv.DictReader(stream) if r["condition_id"] == "cmpd2_ec20"
        )
    assert claims["s1.o_rms"]["value"] == slides.fmt_num(float(o_row["rms"]), 2)
    assert claims["s1.o_rms"]["raw"] == float(o_row["rms"])
    cv = next(r for r in data["sources"] if r["claim_id"] == "s1.o_cv")["display_value"]
    assert "×100" in cv and "count_cv=" in cv
    with (run / "analysis" / "validation.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        rows = list(csv.DictReader(stream))
    correct = sum(r["method"] == "full" and r["status"] == "correct" for r in rows)
    assert claims["s4.correct.full"]["value"] == f"{correct}/12"
    # planted abstain stays an abstain, not a guessed class
    assert claims["s4.cell.full.cmpd2_ec50"]["value"] == "відмова"
    assert claims["s4.cell.full.cmpd2_ec50"]["tone"] == "abstain"


def test_na_is_not_zero(run: Path):
    claims = {c["claim_id"]: c for c in _claims(slides.slide_data(run))}
    empty = claims["s3.share.piperine.wv2"]
    assert empty["status"] == "na" and empty["raw"] is None


def test_missing_stages_are_pending(tmp_path: Path):
    run = synthetic_run.make_run(tmp_path, "syn-main01", bonus=None, analysis=False)
    data = slides.slide_data(run)
    claims = {c["claim_id"]: c for c in _claims(data)}
    assert claims["s1.o_rms"]["status"] == "ok"
    assert claims["s2.rms.piperine.ec20"]["value"] == "очікує P2"
    assert len(data["slides"]) == 4
    assert "очікує P2" in data["slides"][1]["conclusion"]
    assert any("bonus" in w for w in data["warnings"])


def test_incomplete_bonus_is_explicit(tmp_path: Path):
    run = synthetic_run.make_run(tmp_path, "syn-inc01", bonus="incomplete")
    data = slides.slide_data(run)
    s5 = data["slides"][4]
    claims = {c["claim_id"]: c for c in s5["claims"]}
    assert claims["s5.status"]["value"] == "неповний"
    assert s5["visual"]["complete"] is False
    assert s5["conclusion"].startswith("Статус неповний")


def test_cli_writes_both_files(run: Path, tmp_path: Path):
    out = tmp_path / "out"
    assert slides.main(["--run-dir", str(run), "--out", str(out)]) == 0
    data = json.loads((out / "slide_data.json").read_text(encoding="utf-8"))
    with (out / "slide_sources.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len(data["release_sources"]) > 0
    assert [r["claim_id"] for r in rows] == [
        r["claim_id"] for r in data["release_sources"]
    ]
    assert {r["artifact"] for r in rows if r["artifact"]}.isdisjoint({"main/wells.csv"})


def test_number_format_is_ukrainian():
    assert slides.fmt_num(2027.75, 2) == "2\u00a0027,75"
    assert slides.fmt_num(-0.37887, 2) == "−0,38"
    assert slides.fmt_num(-0.001, 2) == "0,00"
    assert slides.fmt_num(1.5, 1, signed=True) == "+1,5"
    assert slides.fmt_pct(24.4451, 1) == "24,4\u00a0%"


def test_run_without_bonus_uses_four_slides(tmp_path):
    run = synthetic_run.make_run(tmp_path, "syn-no-bonus", bonus=None)
    assert [s["n"] for s in slides.slide_data(run)["slides"]] == [1, 2, 3, 4]


def test_profile_without_decision_uses_four_slides(tmp_path):
    run = synthetic_run.make_run(tmp_path, "syn-profile-only", bonus="incomplete")
    (run / "bonus" / "decision.csv").unlink()
    (run / "bonus" / "moa.md").unlink()
    (run / "bonus" / "manifest.json").unlink()
    synthetic_run.write_stage_manifest(
        run / "bonus", run.name, extra={"status": "incomplete"}
    )
    assert [s["n"] for s in slides.slide_data(run)["slides"]] == [1, 2, 3, 4]
    from enamine.frontend.build import load_run

    bonus = load_run(run)["bonus"]
    assert len(bonus["x_profiles"]) == 57
    assert bonus["decision"] == []
    assert bonus["moa"] is None


def _slide5(data: dict) -> dict:
    return next(s for s in data["slides"] if s["n"] == 5)


def test_slide5_names_the_leading_class_from_the_joint_decision(run: Path):
    s5 = _slide5(slides.slide_data(run))
    claims = {c["claim_id"]: c for c in s5["claims"]}
    assert s5["visual"]["lead"] == "A" and s5["visual"]["alternative"]["class"] == "B"
    assert claims["s5.hypothesis"]["value"].startswith("A ·")
    assert claims["s5.confidence"]["value"] == "низька"
    assert claims["s5.rejected"]["value"] == "4 з 4"
    assert [r["class"] for r in s5["visual"]["classes"]["rows"]] == list("ABCDE")


def test_slide5_shares_show_numerator_and_denominator(run: Path):
    s5 = _slide5(slides.slide_data(run))
    for row in s5["visual"]["classes"]["rows"]:
        for unit in ("well", "comp"):
            for source in ("LINCS", "JUMP"):
                claim = next(
                    c for c in s5["claims"] if c["claim_id"] == row[unit][source]
                )
                assert re.fullmatch(r"\d+/\d+", claim["value"]), claim
                assert claim["source"]["artifact"] == "bonus/joint_sensitivity.csv"
                assert claim["source"]["field"] == "passed;total"


def test_slide5_never_turns_a_frequency_into_a_probability(run: Path):
    s5 = _slide5(slides.slide_data(run))
    text = " ".join([s5["conclusion"], s5["limitation"], s5["notes"]])
    assert "не ймовірність класу" in s5["limitation"]
    assert not re.search(r"100\s*%\s*(ймовір|клас)", text, re.IGNORECASE)
    assert "ймовірність класу" in text and "залежн" in s5["limitation"]


def test_slide5_states_the_cell_count_limit_from_the_assessment(run: Path):
    s5 = _slide5(slides.slide_data(run))
    claims = {c["claim_id"]: c for c in s5["claims"]}
    assert claims["s5.regime.x"]["value"] == "44,0\u00a0%"
    assert claims["s5.regime.lead.lincs"]["value"].endswith("\u00a0%")
    assert "клітин проти" in s5["limitation"]
    assert claims["s5.disc.correct"]["source"]["artifact"] == "bonus/assessment.json"


@pytest.mark.parametrize("joint", [False, "partial"])
def test_no_joint_tables_gives_four_slides_with_a_warning(tmp_path: Path, joint):
    run = synthetic_run.make_run(
        tmp_path, "syn-nojoint", bonus="incomplete", joint=joint
    )
    data = slides.slide_data(run)
    assert [s["n"] for s in data["slides"]] == ([1, 2, 3, 4])
    if joint is False:
        assert any("слайд 5 не побудовано" in w for w in data["warnings"])
