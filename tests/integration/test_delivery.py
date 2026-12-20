"""End-to-end delivery assembly on real 4T1 main and placeholder P2/P4 stages.

The analysis, demo and slide files below are contract-shaped placeholders that
exercise pack.build and pack.verify. They are not scientific results and do not
stand in for the P2-P4 implementations.
"""

import json
import zipfile
from itertools import combinations
from pathlib import Path

import pandas as pd
import pytest

from enamine.ingest.read import read_main
from enamine.pack.build import build
from enamine.pack.manifest import inventory, read_manifest, sha256, write_manifest
from enamine.pack.verify import verify_delivery
from enamine.warmup.metrics import run as warmup

BASE = Path("configs/base.toml")
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16
IO = json.loads(Path("contracts/io.json").read_text())["csv"]


@pytest.fixture(scope="module")
def source_4t1():
    snapshot = json.loads(Path("contracts/snapshot.json").read_text())["main"]
    source = Path("data/raw/main-task") / snapshot["file"]
    if not source.is_file():
        pytest.skip("Local organizer 4T1 CSV unavailable")
    return source


def frame(name, rows):
    return pd.DataFrame(rows, columns=IO[name])


def fake_analysis(run):
    plate = pd.read_csv("contracts/main_map.csv", dtype=str, keep_default_na=False)
    treated = plate[plate.condition_id != "dmso"]
    conditions = list(treated.condition_id.unique())
    condition_compound = (
        treated.drop_duplicates("condition_id").set_index("condition_id").compound
    )
    compounds = sorted(treated.compound.unique())
    ecs = sorted(treated.ec.unique())
    features = list(pd.read_csv(run / "main/profiles.csv", nrows=0))[1:]
    out = run / "analysis"
    (out / "figures").mkdir(parents=True)
    tables = {
        "dose": [[c, 1.5, 2.5, 3.5, 1, 1, "up", "EC20", "-"] for c in compounds],
        "findings": [[c, "-", "-", "-", "-"] for c in compounds],
        "drivers": [
            [c, f, i + 1, 0.1, 0.01, "wv1", "Cells"]
            for c in conditions
            for i, f in enumerate(features)
        ],
        "channels": [
            [c, f"wv{i}", 1, 0.5, 0.2] for c in conditions for i in range(1, 6)
        ],
        "sensitivity": [
            [c, w, 1.0, 1, ""] for c in conditions for w in ("B02", "B03", "B04", "B05")
        ],
        "validation": [
            [
                m,
                c.split("_")[1].upper(),
                c,
                condition_compound[c],
                condition_compound[c],
                "correct",
                "",
                0,
                0,
                0,
                0,
                0.5,
            ]
            for m in ("count", "full", "no_counts")
            for c in conditions
        ],
        "overlap": [
            [ec, a, b, k, "", 0, 1, 0.0, "", "", ""]
            for ec in ecs
            for a, b in combinations(compounds, 2)
            for k in (5, 10)
        ],
    }
    for name, rows in tables.items():
        frame(f"analysis/{name}.csv", rows).to_csv(out / f"{name}.csv", index=False)
    summary = [
        {"compound": c, "unchanged": 4, "changed": 0, "unknown": 0} for c in compounds
    ]
    (out / "sensitivity_summary.json").write_text(json.dumps(summary))
    folds = [
        {
            "heldout_ec": ec,
            "train_wells": sorted(plate.well[plate.ec != ec]),
            "test_wells": sorted(plate.well[plate.ec == ec]),
        }
        for ec in ecs
    ]
    (out / "folds.json").write_text(json.dumps(folds))
    for name in ("dose", "profiles", "overlap", "validation"):
        (out / "figures" / f"{name}.png").write_bytes(PNG)
    (out / "figures/captions.json").write_text("{}")
    write_manifest(
        out,
        {
            "stage": "analysis",
            "synthetic": False,
            "upstream_sha256": {"main": sha256(run / "main/manifest.json")},
        },
    )


def fake_demo(run):
    out = run / "demo"
    out.mkdir()
    (out / "index.html").write_text("<!doctype html><title>demo</title>")
    write_manifest(
        out,
        {
            "stage": "demo",
            "synthetic": False,
            "upstream_sha256": {
                n: sha256(run / n / "manifest.json") for n in ("main", "analysis")
            },
        },
    )


def fake_slides(folder, run_id, pages=4, claims=None):
    folder.mkdir()
    with zipfile.ZipFile(folder / "enamine.pptx", "w") as deck:
        deck.writestr("[Content_Types].xml", "<Types/>")
        for i in range(1, pages + 1):
            deck.writestr(f"ppt/slides/slide{i}.xml", "<p:sld/>")
    (folder / "enamine.pdf").write_bytes(b"%PDF-1.7\n%%EOF\n")
    rows = claims or [
        ["1", "o_rms", run_id, "main/warmup.csv", "condition_id=cmpd2_ec20", "rms", "6.81", ""],
        ["2", "dose", run_id, "analysis/dose.csv", "compound=Piperine", "rms20", "1.5", ""],
        ["3", "ch", run_id, "analysis/channels.csv", "condition_id=cmpd1_ec90;channel=wv2", "share", "0.2", ""],
        ["4", "val", run_id, "analysis/validation.csv", "method=full;condition_id=cmpd3_ec50", "status", "correct", ""],
    ]  # fmt: skip
    frame("delivery/slide_sources.csv", rows).to_csv(
        folder / "slide_sources.csv", index=False
    )
    (folder / "slide_claims.csv").write_text("claim_id\nplaceholder\n")
    (folder / "slide_manifest.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "artifacts": {
                    name: sha256(folder / name)
                    for name in (
                        "enamine.pptx",
                        "enamine.pdf",
                        "slide_sources.csv",
                        "slide_claims.csv",
                    )
                },
            }
        )
    )
    return folder


@pytest.fixture
def run_dir(tmp_path, source_4t1):
    run = tmp_path / "final01"
    warmup(read_main(source_4t1, Path("contracts")), run / "main")
    fake_analysis(run)
    return run


def files(folder):
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("demo", [False, True])
def test_delivery(run_dir, tmp_path, demo, monkeypatch):
    # This test uses intentionally minimal stage/deck placeholders; real render
    # verification is exercised by the P4 integration tests.
    import enamine.frontend.build as frontend
    import enamine.frontend.slides as slides_module

    monkeypatch.setattr(frontend, "load_run", lambda _run: {})
    monkeypatch.setattr(
        frontend, "render", lambda _data: "<!doctype html><title>demo</title>"
    )
    monkeypatch.setattr(slides_module, "verify_slide_bundle", lambda _run, _slides: 4)
    if demo:
        fake_demo(run_dir)
    slides = fake_slides(tmp_path / "slides", run_dir.name)
    dest = build(run_dir, slides, config=BASE)
    assert dest == run_dir / "delivery"
    info = read_manifest(dest / "manifest.json")
    assert info["run_id"] == "final01" and info["synthetic"] is False
    assert info["core_status"] == "complete"
    assert info["bonus_status"] == "incomplete"
    assert info["demo_status"] == ("complete" if demo else "static")
    assert any("Bonus" in w for w in info["warnings"])
    assert any("validation.png" in w for w in info["warnings"]) is not demo
    assert info["upstream_sha256"]["main"] == sha256(run_dir / "main/manifest.json")
    content = files(dest)
    required = {
        "README.md",
        "uv.lock",
        "pyproject.toml",
        "slide_sources.csv",
        "slides/enamine.pptx",
        "slides/enamine.pdf",
        "main/warmup.csv",
        "main/profiles.csv",
        "main/selection.csv",
        "analysis/dose.csv",
        "analysis/figures/validation.png",
        "src/enamine/cli.py",
        "contracts/io.json",
    }
    assert required <= content
    assert "analysis/figures/captions.json" in content
    assert "docs/biology/biological_interpretation.md" in content
    assert (
        "не містить перевіреного експертного рішення"
        in (dest / "docs/biology/bonus_methodology.md").read_text()
    )
    assert "references/decision.csv" not in content
    assert ("demo/index.html" in content) is demo
    assert ("demo/static.html" in content) is not demo
    assert not any(p.endswith("wells.csv") and "z_wells" not in p for p in content)
    assert not any(p.startswith(("data/raw", "outputs")) for p in content)
    assert not any("__pycache__" in p or p.endswith((".pyc", ".env")) for p in content)
    for path in content - {"manifest.json"}:
        if path in files(run_dir) - {"main/manifest.json", "analysis/manifest.json"}:
            assert sha256(dest / path) == sha256(run_dir / path)
    with pytest.raises(FileExistsError):
        build(run_dir, slides, config=BASE)
    (dest / "main/warmup.csv").unlink()
    info["artifacts"] = inventory(dest)
    (dest / "manifest.json").write_text(json.dumps(info))
    with pytest.raises(ValueError, match="Missing or unexpected main"):
        verify_delivery(dest)


def blocked(run_dir, slides, match):
    with pytest.raises(ValueError, match=match):
        build(run_dir, slides, config=BASE)
    assert not (run_dir / "delivery").exists()
    assert not [p for p in run_dir.iterdir() if p.name.startswith("tmp")]


def test_tampered_analysis_blocks(run_dir, tmp_path):
    slides = fake_slides(tmp_path / "slides", run_dir.name)
    with (run_dir / "analysis/dose.csv").open("a") as stream:
        stream.write("\n")
    blocked(run_dir, slides, "Artifact mismatch")


def test_stale_main_blocks(run_dir, tmp_path):
    slides = fake_slides(tmp_path / "slides", run_dir.name)
    path = run_dir / "analysis/manifest.json"
    info = json.loads(path.read_text())
    info["upstream_sha256"]["main"] = "0" * 64
    path.write_text(json.dumps(info))
    blocked(run_dir, slides, "stale main")


@pytest.mark.parametrize(
    "case,match",
    [
        ("other_run", "run_id"),
        ("missing_slide", "Missing slide sources"),
        ("wrong_value", "Value mismatch"),
        ("raw_artifact", "Unexpected source"),
    ],
)
def test_slide_sources_block(run_dir, tmp_path, case, match):
    claims = [
        ["1", "a", run_dir.name, "main/warmup.csv", "condition_id=dmso", "count_mean", "3007", ""],
        ["2", "b", run_dir.name, "main/warmup.csv", "condition_id=dmso", "n_wells", "4", ""],
        ["3", "c", run_dir.name, "main/warmup.csv", "condition_id=dmso", "signal", "weak", ""],
        ["4", "d", run_dir.name, "main/warmup.csv", "condition_id=dmso", "valid_pairs", "6", ""],
    ]  # fmt: skip
    if case == "other_run":
        claims[0][2] = "repeat01"
    if case == "missing_slide":
        claims = claims[:3]
    if case == "wrong_value":
        claims[0][6] = "3008"
    if case == "raw_artifact":
        claims[0][3] = "main/wells.csv"
    blocked(
        run_dir, fake_slides(tmp_path / "slides", run_dir.name, claims=claims), match
    )


def test_synthetic_config_blocks(run_dir, tmp_path):
    cfg = tmp_path / "base.toml"
    cfg.write_text(BASE.read_text() + "\nsynthetic = true\n")
    with pytest.raises(ValueError, match="Synthetic"):
        build(run_dir, fake_slides(tmp_path / "slides", run_dir.name), config=cfg)


def test_withheld_bonus_only_ships_the_neutral_protocol():
    from enamine.pack.build import _bonus_methodology

    files = {"bonus/assessment.json", "bonus/evidence.csv"}
    assert _bonus_methodology(files) == "bonus_protocol.md"
    assert _bonus_methodology(files | {"bonus/decision.csv"}) == "bonus_methodology.md"
