"""slide_sources.csv written for a run passes the release check in pack.build."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from enamine.frontend import slides
from enamine.pack.build import check_sources


def _allowed(run: Path) -> set[str]:
    """Artifacts a delivery carries: every contract CSV present, except wells.csv."""
    csvs = json.loads(Path("contracts/io.json").read_text())["csv"]
    return {
        name
        for name in csvs
        if name.split("/")[0] in ("main", "analysis", "bonus")
        and not name.endswith("/wells.csv")
        and (run / name).is_file()
    }


def test_run_sources_pass_check_sources(make_run, tmp_path):
    run = make_run()
    out = tmp_path / "slides"
    slides.write_outputs(slides.slide_data(run), out)
    pages = check_sources(run, out / "slide_sources.csv", _allowed(run))
    assert pages == {"1", "2", "3", "4", "5"}


def test_run_sources_have_no_aggregate_or_manifest_rows(make_run, tmp_path):
    run = make_run()
    out = tmp_path / "slides"
    slides.write_outputs(slides.slide_data(run), out)
    with (out / "slide_sources.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        if row["artifact"]:
            assert row["artifact"].endswith(".csv") and not row["artifact"].endswith(
                "wells.csv"
            )
            assert row["row_key"] != "*" and "&" not in row["row_key"]


LABELS = {
    "piperine": "Piperine",
    "cmpd1": "Cmpd 1",
    "cmpd2": "Cmpd 2",
    "cmpd3": "Cmpd 3",
}


def _relabel(path: Path, columns: tuple[str, ...]) -> None:
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        header, rows = reader.fieldnames, list(reader)
    for row in rows:
        for column in columns:
            row[column] = LABELS.get(row[column], row[column])
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _sort_pairs(path: Path) -> None:
    """P2 stores each overlap pair once, labels in alphabetical order."""
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        header, rows = reader.fieldnames, list(reader)
    for row in rows:
        row["compound_a"], row["compound_b"] = sorted(
            (row["compound_a"], row["compound_b"])
        )
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def test_plate_map_compound_labels_are_resolved(make_run, tmp_path):
    """The real analysis tables name compounds 'Piperine', 'Cmpd 1'; the sources must too."""
    import frontend_synthetic_run as syn

    run = make_run()
    analysis = run / "analysis"
    _relabel(analysis / "dose.csv", ("compound",))
    _relabel(analysis / "findings.csv", ("compound",))
    _relabel(analysis / "overlap.csv", ("compound_a", "compound_b"))
    _sort_pairs(analysis / "overlap.csv")
    _relabel(analysis / "validation.csv", ("truth", "predicted"))
    summary = json.loads((analysis / "sensitivity_summary.json").read_text())
    for entry in summary:
        entry["compound"] = LABELS[entry["compound"]]
    (analysis / "sensitivity_summary.json").write_text(json.dumps(summary))
    syn.remanifest(analysis, run.name)
    out = tmp_path / "slides"
    slides.write_outputs(slides.slide_data(run), out)
    pages = check_sources(run, out / "slide_sources.csv", _allowed(run))
    assert pages == {"1", "2", "3", "4", "5"}
    with (out / "slide_sources.csv").open(encoding="utf-8", newline="") as stream:
        keys = [
            r["row_key"]
            for r in csv.DictReader(stream)
            if r["artifact"] == "analysis/dose.csv"
        ]
    assert keys and all(k.startswith("compound=") and k[9].isupper() for k in keys)
