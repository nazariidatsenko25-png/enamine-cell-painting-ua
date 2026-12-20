"""Enamine bonus · review. Binds an expert statement to the facts it was written on.

``references/reviewed.json`` is the record that a person read the comparison
and wrote ``references/decision.csv``, ``references/joint_review.csv`` and
``docs/biology/moa.md`` for exactly these facts. It stores

* the method version and a hash of the algorithm sources, so a changed rule
  invalidates the approval even when every input file is byte-identical;
* the hashes of every derived table the statement rests on (profile, counts,
  effects, reference signs, evidence, joint tables, reference plan);
* the hashes of the curated reference tables and of the three expert files.

Nothing renews the record automatically. After the expert has re-read the
numbers, ``python -m enamine.bonus.review stamp`` writes a new one; any other
change leaves the expert text withheld and the stage ``incomplete``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
import tomllib
from pathlib import Path

import pandas as pd

from ..pack.manifest import sha256
from .assessment import validate_joint_review
from .decision import validate_decision
from .joint import METHOD_VERSION

DEFAULT_FOLDER = Path("references")
MOA_SOURCE = Path("docs/biology/moa.md")
ALGORITHM_FILES = (
    "__init__.py", "assessment.py", "compare.py", "decision.py", "effects.py", "joint.py",
    "profile.py", "read.py", "references.py", "review.py",
)  # fmt: skip
CONTRACT_FILES = ("contracts/bonus_features.csv", "contracts/bonus_map.csv")
DERIVED = (
    "reference_plan.csv", "reference_signs.csv", "x_profiles.csv", "x_counts.csv", "x_effects.csv",
    "evidence.csv", "joint_observations.csv", "joint_compounds.csv",
    "joint_summary.csv", "joint_sensitivity.csv", "joint_ranking.csv",
    "joint_magnitude.csv", "joint_discrimination.csv",
)  # fmt: skip
CURATED = (
    "compounds.csv", "measurements.csv", "decision.csv", "joint_review.csv", "coverage.json",
)  # fmt: skip


def algorithm_sha256(package: Path | None = None) -> str:
    """Digest of the sources that define the comparison and the joint pattern."""
    package = package or Path(__file__).resolve().parent
    digest = {name: sha256(package / name) for name in ALGORITHM_FILES}
    return hashlib.sha256(json.dumps(digest, sort_keys=True).encode()).hexdigest()


def expected_record(out: Path, folder: Path = DEFAULT_FOLDER) -> dict | None:
    """The record that matches the given stage folder, or ``None`` if incomplete."""
    sources = [folder / name for name in CURATED] + [MOA_SOURCE]
    derived = [Path(out) / name for name in DERIVED]
    if not all(path.is_file() for path in (*sources, *derived)):
        return None
    record: dict[str, object] = {
        "method_version": METHOD_VERSION,
        "algorithm_sha256": algorithm_sha256(),
    }
    record |= {f"contracts/{Path(n).name}": sha256(Path(n)) for n in CONTRACT_FILES}
    record |= {name: sha256(Path(out) / name) for name in DERIVED}
    record |= {f"references/{name}": sha256(folder / name) for name in CURATED}
    ext_v4 = folder / "extended_v4.json"
    if ext_v4.is_file():
        record["references/extended_v4.json"] = sha256(ext_v4)
    record["docs/biology/moa.md"] = sha256(MOA_SOURCE)
    return record


def reviewed_inputs(out: Path, folder: Path = DEFAULT_FOLDER) -> bool:
    """True when the stored record equals the facts of this exact stage folder."""
    path = Path(folder) / "reviewed.json"
    if not path.is_file():
        return False
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    actual = expected_record(out, Path(folder))
    return actual is not None and stored == actual


def check_proposed_review(
    out: Path, folder: Path, classes: tuple[str, ...]
) -> tuple[str, pd.DataFrame, pd.DataFrame]:
    """Validate the proposed expert tables against the output ready for review."""

    def read(path: Path) -> pd.DataFrame:
        return pd.read_csv(path, dtype=str, keep_default_na=False)

    decision = read(folder / "decision.csv")
    review = read(folder / "joint_review.csv")
    status = validate_decision(
        read(out / "evidence.csv"),
        decision,
        read(out / "reference_plan.csv"),
        classes=classes,
    )
    validate_joint_review(
        read(out / "joint_summary.csv"),
        read(out / "joint_ranking.csv"),
        review,
        decision,
        classes=classes,
    )
    return status, decision, review


def stamp(
    raw: Path, folder: Path = DEFAULT_FOLDER, config: Path = Path("configs/bonus.toml")
) -> Path:
    """Compute the record from a fresh bonus stage and write ``reviewed.json``.

    This is an explicit act of the reviewer: run it only after reading the new
    tables and updating the three expert files.
    """
    from . import run

    with tempfile.TemporaryDirectory() as temp:
        out = Path(temp) / "stamp" / "bonus"
        run(raw, out, config, folder)
        assessment = json.loads((out / "assessment.json").read_text(encoding="utf-8"))
        if assessment["references"]["status"] != "complete":
            raise ValueError("reference coverage incomplete; nothing to stamp")
        classes = tuple(tomllib.loads(config.read_text(encoding="utf-8"))["classes"])
        check_proposed_review(out, folder, classes)
        record = expected_record(out, folder)
    if record is None:
        raise ValueError("stage lacks tables or expert files; nothing to stamp")
    target = Path(folder) / "reviewed.json"
    target.write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("stamp",))
    parser.add_argument("--raw", type=Path, default=Path("data/raw/bonus-task"))
    parser.add_argument("--references", type=Path, default=DEFAULT_FOLDER)
    args = parser.parse_args()
    print(stamp(args.raw, args.references))
