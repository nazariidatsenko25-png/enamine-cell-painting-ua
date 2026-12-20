"""P2.1 · contract of main/__init__.py::run on synthetic input only."""

from __future__ import annotations

import csv
import hashlib
import inspect
import json
from pathlib import Path

import pandas as pd
import pytest

from enamine import main as main_stage

SCHEMA_VERSION = json.loads(Path("contracts/io.json").read_text(encoding="utf-8"))[
    "version"
]


def _reject(name: str) -> None:
    raise AssertionError(f"non-finite literal in JSON: {name}")


REQUIRED_TABLES = (
    "dose.csv",
    "drivers.csv",
    "channels.csv",
    "overlap.csv",
    "validation.csv",
    "sensitivity.csv",
    "findings.csv",
)
REQUIRED_FIGURES = ("dose.png", "profiles.png", "overlap.png", "validation.png")


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_signature() -> None:
    parameters = list(inspect.signature(main_stage.run).parameters)
    assert parameters[:3] == ["main_dir", "out", "config"]


def test_missing_condition_id_is_explicit(
    synthetic_main_dir: Path, config_path: Path, tmp_path: Path
) -> None:
    wells = pd.read_csv(synthetic_main_dir / "wells.csv")
    wells.drop(columns=["condition_id"]).to_csv(
        synthetic_main_dir / "wells.csv", index=False
    )
    with pytest.raises(ValueError, match="condition_id"):
        main_stage.run(synthetic_main_dir, tmp_path / "analysis", config_path)


def test_missing_wells_is_explicit(tmp_path: Path, config_path: Path) -> None:
    empty = tmp_path / "main"
    empty.mkdir()
    with pytest.raises(FileNotFoundError, match="wells.csv"):
        main_stage.run(empty, tmp_path / "analysis", config_path)


def test_incompatible_manifest_blocks_run(
    synthetic_main_dir: Path, config_path: Path, tmp_path: Path
) -> None:
    manifest = {"run_id": "dev01", "stage": "main", "schema_version": "0.9"}
    (synthetic_main_dir / "manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="schema_version"):
        main_stage.run(synthetic_main_dir, tmp_path / "analysis", config_path)


def test_wrong_stage_manifest_blocks_run(
    synthetic_main_dir: Path, config_path: Path, tmp_path: Path
) -> None:
    manifest = {"run_id": "dev01", "stage": "bonus", "schema_version": SCHEMA_VERSION}
    (synthetic_main_dir / "manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="stage"):
        main_stage.run(synthetic_main_dir, tmp_path / "analysis", config_path)


@pytest.fixture(scope="module")
def synthetic_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    source = Path("tests/fixtures/synthetic/main/wells.csv").resolve()
    stage = tmp_path_factory.mktemp("run") / "main"
    stage.mkdir()
    (stage / "wells.csv").write_bytes(source.read_bytes())
    out = stage.parent / "analysis"
    return main_stage.run(stage, out, Path("configs/analysis.toml").resolve())


def test_manifest_is_returned(synthetic_run: Path) -> None:
    assert synthetic_run.name == "manifest.json"
    manifest = json.loads(synthetic_run.read_text(encoding="utf-8"))
    assert manifest["stage"] == "analysis"
    assert manifest["schema_version"] == SCHEMA_VERSION
    assert manifest["synthetic"] is True
    assert manifest["status"] == "complete"
    assert manifest["upstream_sha256"] == {}
    assert "manifest.json" not in {item["path"] for item in manifest["artifacts"]}


def test_manifest_matches_the_shared_inventory(synthetic_run: Path) -> None:
    """pack/verify.py rebuilds this list, so every field has to agree."""
    manifest = json.loads(synthetic_run.read_text(encoding="utf-8"))
    out = synthetic_run.parent
    listed = {item["path"]: item for item in manifest["artifacts"]}
    on_disk = {
        path.relative_to(out).as_posix()
        for path in out.rglob("*")
        if path.is_file() and path.name != "manifest.json"
    }
    assert set(listed) == on_disk
    for name, item in listed.items():
        path = out / name
        assert item["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert item["size_bytes"] == path.stat().st_size
        if name.endswith(".csv"):
            assert (
                item["rows"]
                == sum(1 for _ in path.read_text(encoding="utf-8").splitlines()) - 1
            )
        else:
            assert item["rows"] is None


def test_upstream_manifest_is_recorded_by_stage(tmp_path: Path) -> None:
    stage = tmp_path / "main"
    stage.mkdir()
    (stage / "wells.csv").write_bytes(
        Path("tests/fixtures/synthetic/main/wells.csv").read_bytes()
    )
    parent = {
        "run_id": tmp_path.name,
        "stage": "main",
        "schema_version": SCHEMA_VERSION,
    }
    (stage / "manifest.json").write_text(json.dumps(parent), encoding="utf-8")
    produced = main_stage.run(
        stage, tmp_path / "analysis", Path("configs/analysis.toml").resolve()
    )
    manifest = json.loads(produced.read_text(encoding="utf-8"))
    digest = hashlib.sha256((stage / "manifest.json").read_bytes()).hexdigest()
    assert manifest["upstream_sha256"] == {"main": digest}


def test_finished_stage_is_not_overwritten(synthetic_run: Path) -> None:
    source = synthetic_run.parent.parent / "main"
    with pytest.raises(FileExistsError):
        main_stage.run(
            source, synthetic_run.parent, Path("configs/analysis.toml").resolve()
        )


def test_all_required_outputs_exist(
    synthetic_run: Path, io_schema: dict[str, list[str]]
) -> None:
    out = synthetic_run.parent
    for name in REQUIRED_TABLES:
        path = out / name
        assert path.is_file(), name
        rows = read_rows(path)
        assert list(rows[0]) == io_schema[f"analysis/{name}"]
    for name in REQUIRED_FIGURES:
        assert (out / "figures" / name).stat().st_size > 0
    assert (out / "folds.json").is_file()
    assert (out / "sensitivity_summary.json").is_file()


def test_table_sizes(synthetic_run: Path) -> None:
    out = synthetic_run.parent
    features = len(read_rows(out / "drivers.csv")) / 12
    assert features == int(features)
    assert len(read_rows(out / "dose.csv")) == 4
    assert len(read_rows(out / "findings.csv")) == 4
    assert len(read_rows(out / "channels.csv")) == 60
    assert len(read_rows(out / "overlap.csv")) == 36
    assert len(read_rows(out / "validation.csv")) == 36
    assert len(read_rows(out / "sensitivity.csv")) == 48


def test_unique_keys(synthetic_run: Path) -> None:
    out = synthetic_run.parent
    keys = {
        "drivers.csv": ("condition_id", "feature_id"),
        "channels.csv": ("condition_id", "channel"),
        "overlap.csv": ("ec", "compound_a", "compound_b", "k"),
        "validation.csv": ("method", "condition_id"),
        "sensitivity.csv": ("condition_id", "omitted_well"),
        "dose.csv": ("compound",),
    }
    for name, key in keys.items():
        rows = read_rows(out / name)
        seen = [tuple(row[field] for field in key) for row in rows]
        assert len(set(seen)) == len(seen), name


def test_synthetic_input_is_not_scored_against_real_snapshot(
    synthetic_run: Path,
) -> None:
    manifest = json.loads(synthetic_run.read_text(encoding="utf-8"))
    assert any("synthetic" in warning for warning in manifest["warnings"])


def test_json_outputs_use_null_not_nan(synthetic_run: Path) -> None:
    for name in ("folds.json", "sensitivity_summary.json"):
        text = (synthetic_run.parent / name).read_text(encoding="utf-8")
        assert "NaN" not in text
        json.loads(text, parse_constant=_reject)


def test_row_order_does_not_change_numbers(tmp_path: Path) -> None:
    source = pd.read_csv("tests/fixtures/synthetic/main/wells.csv")
    stage = tmp_path / "main"
    stage.mkdir()
    shuffled = source.iloc[::-1].reset_index(drop=True)
    columns = list(source.columns[:5]) + sorted(source.columns[5:], reverse=True)
    shuffled[columns].to_csv(stage / "wells.csv", index=False)
    out = main_stage.run(
        stage, tmp_path / "analysis", Path("configs/analysis.toml").resolve()
    )
    expected = pd.read_csv(Path("tests/fixtures/synthetic/main/wells.csv"))
    direct = tmp_path / "direct"
    direct.mkdir()
    expected.to_csv(direct / "wells.csv", index=False)
    other = main_stage.run(
        direct, tmp_path / "analysis2", Path("configs/analysis.toml").resolve()
    )
    for name in REQUIRED_TABLES:
        left = pd.read_csv(out.parent / name)
        right = pd.read_csv(other.parent / name)
        pd.testing.assert_frame_equal(left, right)
