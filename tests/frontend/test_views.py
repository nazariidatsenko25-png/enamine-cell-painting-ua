"""Run the jsdom walk-through over every screen for every run variant.

Covers selection states in Explorer, pair swap in Compare, the empty channel,
NA versus zero, all 12 Challenge cards (mouse and keyboard), four control
toggles and the bonus states (complete, incomplete, absent, v1 without joint tables,
expert review withheld, tampered tables). Requires Node and `npm ci` in frontend/.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from enamine.frontend.build import build_demo

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
SCRIPT = FRONTEND / "tests" / "dom.test.mjs"
NODE = shutil.which("node")
HAS_JSDOM = (FRONTEND / "node_modules" / "jsdom").is_dir()

pytestmark = pytest.mark.skipif(
    not (NODE and HAS_JSDOM),
    reason="DOM checks need node and `npm ci` in frontend/ (jsdom)",
)

VARIANTS = {
    "full": {},
    "no-bonus": {"bonus": None},
    "incomplete": {"bonus": "incomplete"},
    "no-analysis": {"analysis": False},
    "no-joint": {"joint": False},
    "no-review": {"bonus": "incomplete", "joint": "no-review"},
    "withheld": {},
    "partial": {"bonus": "incomplete", "joint": "partial"},
}


def _tamper(run):
    """A hash that no longer matches: the page must show no hypothesis at all."""
    path = run / "bonus" / "joint_summary.csv"
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")


@pytest.mark.parametrize("variant", list(VARIANTS))
def test_dom_walkthrough(make_run, variant):
    run = make_run(**VARIANTS[variant])
    if variant == "withheld":
        _tamper(run)
    html = build_demo(run, run / "demo")
    proc = subprocess.run(
        [NODE, str(SCRIPT), str(html), variant],
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
        cwd=FRONTEND,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert f"dom ok · {variant}" in proc.stdout
