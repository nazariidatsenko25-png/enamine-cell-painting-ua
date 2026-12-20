"""Enamine bonus · assessment. What is done, what is known, how sure we are.

One ``bonus/assessment.json`` separates questions that the single word
``incomplete`` used to blur:

* is the profile of X computed (technical readiness);
* are the references available, and how completely;
* was the comparison and the joint analysis run;
* is a reviewed expert statement bound to exactly these inputs;
* which class leads, how sure we are, which class is the main alternative;
* how many classes are *formally* rejected (counted contradictions on an exact
  measurement at EC80, see ``decision.py``) of the four alternatives;
* which limits of evidence apply.

Everything is recomputed from the stage tables and the curated review files, so
``verify`` can refuse an assessment that no longer matches them. A frequency of
a pattern among references is never turned into a probability of a class.
"""

from __future__ import annotations

import hashlib
import json
import re
from fractions import Fraction
from pathlib import Path

import pandas as pd

from ..pack.manifest import sha256
from .joint import (
    METHOD_VERSION,
)
from .read import BonusInputError

ASSESSMENT = "assessment.json"
REVIEW_COLUMNS = ("class_id", "stance", "joint_keys", "reason", "confidence")
STANCES = ("leading", "main_alternative", "disfavoured", "unresolved")
CONFIDENCES = ("low", "moderate", "high")
KEY_SEPARATOR = "|"
MIN_COMPOUNDS_FOR_MODERATE = 3


# ---------------------------------------------------------------- ranking
def _unique_rank(ranking: pd.DataFrame, rank: int) -> str | None:
    """The class holding ``rank`` alone, or ``None`` when empty or tied."""
    rows = ranking[ranking["rank"].astype(int) == rank]
    return str(rows["class_id"].iloc[0]) if len(rows) == 1 else None


def computed_leader(ranking: pd.DataFrame) -> str | None:
    """The unique class with the best joint pattern, or ``None`` on a tie."""
    return _unique_rank(ranking, 1)


def computed_alternative(ranking: pd.DataFrame) -> str | None:
    """The class that alone holds rank 2 (``None`` if tied for first or second)."""
    if ranking.empty or len(ranking[ranking["rank"].astype(int) == 1]) != 1:
        return None
    return _unique_rank(ranking, 2)


# ------------------------------------------------------------ review check
def _share(summary: pd.DataFrame, key: str) -> tuple[int, int]:
    """Numerator and denominator of ``class:dataset:pattern:unit[@cutoff]``."""
    base, _, cutoff = key.partition("@")
    parts = base.split(":")
    if len(parts) != 4:
        raise BonusInputError(f"joint review: malformed key {key!r}")
    class_id, dataset, pattern, unit = parts
    rows = summary[
        (summary["edge_rule"] == "applied")
        & (summary["scope"] == "class")
        & (summary["class_id"] == class_id)
        & (summary["dataset"] == dataset)
        & (summary["pattern"] == pattern)
        & (summary["unit"] == unit)
        & (summary["cutoff"] == cutoff)
    ]
    if len(rows) != 1:
        raise BonusInputError(f"joint review cites unknown row {key!r}")
    return int(rows["passed"].iloc[0]), int(rows["total"].iloc[0])


FRACTION = re.compile(r"\d+\s*[/⁄∕]\s*\d+")


def validate_reason(reason: str) -> None:
    """Counted shares must come from joint_keys, which identify exact rows."""
    match = FRACTION.search(reason)
    if match:
        raise BonusInputError(
            f"joint review quotes {match.group(0)} in free text; "
            "cite an exact joint_summary row in joint_keys"
        )


def validate_joint_review(
    summary: pd.DataFrame,
    ranking: pd.DataFrame,
    review: pd.DataFrame,
    decision: pd.DataFrame | None,
    *,
    classes: tuple[str, ...],
) -> dict[str, object]:
    """Refuse an expert statement that the current computation does not carry.

    Returns the parsed facts (leading class, alternative, disfavoured list).
    """
    if list(review.columns) != list(REVIEW_COLUMNS):
        raise BonusInputError(f"joint review: header {list(review.columns)}")
    if sorted(review["class_id"]) != sorted(classes):
        raise BonusInputError("joint review: one row per class is required")
    if not set(review["stance"]) <= set(STANCES):
        raise BonusInputError("joint review: unknown stance")
    if not set(review["confidence"]) <= set(CONFIDENCES):
        raise BonusInputError("joint review: unknown confidence")
    if (review["reason"].str.strip() == "").any():
        raise BonusInputError("joint review: a class has no written reason")
    leading = review[review["stance"] == "leading"]
    alternatives = review[review["stance"] == "main_alternative"]
    if len(leading) != 1 or len(alternatives) > 1:
        raise BonusInputError(
            "joint review: one leading class, at most one alternative"
        )
    leader = str(leading["class_id"].iloc[0])

    computed = computed_leader(ranking)
    if computed != leader:
        raise BonusInputError(
            f"joint review names {leader} but the current computation leads with "
            f"{computed or 'no unique class'}"
        )
    if len(alternatives):
        alternative = str(alternatives["class_id"].iloc[0])
        if computed_alternative(ranking) != alternative:
            raise BonusInputError(
                f"joint review names {alternative} as the main alternative but the "
                f"current computation ranks {computed_alternative(ranking) or 'no unique class'} second"
            )
    for _, row in review.iterrows():
        validate_reason(row["reason"])
        keys = [k for k in str(row["joint_keys"]).split(KEY_SEPARATOR) if k]
        if row["stance"] != "unresolved" and not keys:
            raise BonusInputError(
                f"joint review: class {row['class_id']} cites nothing"
            )
        for key in keys:
            if not key.startswith(f"{row['class_id']}:"):
                raise BonusInputError(
                    f"joint review: class {row['class_id']} cites another class: {key}"
                )
            _share(summary, key)
        if row["stance"] == "disfavoured":
            worse = False
            for key in keys:
                passed, total = _share(summary, key)
                lead = _share(summary, leader + key[1:])
                if total and lead[1] and Fraction(passed, total) < Fraction(*lead):
                    worse = True
            if not worse:
                raise BonusInputError(
                    f"joint review: class {row['class_id']} is disfavoured without "
                    "a cited share below the leading class"
                )
    lead_keys = [
        k for k in str(leading["joint_keys"].iloc[0]).split(KEY_SEPARATOR) if k
    ]
    compound_counts = [
        _share(summary, k)[1]
        for k in lead_keys
        if k.split(":")[3].startswith("compound")
    ]
    if (
        leading["confidence"].iloc[0] != "low"
        and compound_counts
        and min(compound_counts) < MIN_COMPOUNDS_FOR_MODERATE
    ):
        raise BonusInputError(
            "joint review: confidence above low with fewer than "
            f"{MIN_COMPOUNDS_FOR_MODERATE} reference compounds in a source"
        )
    if decision is not None and not decision.empty:
        selected = decision.loc[decision["verdict"] == "selected", "class_id"].tolist()
        if selected != [leader]:
            raise BonusInputError(
                "joint review and decision.csv name different leading classes"
            )
    return {
        "leading": leader,
        "confidence": str(leading["confidence"].iloc[0]),
        "main_alternative": str(alternatives["class_id"].iloc[0])
        if len(alternatives)
        else None,
        "disfavoured": sorted(
            review.loc[review["stance"] == "disfavoured", "class_id"]
        ),
    }


# ----------------------------------------------------------------- assess
def _read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _count_regime(
    observations: pd.DataFrame, counts: pd.DataFrame
) -> dict[str, object]:
    """Cell number kept in the references against the number kept in X."""
    kept = observations[observations["edge_ok"].astype(int) == 1]
    retained_by_class: dict[str, object] = {}
    for class_id, group in kept.groupby("class_id"):
        per_source = {}
        for dataset, part in group.groupby("dataset"):
            retained = 100 + pd.to_numeric(part["pct_x001"], errors="coerce").dropna()
            if len(retained):
                per_source[str(dataset)] = [
                    round(float(retained.min()), 1),
                    round(float(retained.max()), 1),
                ]
        retained_by_class[str(class_id)] = per_source
    row = counts[counts["condition_id"] == "x_ec80"]
    return {
        "references_retained_pct": retained_by_class,
        "x_nuclei_pct_dmso_ec80": round(float(row["nuclei_pct_dmso"].iloc[0]), 1)
        if len(row)
        else None,
    }


def _discrimination(table: pd.DataFrame) -> dict[str, object]:
    """Leave-one-compound-out result against the majority-class baseline."""
    known = table[table["unit"] == "compound"]
    counts = known["class_id"].value_counts()
    x_row = table[table["unit"] == "x_ec80"]
    return {
        "correct": int(known["correct"].astype(int).sum()),
        "of": len(known),
        "majority_class_share": round(float(counts.max() / len(known)), 3)
        if len(known)
        else None,
        "x_nearest_centroid": str(x_row["predicted"].iloc[0]) if len(x_row) else None,
    }


REFERENCE_COVERAGE = "coverage.json"
OBSERVATION_IDENTIFIERS = (
    "dataset", "slice", "plate_id", "well", "class_id", "subgroup",
    "ref_compound", "dose", "edge_ok", "n_control",
)  # fmt: skip
OBSERVATION_MEASUREMENTS = (
    "pct_x001", "pct_x002", "pct_x003", "pct_x004", "pct_x006",
    "z_x002", "z_x003", "above_x002", "below_x003", "above_x006",
)  # fmt: skip
SIGN_COVERAGE_FIELDS = (
    "ref_id", "plate_id", "n_treated", "n_control", "source_sha256", "review_status",
)  # fmt: skip


def cache_hashes(references: Path) -> dict[str, str]:
    return {
        path.relative_to(references).as_posix(): sha256(path)
        for path in sorted((references / "cache").glob("*/*.csv"))
    }


def _coverage_digest(
    table: pd.DataFrame, keys: tuple[str, ...], measurements: tuple[str, ...] = ()
) -> str:
    rows = table[list(keys)].copy()
    for name in measurements:
        rows[name] = table[name].ne("").astype(int)
    payload = json.dumps(
        sorted(rows.itertuples(index=False, name=None)),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _reference_state(
    out: Path,
    references: Path,
    have: set[str],
    *,
    reference_inputs: dict[str, str] | None = None,
) -> dict[str, object]:
    joint_ready = "joint_observations.csv" in have
    signs = (
        _read(out / "reference_signs.csv") if "reference_signs.csv" in have else None
    )
    computed = (
        int((signs["review_status"] == "computed").sum()) if signs is not None else 0
    )
    state: dict[str, object] = {
        "status": "partial" if computed else "absent",
        "computed_signs": computed,
        "compounds": 0,
        "observations": 0,
        "sources": [],
        "edge_excluded_compounds": [],
    }
    if not joint_ready:
        return state
    everything = _read(out / "joint_observations.csv")
    used = everything[everything["edge_ok"].astype(int) == 1]
    state.update(
        compounds=int(used["ref_compound"].nunique()),
        observations=len(used),
        sources=sorted(set(used["dataset"])),
        edge_excluded_compounds=sorted(
            set(everything["ref_compound"]) - set(used["ref_compound"])
        ),
    )
    if not computed or everything.empty:
        return state
    baseline_path = references / REFERENCE_COVERAGE
    if not baseline_path.is_file():
        return state
    if reference_inputs is None:
        manifest = out / "manifest.json"
        reference_inputs = (
            json.loads(manifest.read_text(encoding="utf-8")).get("reference_inputs", {})
            if manifest.is_file()
            else cache_hashes(references)
        )
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    inputs = {k: v for k, v in reference_inputs.items() if k.startswith("cache/")}
    observed = {
        "joint_observations.csv": _coverage_digest(
            everything, OBSERVATION_IDENTIFIERS, OBSERVATION_MEASUREMENTS
        ),
        "reference_signs.csv": _coverage_digest(signs, SIGN_COVERAGE_FIELDS),
    }
    if inputs == baseline["cache"] and observed == baseline["coverage_sha256"]:
        state["status"] = "complete"
    return state


def assess(
    out: Path,
    references: Path,
    *,
    classes: tuple[str, ...],
    reference_inputs: dict[str, str] | None = None,
) -> dict:
    """Return the assessment of one bonus stage folder (a pure function of files)."""
    out, references = Path(out), Path(references)
    have = {p.name for p in out.iterdir() if p.is_file()}
    joint_files = {
        "joint_observations.csv", "joint_compounds.csv", "joint_summary.csv",
        "joint_sensitivity.csv", "joint_ranking.csv", "joint_magnitude.csv", "joint_discrimination.csv",
    }  # fmt: skip
    joint_ready = joint_files <= have
    coverage = _reference_state(
        out, references, have, reference_inputs=reference_inputs
    )
    comparison_done = "evidence.csv" in have and coverage["computed_signs"] > 0
    result: dict[str, object] = {
        "method_version": METHOD_VERSION,
        "profile": {"status": "complete" if "x_profiles.csv" in have else "absent"},
        "references": coverage,
        "comparison": "done" if comparison_done else "absent",
        "joint_analysis": "complete" if joint_ready else "absent",
        "expert_review": {"status": "absent"},
        "leading_hypothesis": None,
        "confidence": None,
        "main_alternative": None,
        "formally_rejected": 0,
        "of": len(classes) - 1,
        "disfavoured": [],
        "limitations": [],
    }
    if joint_ready and "x_counts.csv" in have:
        result["count_regime"] = _count_regime(
            _read(out / "joint_observations.csv"), _read(out / "x_counts.csv")
        )
    if joint_ready:
        result["discrimination"] = _discrimination(
            _read(out / "joint_discrimination.csv")
        )
    reviewed = joint_ready and coverage["status"] == "complete"
    if reviewed and "decision.csv" in have:
        decision = _read(out / "decision.csv")
        result["formally_rejected"] = int((decision["verdict"] == "rejected").sum())
    if reviewed and "joint_decision.csv" in have:
        facts = validate_joint_review(
            _read(out / "joint_summary.csv"),
            _read(out / "joint_ranking.csv"),
            _read(out / "joint_decision.csv"),
            _read(out / "decision.csv") if "decision.csv" in have else None,
            classes=classes,
        )
        result["expert_review"] = {"status": "verified"}
        result["leading_hypothesis"] = facts["leading"]
        result["confidence"] = facts["confidence"]
        result["main_alternative"] = facts["main_alternative"]
        result["disfavoured"] = facts["disfavoured"]
    elif joint_ready:
        result["expert_review"] = {"status": "withheld"}
    result["limitations"] = _limitations(result)
    return result


def _limitations(result: dict) -> list[str]:
    notes = []
    if result.get("count_regime"):
        notes.append("cell_count_regime")
    if result["references"]["status"] != "complete":
        notes.append("references_incomplete")
    if result["formally_rejected"] != result["of"]:
        notes.append("alternatives_not_formally_rejected")
    disc = result.get("discrimination")
    if (
        disc
        and disc["of"]
        and disc["correct"] / disc["of"] <= disc["majority_class_share"]
    ):
        notes.append("signs_do_not_identify_classes")
    if result["leading_hypothesis"] is not None:
        notes += [
            "few_reference_compounds",
            "dependent_observations",
            "cell_line_and_segmentation_differ",
        ]
    return notes


def write_assessment(
    out: Path,
    references: Path,
    *,
    classes: tuple[str, ...],
    reference_inputs: dict[str, str],
) -> dict:
    result = assess(out, references, classes=classes, reference_inputs=reference_inputs)
    (Path(out) / ASSESSMENT).write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return result
