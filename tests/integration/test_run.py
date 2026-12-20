import json
import sys
from pathlib import Path

import pytest

from enamine.cli import main
from enamine.pack.manifest import read_manifest


@pytest.fixture
def command(tmp_path, monkeypatch):
    cfg = tmp_path / "base.toml"
    cfg.write_text(
        Path("configs/base.toml")
        .read_text()
        .replace('"outputs"', json.dumps(str(tmp_path)))
        + "\nsynthetic = true\n"
    )

    def execute(action, run_id="test01", *extra):
        args = ["enamine", action, "--config", str(cfg)]
        if run_id:
            args.extend(["--run-id", run_id])
        monkeypatch.setattr(sys, "argv", [*args, *extra])
        return main()

    return execute


def test_offline_repeat(command, tmp_path):
    assert command("check-setup", None) == 0
    assert command("validate", None) == 0
    assert command("warmup") == 0
    path = tmp_path / "test01/main/manifest.json"
    info = read_manifest(path)
    assert info["synthetic"] and len(info["artifacts"]) == 6
    assert command("warmup") != 0
    assert read_manifest(path) == info
    assert command("warmup", "../escape") != 0
    assert command("warmup", "test02") == 0
    assert command("verify", "test01", "--compare", "test02", "--stage", "main") == 0
    assert command("verify") != 0


@pytest.mark.parametrize(
    "action,module", [("main", "main"), ("bonus", "bonus"), ("demo", "frontend.build")]
)
def test_missing_stage(command, tmp_path, monkeypatch, capsys, action, module):
    monkeypatch.setitem(sys.modules, f"enamine.{module}", None)
    if action != "bonus":
        assert command("warmup") == 0
    assert command(action) != 0
    assert action in capsys.readouterr().err
    assert not (
        tmp_path / "test01" / ("analysis" if action == "main" else action)
    ).exists()


def test_bonus_independent(command, tmp_path, monkeypatch):
    import enamine.bonus

    calls = []

    def bonus(raw_dir, out, config):
        calls.append((raw_dir, config))
        raise NotImplementedError("pending")

    monkeypatch.setattr(enamine.bonus, "run", bonus, raising=False)
    monkeypatch.setitem(sys.modules, "enamine.main", None)
    assert command("run") != 0
    assert calls == [
        (Path("tests/fixtures/synthetic/bonus"), Path("configs/bonus.toml"))
    ]
    assert (tmp_path / "test01/main/manifest.json").exists()
    assert not (tmp_path / "test01/bonus").exists()
