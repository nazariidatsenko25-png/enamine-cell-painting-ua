import importlib.util
import json
import sys
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "frontend_synthetic_run", Path(__file__).parent / "fixtures" / "synthetic_run.py"
)
synthetic_run = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(synthetic_run)
sys.modules["frontend_synthetic_run"] = synthetic_run


@pytest.fixture
def make_run(tmp_path):
    def factory(run_id="syn-dev01", **kwargs):
        return synthetic_run.make_run(tmp_path / "outputs", run_id, **kwargs)

    return factory


def rewrite_manifest(stage_dir: Path, **changes):
    path = stage_dir / "manifest.json"
    info = json.loads(path.read_text(encoding="utf-8"))
    info.update(changes)
    path.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")


def remanifest(stage_dir: Path, run_id: str, **kwargs):
    (stage_dir / "manifest.json").unlink()
    synthetic_run.write_stage_manifest(stage_dir, run_id, **kwargs)


synthetic_run.rewrite_manifest = rewrite_manifest
synthetic_run.remanifest = remanifest
