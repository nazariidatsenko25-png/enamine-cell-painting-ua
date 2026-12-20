"""Stage-local inventories. Paths in the manifest are relative to the stage."""

import csv
import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def code_hash(root: Path | None = None) -> str:
    root = root or Path(__file__).resolve().parents[1]
    sources = {
        p.relative_to(root).as_posix(): sha256(p) for p in sorted(root.rglob("*.py"))
    }
    return hashlib.sha256(json.dumps(sources, sort_keys=True).encode()).hexdigest()


def inventory(out: Path) -> list[dict]:
    files = []
    if out.is_symlink():
        raise ValueError(f"Linked directory: {out}")
    for path in sorted(out.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Linked artifact: {path}")
        if path.is_dir() or path == out / "manifest.json":
            continue
        rows = None
        if path.suffix == ".csv":
            with path.open(encoding="utf-8", newline="") as stream:
                reader = csv.reader(stream, strict=True)
                if not next(reader, None):
                    raise ValueError(f"Missing header: {path}")
                rows = sum(1 for _ in reader)
        files.append(
            {
                "path": path.relative_to(out).as_posix(),
                "sha256": sha256(path),
                "rows": rows,
                "size_bytes": path.stat().st_size,
            }
        )
    return files


def write_manifest(out: Path, metadata: dict) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    stage = metadata.get("stage", out.name)
    config = Path("configs") / (
        {"main": "base", "demo": "frontend", "delivery": "base"}.get(stage, stage)
        + ".toml"
    )
    info = {
        "run_id": out.parent.name,
        "stage": stage,
        "schema_version": "1.0",
        "input_sha256": None,
        "config_sha256": sha256(config) if config.is_file() else None,
        "code_sha256": code_hash(),
        "lock_sha256": sha256(Path("uv.lock")),
        "upstream_sha256": {},
        "status": "complete",
        "warnings": [],
    }
    info.update(metadata)
    info["artifacts"] = inventory(out)
    path = out / "manifest.json"
    content = json.dumps(info, ensure_ascii=False, allow_nan=False, indent=2)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(content + "\n")
    return path


def read_manifest(path: Path) -> dict:
    if path.is_symlink() or path.name != "manifest.json":
        raise ValueError(f"Invalid manifest: {path}")
    info = json.loads(path.read_text(encoding="utf-8"))
    actual = inventory(path.parent)
    if info.get("artifacts") != actual:
        names = {a["path"] for a in actual if a not in info.get("artifacts", [])}
        raise ValueError(f"Artifact mismatch in {path}: {sorted(names)}")
    return info


def build_main_manifest(wells, out: Path, selection) -> Path:
    reasons = selection.reason
    steps = [
        len(selection),
        int((reasons != "constant").sum()),
        int((~reasons.isin(["constant", "low_cv"])).sum()),
        int((selection.decision == "keep").sum()),
    ]
    attrs = wells.attrs
    return write_manifest(
        out,
        {
            "stage": "main",
            "run_id": attrs.get("run_id", out.parent.name),
            "synthetic": attrs.get("synthetic", True),
            "input_sha256": attrs.get("input_sha256"),
            "config_sha256": sha256(Path(attrs.get("config", "configs/base.toml"))),
            "ddof": 1,
            "n_features": steps[-1],
            "selection_steps": steps,
        },
    )
