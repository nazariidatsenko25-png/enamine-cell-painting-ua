"""Offline commands for a single Enamine run."""

import argparse
import csv
import importlib
import json
import re
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

from .pack.manifest import sha256

COMMANDS = (
    "check-setup",
    "validate",
    "warmup",
    "main",
    "bonus",
    "demo",
    "verify",
    "run",
    "package",
)
RULES = {
    "ddof": 1,
    "cv_min": 0.001,
    "abs_r_max": 0.95,
    "signal_min": 0.8,
    "count_column": "Nuclei Nuclei Count wv1",
}


def run_path(root, name):
    if not name or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        raise ValueError("Invalid or missing --run-id")
    path = root / name
    if path.is_symlink():
        raise ValueError("Linked run directory")
    return path


def setup(cfg, raw):
    folder = Path(cfg["contracts"])
    snapshot = json.loads((folder / "snapshot.json").read_text())
    schemas = json.loads((folder / "io.json").read_text())["csv"]
    for name in ("main", "bonus"):
        for kind in ("features", "map"):
            path = folder / f"{name}_{kind}.csv"
            if not path.is_file():
                raise FileNotFoundError(path)
        if raw:
            path = Path(cfg["raw"]) / f"{name}-task" / snapshot[name]["file"]
            if sha256(path) != snapshot[name]["sha256"]:
                raise ValueError(f"Unexpected CSV version: {path}")
            print(f"{name}: CSV checksum OK")
    print(f"Contracts present, {len(schemas)} CSV schemas. No analysis performed.")


def load_main(cfg, config):
    from .ingest.read import read_main

    folder = Path(cfg["contracts"])
    for field, value in RULES.items():
        if cfg[field] != value:
            raise ValueError(f"Unsupported v1 setting: {field}")
    snapshot = json.loads((folder / "snapshot.json").read_text())["main"]
    synthetic = cfg.get("synthetic", False)
    path = (
        Path("tests/fixtures/synthetic/main/input.csv")
        if synthetic
        else Path(cfg["raw"]) / "main-task" / snapshot["file"]
    )
    wells = read_main(path, folder)
    if wells.attrs["synthetic"] is not synthetic:
        raise ValueError("Inconsistent input provenance")
    if not synthetic and wells.attrs["input_sha256"] != snapshot["sha256"]:
        raise ValueError("Unexpected 4T1 CSV version")
    wells.attrs["config"] = str(config)
    return wells


def entry(module, name="run"):
    target = getattr(importlib.import_module(f"enamine.{module}"), name, None)
    if not callable(target):
        raise NotImplementedError(f"enamine.{module}.{name} unavailable")
    return target


def execute(action, run, cfg, config):
    from .pack.verify import verify_stage

    stage = {"warmup": "main", "main": "analysis"}.get(action, action)
    dest = run / stage
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    run.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=run) as temp:
        work = Path(temp) / run.name
        out = work / stage
        work.mkdir()
        expected = out / "manifest.json"
        if action == "warmup":
            result = entry("warmup.metrics")(load_main(cfg, config), out)
        elif action == "main":
            verify_stage(run / "main", config=config)
            result = entry("main")(run / "main", out, Path("configs/analysis.toml"))
        elif action == "bonus":
            raw = (
                Path("tests/fixtures/synthetic/bonus")
                if cfg.get("synthetic")
                else Path(cfg["raw"]) / "bonus-task"
            )
            result = entry("bonus")(raw, out, Path("configs/bonus.toml"))
        else:
            demo = entry("frontend.build", "build_demo")
            for upstream in ("main", "analysis", "bonus"):
                if (run / upstream).exists():
                    verify_stage(run / upstream, config=config)
                    shutil.copytree(run / upstream, work / upstream)
            expected = out / "index.html"
            result = demo(work, out)
        if result != expected or not expected.is_file():
            raise ValueError(f"Missing {expected.name} from {action}")
        verify_stage(out, upstream=run, config=config)
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        out.rename(dest)
    print(dest / expected.name)


def attempt(action, run, cfg, config):
    try:
        execute(action, run, cfg, config)
        return True
    except (
        ValueError,
        RuntimeError,
        ImportError,
        TypeError,
        KeyError,
        OSError,
        csv.Error,
        ArithmeticError,
    ) as exc:
        print(f"{action} unavailable: {exc}", file=sys.stderr)
        return False


def dispatch(args):
    cfg = tomllib.loads(args.config.read_text())
    if args.command == "check-setup":
        setup(cfg, args.raw)
        return 0
    if args.command == "validate":
        wells = load_main(cfg, args.config)
        print(
            f"4T1: {len(wells)} wells, 238 measurements, 13 conditions, synthetic={wells.attrs['synthetic']}"
        )
        return 0
    root = Path(cfg["outputs"])
    run = run_path(root, args.run_id)
    if args.command == "run":
        if run.exists():
            raise FileExistsError(run)
        run.mkdir(parents=True)
        core = attempt("warmup", run, cfg, args.config) and attempt(
            "main", run, cfg, args.config
        )
        if args.core_only or not attempt("bonus", run, cfg, args.config):
            print("bonus_status=incomplete")
        return int(not core)
    if args.command == "verify":
        from .pack.verify import verify

        other = run_path(root, args.compare) if args.compare else None
        print(
            json.dumps(verify(run, other, args.stage, args.config), ensure_ascii=False)
        )
    elif args.command == "package":
        from .pack.build import build

        print(build(run, args.slides, config=args.config))
    else:
        return int(not attempt(args.command, run, cfg, args.config))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Enamine · local analysis")
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("--config", type=Path, default=Path("configs/base.toml"))
    parser.add_argument("--raw", action="store_true")
    parser.add_argument(
        "--core-only", action="store_true", help="Run only required 4T1 stages"
    )
    parser.add_argument("--run-id")
    parser.add_argument("--compare")
    parser.add_argument("--stage", choices=("main", "bonus", "analysis"))
    parser.add_argument("--slides", type=Path, default=Path("slides"))
    args = parser.parse_args()
    try:
        return dispatch(args)
    except (ValueError, OSError, KeyError, TypeError, csv.Error) as exc:
        print(f"{args.command}: {exc}", file=sys.stderr)
        return 1
