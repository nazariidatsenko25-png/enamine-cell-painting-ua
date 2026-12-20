"""Risky inputs must stop the demo build before any HTML is written."""

import csv
import json

import pytest
from frontend_synthetic_run import remanifest, rewrite_manifest

from enamine.frontend.build import BuildError, build_demo, load_run


def _rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.reader(stream))


def _save(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream, lineterminator="\n").writerows(rows)


def test_synthetic_run_loads(make_run):
    run = make_run()
    data = load_run(run)
    assert data["meta"]["mode"] == "synthetic"
    assert data["meta"]["run_id"] == "syn-dev01"
    assert len(data["plate"]["wells"]) == 52
    assert len(data["conditions"]) == 13


def test_mixed_run_ids_rejected(make_run):
    run = make_run()
    rewrite_manifest(run / "analysis", run_id="other01")
    with pytest.raises(BuildError, match="run_id"):
        load_run(run)


def test_directory_name_must_match_manifest(make_run):
    run = make_run()
    for stage in ("main", "analysis", "bonus"):
        rewrite_manifest(run / stage, run_id="final01")
    with pytest.raises(BuildError, match="run_id"):
        load_run(run)


def test_wrong_hash_rejected(make_run):
    run = make_run()
    path = run / "analysis" / "dose.csv"
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(BuildError, match="sha256"):
        load_run(run)


def test_unlisted_artifact_rejected(make_run):
    run = make_run()
    info = json.loads((run / "main" / "manifest.json").read_text(encoding="utf-8"))
    info["artifacts"] = [a for a in info["artifacts"] if a["path"] != "warmup.csv"]
    (run / "main" / "manifest.json").write_text(json.dumps(info), encoding="utf-8")
    with pytest.raises(BuildError, match="warmup.csv"):
        load_run(run)


def test_missing_required_column_rejected(make_run):
    run = make_run()
    path = run / "main" / "warmup.csv"
    rows = _rows(path)
    idx = rows[0].index("signal")
    _save(path, [r[:idx] + r[idx + 1 :] for r in rows])
    remanifest(run / "main", "syn-dev01")
    with pytest.raises(BuildError, match="header"):
        load_run(run)


def test_duplicate_key_rejected(make_run):
    run = make_run()
    path = run / "analysis" / "validation.csv"
    rows = _rows(path)
    rows[2] = rows[1]
    _save(path, rows)
    remanifest(run / "analysis", "syn-dev01")
    with pytest.raises(BuildError, match="duplicate"):
        load_run(run)


def test_missing_main_rejected(make_run):
    run = make_run()
    (run / "main" / "warmup.csv").unlink()
    with pytest.raises(BuildError):
        load_run(run)


def test_synthetic_mixed_with_real_rejected(make_run):
    run = make_run()
    rewrite_manifest(run / "main", synthetic=False)
    with pytest.raises(BuildError, match="synthetic"):
        load_run(run)


def test_main_manifest_must_declare_mode(make_run):
    run = make_run()
    remanifest(run / "main", "syn-dev01", synthetic=None)
    with pytest.raises(BuildError, match="synthetic"):
        load_run(run)


def test_na_is_not_zero(make_run):
    data = load_run(make_run())
    sens = {
        (r["condition_id"], r["omitted_well"]): r for r in data["sensitivity"]["rows"]
    }
    na = sens[("cmpd1_ec50", "B03")]
    assert na["rms"] is None and na["valid"] is False and na["reason"]
    wv2 = [c for c in data["channels"] if c["channel"] == "wv2"]
    assert wv2 and all(c["mean_z2"] is None for c in wv2)
    cond = {c["condition_id"]: c for c in data["conditions"]}
    assert cond["cmpd3_ec20"]["median_r"] is None
    assert cond["cmpd3_ec20"]["signal"] == "unknown"


def test_nan_literal_rejected(make_run):
    run = make_run()
    path = run / "main" / "warmup.csv"
    rows = _rows(path)
    rows[1][rows[0].index("rms")] = "nan"
    _save(path, rows)
    remanifest(run / "main", "syn-dev01")
    with pytest.raises(BuildError, match="non-finite"):
        load_run(run)


def test_well_condition_mismatch_rejected(make_run):
    run = make_run()
    path = run / "main" / "wells.csv"
    rows = _rows(path)
    for r in rows[1:]:
        if r[0] == "O02":
            r[1] = "cmpd3_ec20"
    _save(path, rows)
    remanifest(run / "main", "syn-dev01")
    with pytest.raises(BuildError, match="O02"):
        load_run(run)


@pytest.mark.parametrize("bonus", [None, "incomplete", "complete"])
def test_bonus_states(make_run, bonus):
    data = load_run(make_run(bonus=bonus))
    expected = {None: "absent", "incomplete": "incomplete", "complete": "complete"}[
        bonus
    ]
    assert data["bonus"]["status"] == expected


def test_analysis_absent_has_status(make_run, tmp_path):
    run = make_run(analysis=False)
    data = load_run(run)
    assert data["analysis_status"] == "absent"
    html = build_demo(run, run / "demo")
    assert html.is_file()
