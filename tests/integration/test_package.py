import json
from pathlib import Path

import pandas as pd
import pytest

from enamine.ingest.read import read_main
from enamine.pack.build import check_sources
from enamine.pack.manifest import inventory
from enamine.pack.verify import verify_stage
from enamine.warmup.metrics import run


@pytest.fixture
def stage(tmp_path):
    wells = read_main(
        Path("tests/fixtures/synthetic/main/input.csv"), Path("contracts")
    )
    return run(wells, tmp_path / "synthetic/main").parent


@pytest.mark.parametrize(
    "field",
    [
        "run_id",
        "schema_version",
        "synthetic",
        "sha256",
        "rows",
        "keys",
        "header",
        "nan",
    ],
)
def test_tampering(stage, field, tmp_path):
    cfg = tmp_path / "base.toml"
    cfg.write_text(Path("configs/base.toml").read_text() + "\nsynthetic=true\n")
    from enamine.pack.manifest import sha256

    path = stage / "manifest.json"
    info = json.loads(path.read_text())
    info["config_sha256"] = sha256(cfg)
    path.write_text(json.dumps(info))
    verify_stage(stage, config=cfg)
    if field in ("rows", "keys", "header", "sha256", "nan"):
        table = pd.read_csv(stage / "warmup.csv")
        if field in ("sha256", "nan"):
            table.loc[0, "rms"] = 12345 if field == "sha256" else float("nan")
        if field == "rows":
            table = table.iloc[:-1]
        if field == "keys":
            table.loc[1, "condition_id"] = "wrong"
        if field == "header":
            table = table.rename(columns={"ec": "EC"})
        table.to_csv(stage / "warmup.csv", index=False)
        if field != "sha256":
            info["artifacts"] = inventory(stage)
    else:
        info[field] = False if field == "synthetic" else "other"
    path.write_text(json.dumps(info))
    with pytest.raises(ValueError):
        verify_stage(stage, config=cfg)


def test_slide_source(stage, tmp_path):
    row = [
        "1",
        "control",
        "synthetic",
        "main/warmup.csv",
        "condition_id=dmso",
        "count_pct_dmso",
        "100.0",
        "",
    ]
    columns = json.loads(Path("contracts/io.json").read_text())["csv"][
        "delivery/slide_sources.csv"
    ]
    source = tmp_path / "slide_sources.csv"
    for i, bad in [
        (None, None),
        (2, "wrong"),
        (3, "../warmup.csv"),
        (4, "condition_id=missing"),
        (5, "bad"),
        (6, "100.1"),
    ]:
        claim = row.copy()
        if i is not None:
            claim[i] = bad
        pd.DataFrame([claim], columns=columns).to_csv(source, index=False)
        if i is None:
            check_sources(stage.parent, source, {"main/warmup.csv"})
        else:
            with pytest.raises(ValueError):
                check_sources(stage.parent, source, {"main/warmup.csv"})


def test_sources_without_git(tmp_path, monkeypatch):
    # An integration archive has no .git: every merged module must be packaged.
    import shutil

    from enamine.pack.build import package_sources

    root = Path("src/enamine").resolve()
    expected = {p.relative_to(root.parents[1]).as_posix() for p in root.rglob("*.py")}
    shutil.copytree(
        root, tmp_path / "src/enamine", ignore=shutil.ignore_patterns("__pycache__")
    )
    monkeypatch.chdir(tmp_path)
    assert {p.as_posix() for p in package_sources()} == expected
    (tmp_path / "src/enamine/main/unreviewed.py").write_text("")
    with pytest.raises(ValueError, match="Review new Python modules"):
        package_sources()
