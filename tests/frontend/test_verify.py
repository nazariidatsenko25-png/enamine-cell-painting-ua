"""The demo manifest passes the shared verifier that gates delivery."""

from pathlib import Path

from enamine.frontend.build import build_demo
from enamine.pack.manifest import code_hash, read_manifest
from enamine.pack.verify import verify_stage


def _synthetic_config(tmp_path: Path) -> Path:
    path = tmp_path / "base.toml"
    path.write_text(Path("configs/base.toml").read_text() + "\nsynthetic = true\n")
    return path


def test_demo_passes_shared_verify_stage(make_run, tmp_path):
    run = make_run()
    build_demo(run, run / "demo")
    info = verify_stage(run / "demo", config=_synthetic_config(tmp_path))
    assert info["status"] == "complete"
    assert info["code_sha256"] == code_hash()
    assert info["synthetic"] is True
    assert set(info["upstream_sha256"]) == {"main", "analysis", "bonus"}


def test_demo_without_bonus_binds_only_existing_stages(make_run, tmp_path):
    run = make_run("syn-nobonus", bonus=None)
    build_demo(run, run / "demo")
    info = verify_stage(run / "demo", config=_synthetic_config(tmp_path))
    assert set(info["upstream_sha256"]) == {"main", "analysis"}
    assert read_manifest(run / "demo" / "manifest.json")["run_id"] == "syn-nobonus"
