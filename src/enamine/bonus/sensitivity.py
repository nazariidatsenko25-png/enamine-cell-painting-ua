"""Exploratory one-factor changes to the comparison (never the release rule)."""

from __future__ import annotations

import argparse
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from . import _source
from .compare import (
    OPPOSITE,
    compare_references,
    control_range,
    reference_signs,
)
from .profile import count_summary, feature_columns, summarize
from .read import read_bonus
from .references import load_reference_plan


def strict_relation(x_sign: str, subgroup_signs: list[str]) -> str:
    known = set(subgroup_signs) - {"none"}
    if not known:
        return "none"
    if known == {x_sign} and x_sign in OPPOSITE:
        return "support"
    if x_sign in OPPOSITE and known == {OPPOSITE[x_sign]}:
        return "conflict"
    return "mixed"


def run_sensitivity(raw: Path, references: Path) -> pd.DataFrame:
    source, synthetic = _source(raw)
    if synthetic:
        raise ValueError("sensitivity requires the real X input")
    wells = read_bonus(source, Path("contracts"))
    profiles = summarize(wells)
    counts = count_summary(wells)
    plan = load_reference_plan(references)
    compounds = pd.read_csv(
        references / "compounds.csv", dtype=str, keep_default_na=False
    )
    arguments = {
        "counts": counts,
        "compounds": compounds,
        "classes": ("A", "B", "C", "D", "E"),
        "control_range": control_range(wells, tuple(feature_columns(wells))),
    }
    cache = references / "cache"
    baseline = reference_signs(plan, cache)
    with patch("enamine.bonus.compare._controlled", lambda treated, control: treated):
        all_wells = reference_signs(plan, cache)
    tables = {
        "baseline": compare_references(plan, baseline, profiles, **arguments),
        "no_edge_rule": compare_references(plan, all_wells, profiles, **arguments),
    }
    with patch("enamine.bonus.compare._relation", strict_relation):
        tables["strict_subgroups"] = compare_references(
            plan, baseline, profiles, **arguments
        )
    rows = []
    for scenario, evidence in tables.items():
        for class_id, group in evidence.groupby("class_id"):
            relations = group["relation"].value_counts()
            rows.append(
                {
                    "scenario": scenario,
                    "class_id": class_id,
                    **{
                        key: int(relations.get(key, 0))
                        for key in ("support", "conflict", "mixed", "unmapped")
                    },
                }
            )
    return pd.DataFrame(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("data/raw/bonus-task"))
    parser.add_argument("--references", type=Path, default=Path("references"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with args.out.open("x") as stream:
        run_sensitivity(args.raw, args.references).to_csv(stream, index=False)
