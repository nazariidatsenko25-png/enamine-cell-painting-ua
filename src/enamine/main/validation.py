"""B3 · can the four compounds be told apart across EC levels.

Each fold holds out one EC level of all four compounds. The selection and the
normalisation are learned again on the remaining 32 treated and 4 control
wells; the 16 held-out wells only ever reach ``transform``. The ready-made mask
of the warm-up is never passed into a fit, which is why the number of retained
features differs from fold to fold. ``gap`` is a distance, not a probability.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import combinations

import numpy as np
import pandas as pd

from .selection import (
    CONTROL_CONDITION,
    Rules,
    control_mask,
    fit,
    pearson,
    retained_ids,
    transform,
)

LEVELS = ("EC20", "EC50", "EC90")
METHODS = ("count", "full", "no_counts")
CANONICAL_COMPOUNDS = ("Piperine", "Cmpd 1", "Cmpd 2", "Cmpd 3")
SCORE_COLUMNS = ("score_piperine", "score_cmpd1", "score_cmpd2", "score_cmpd3")
SCORE_BY_COMPOUND = dict(zip(CANONICAL_COMPOUNDS, SCORE_COLUMNS, strict=True))
VALIDATION_COLUMNS = (
    "method",
    "heldout_ec",
    "condition_id",
    "truth",
    "predicted",
    "status",
    "reason",
    *SCORE_COLUMNS,
    "gap",
)
TIE_TOLERANCE = 1e-12


@dataclass
class Outcome:
    """Validation table plus the fold record that proves how it was produced."""

    validation: pd.DataFrame
    folds: list[dict] = field(default_factory=list)


def default_rules() -> dict[str, object]:
    return {
        "levels": list(LEVELS),
        "methods": list(METHODS),
        "tie_tolerance": TIE_TOLERANCE,
        "no_counts_excluded": ["f001", "f088"],
        "compounds": list(CANONICAL_COMPOUNDS),
        "count_feature": "f001",
        "ddof": 1,
        "cv_min": 0.001,
        "abs_r_max": 0.95,
    }


def digest(payload: object) -> str:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=float)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compound_order(wells: pd.DataFrame, rules: Mapping[str, object]) -> list[str]:
    """Validate the label set required by the fixed v1 score columns."""
    treated = wells[wells["condition_id"].astype(str) != CONTROL_CONDITION]
    present = set(treated["compound"].astype(str))
    canonical = [str(name) for name in (rules.get("compounds") or CANONICAL_COMPOUNDS)]
    expected = set(CANONICAL_COMPOUNDS)
    if (
        present != expected
        or set(canonical) != expected
        or len(canonical) != len(expected)
    ):
        raise ValueError(
            f"invalid compound labels: data={sorted(present)}, config={canonical}"
        )
    return canonical


def is_constant(vector: np.ndarray, tolerance: float) -> bool:
    """A profile whose whole spread sits inside the tolerance carries no shape.

    Subtracting the control mean and dividing by its SD can leave a vector that
    is constant only up to rounding. Pearson r would then be defined in
    arithmetic but meaningless, so it is reported as undefined instead.
    """
    values = np.asarray(vector, dtype=float)
    if values.size < 2 or not np.all(np.isfinite(values)):
        return True
    return float(values.max() - values.min()) <= tolerance


def _decide(
    scores: dict[str, float], tie_tolerance: float, higher_is_better: bool
) -> tuple[str, float, str]:
    """Pick the winner and the gap to the runner-up, or abstain with a reason."""
    values = [scores[name] for name in scores]
    if not values or any(not np.isfinite(value) for value in values):
        return "", float("nan"), "undefined_score"
    ordered = sorted(
        scores,
        key=lambda name: (-scores[name] if higher_is_better else scores[name], name),
    )
    first, second = ordered[0], ordered[1]
    gap = abs(scores[first] - scores[second])
    if gap <= tie_tolerance:
        return "", gap, f"tie:{first}|{second}"
    return first, gap, ""


def _row(
    method: str,
    level: str,
    condition: str,
    truth: str,
    scores: dict[str, float],
    order: Sequence[str],
    predicted: str,
    gap: float,
    reason: str,
) -> dict[str, object]:
    row: dict[str, object] = {
        "method": method,
        "heldout_ec": level,
        "condition_id": condition,
        "truth": truth,
        "predicted": predicted,
        "status": "abstain"
        if not predicted
        else ("correct" if predicted == truth else "wrong"),
        "reason": reason,
        "gap": gap,
    }
    if set(scores) != set(SCORE_BY_COMPOUND) or set(order) != set(SCORE_BY_COMPOUND):
        raise ValueError("invalid compound labels for score columns")
    for compound, column in SCORE_BY_COMPOUND.items():
        row[column] = scores[compound]
    return row


def _condition_of(block: pd.DataFrame, compound: str, level: str) -> str | None:
    found = block[
        (block["compound"].astype(str) == compound) & (block["ec"].astype(str) == level)
    ]
    if found.empty:
        return None
    return str(found["condition_id"].iloc[0])


def _count_percent(
    wells: pd.DataFrame, feature: str, control_mean: float
) -> dict[str, float]:
    out: dict[str, float] = {}
    for condition, block in wells.groupby("condition_id", sort=True):
        mean = float(block[feature].astype("float64").mean())
        out[str(condition)] = (
            100.0 * mean / control_mean if control_mean != 0 else float("nan")
        )
    return out


def _count_method(
    train: pd.DataFrame,
    test: pd.DataFrame,
    level: str,
    order: Sequence[str],
    rules: Mapping[str, object],
) -> tuple[dict[str, object], list[dict[str, object]]]:
    feature = str(rules.get("count_feature", "f001"))
    tie_tolerance = float(rules.get("tie_tolerance", TIE_TOLERANCE))
    control = train[control_mask(train)]
    control_mean = float(control[feature].astype("float64").mean())
    train_percent = _count_percent(train, feature, control_mean)
    test_percent = _count_percent(test, feature, control_mean)
    other_levels = [name for name in rules.get("levels", LEVELS) if name != level]

    templates: dict[str, float] = {}
    for compound in order:
        values = []
        for other in other_levels:
            condition = _condition_of(train, compound, other)
            if condition is not None:
                values.append(train_percent[condition])
        templates[compound] = float(np.mean(values)) if values else float("nan")

    rows: list[dict[str, object]] = []
    for compound in order:
        condition = _condition_of(test, compound, level)
        if condition is None:
            continue
        value = test_percent[condition]
        scores = {name: abs(value - templates[name]) for name in order}
        predicted, gap, reason = _decide(scores, tie_tolerance, higher_is_better=False)
        rows.append(
            _row(
                "count",
                level,
                condition,
                compound,
                scores,
                order,
                predicted,
                gap,
                reason,
            )
        )
    entry = {
        "method": "count",
        "excluded_ids": [],
        "selected_ids": [feature],
        "fit": {
            "dmso_mean": {feature: control_mean},
            "dmso_sd": {},
            "n_control_wells": len(control),
        },
        "templates": {name: templates[name] for name in order},
    }
    entry["fit_sha256"] = digest(
        {"selected_ids": entry["selected_ids"], "excluded_ids": [], "fit": entry["fit"]}
    )
    entry["template_sha256"] = digest(entry["templates"])
    return entry, rows


def _profile_method(
    method: str,
    train: pd.DataFrame,
    test: pd.DataFrame,
    features: pd.DataFrame,
    level: str,
    order: Sequence[str],
    rules: Mapping[str, object],
) -> tuple[dict[str, object], list[dict[str, object]]]:
    excluded = (
        tuple(str(name) for name in rules.get("no_counts_excluded", ()))
        if method == "no_counts"
        else ()
    )
    tie_tolerance = float(rules.get("tie_tolerance", TIE_TOLERANCE))
    selection = fit(train, features, excluded, rules=Rules.from_config(rules))
    kept = retained_ids(selection)
    entry: dict[str, object] = {
        "method": method,
        "excluded_ids": list(excluded),
        "selected_ids": kept,
        "fit": {
            "dmso_mean": selection.loc[selection["decision"] == "keep"]
            .set_index("feature_id")["dmso_mean"]
            .to_dict(),
            "dmso_sd": selection.loc[selection["decision"] == "keep"]
            .set_index("feature_id")["dmso_sd"]
            .to_dict(),
            "n_control_wells": int(control_mask(train).sum()),
        },
    }
    if not kept:
        entry["templates"] = {}
        entry["fit_sha256"] = digest(
            {"selected_ids": [], "excluded_ids": list(excluded)}
        )
        entry["template_sha256"] = digest({})
        rows = []
        for compound in order:
            condition = _condition_of(test, compound, level)
            if condition is None:
                continue
            scores = dict.fromkeys(order, float("nan"))
            rows.append(
                _row(
                    method,
                    level,
                    condition,
                    compound,
                    scores,
                    order,
                    "",
                    float("nan"),
                    "empty_selection",
                )
            )
        return entry, rows

    train_profiles = _profiles(transform(train, selection), kept)
    test_profiles = _profiles(transform(test, selection), kept)
    other_levels = [name for name in rules.get("levels", LEVELS) if name != level]

    templates: dict[str, np.ndarray] = {}
    for compound in order:
        stack = []
        for other in other_levels:
            condition = _condition_of(train, compound, other)
            if condition is not None and condition in train_profiles.index:
                stack.append(train_profiles.loc[condition].to_numpy(dtype=float))
        templates[compound] = (
            np.mean(np.vstack(stack), axis=0) if stack else np.full(len(kept), np.nan)
        )

    rows: list[dict[str, object]] = []
    for compound in order:
        condition = _condition_of(test, compound, level)
        if condition is None or condition not in test_profiles.index:
            continue
        observed = test_profiles.loc[condition].to_numpy(dtype=float)
        flat = is_constant(observed, tie_tolerance)
        scores = {
            name: float("nan")
            if flat or is_constant(templates[name], tie_tolerance)
            else pearson(observed, templates[name])
            for name in order
        }
        predicted, gap, reason = _decide(scores, tie_tolerance, higher_is_better=True)
        if reason == "undefined_score" and flat:
            reason = "undefined_score:constant_profile"
        rows.append(
            _row(
                method,
                level,
                condition,
                compound,
                scores,
                order,
                predicted,
                gap,
                reason,
            )
        )

    entry["templates"] = {
        name: [float(value) for value in templates[name]] for name in order
    }
    entry["fit_sha256"] = digest(
        {"selected_ids": kept, "excluded_ids": list(excluded), "fit": entry["fit"]}
    )
    entry["template_sha256"] = digest(entry["templates"])
    return entry, rows


def _profiles(z_wells: pd.DataFrame, kept: Sequence[str]) -> pd.DataFrame:
    grouped = z_wells.groupby("condition_id", sort=True)[list(kept)].median()
    grouped.index.name = "condition_id"
    return grouped


def evaluate(
    wells: pd.DataFrame,
    features: pd.DataFrame,
    rules: Mapping[str, object] | None = None,
) -> Outcome:
    """Run every fold and method, returning the table and the fold record."""
    rules = dict(default_rules() | dict(rules or {}))
    levels = [str(name) for name in rules.get("levels", LEVELS)]
    methods = [str(name) for name in rules.get("methods", METHODS)]
    frame = wells.copy()
    frame["ec"] = frame["ec"].fillna("").astype(str).str.upper()
    frame["condition_id"] = frame["condition_id"].astype(str)
    order = compound_order(frame, rules)

    rows: list[dict[str, object]] = []
    folds: list[dict] = []
    for level in levels:
        test = frame[frame["ec"] == level]
        train = frame[frame["ec"] != level]
        if test.empty:
            continue
        fold: dict[str, object] = {
            "heldout_ec": level,
            "train_wells": sorted(train["well"].astype(str)),
            "test_wells": sorted(test["well"].astype(str)),
            "methods": [],
        }
        for method in methods:
            if method == "count":
                entry, produced = _count_method(train, test, level, order, rules)
            else:
                entry, produced = _profile_method(
                    method, train, test, features, level, order, rules
                )
            fold["methods"].append(entry)
            rows.extend(produced)
        folds.append(fold)
    table = pd.DataFrame(rows, columns=list(VALIDATION_COLUMNS))
    table = table.sort_values(
        ["method", "heldout_ec", "condition_id"], ignore_index=True
    )
    return Outcome(validation=table, folds=folds)


def confusion(validation: pd.DataFrame) -> pd.DataFrame:
    """One 4 x 5 matrix per method: four predictions plus the abstain column."""
    truths = [name for name in CANONICAL_COMPOUNDS if name in set(validation["truth"])]
    if not truths:
        truths = sorted(set(validation["truth"].astype(str)))
    rows: list[dict[str, object]] = []
    for method, block in validation.groupby("method", sort=True):
        for truth in truths:
            part = block[block["truth"].astype(str) == truth]
            row: dict[str, object] = {"method": method, "truth": truth}
            for predicted in truths:
                row[predicted] = int((part["predicted"].astype(str) == predicted).sum())
            row["abstain"] = int((part["status"] == "abstain").sum())
            rows.append(row)
    return pd.DataFrame(rows, columns=["method", "truth", *truths, "abstain"])


def coverage(validation: pd.DataFrame) -> list[dict[str, object]]:
    """Correct, wrong, abstained and correct of decided, per method."""
    out: list[dict[str, object]] = []
    for method, block in validation.groupby("method", sort=True):
        correct = int((block["status"] == "correct").sum())
        wrong = int((block["status"] == "wrong").sum())
        abstain = int((block["status"] == "abstain").sum())
        decided = correct + wrong
        out.append(
            {
                "method": str(method),
                "attempts": len(block),
                "correct": correct,
                "wrong": wrong,
                "abstain": abstain,
                "decided": decided,
                "correct_of_decided": correct / decided if decided else None,
            }
        )
    return out


def method_agreement(
    validation: pd.DataFrame, left: str = "count", right: str = "no_counts"
) -> dict[str, int]:
    """Both right, only one right, both wrong, or an abstain, over 12 cases."""
    a = validation[validation["method"] == left].set_index("condition_id")
    b = validation[validation["method"] == right].set_index("condition_id")
    shared = sorted(set(a.index) & set(b.index))
    tally = {
        "both_correct": 0,
        f"only_{left}": 0,
        f"only_{right}": 0,
        "both_wrong": 0,
        "has_abstain": 0,
    }
    for condition in shared:
        left_status = str(a.at[condition, "status"])
        right_status = str(b.at[condition, "status"])
        if "abstain" in (left_status, right_status):
            tally["has_abstain"] += 1
        elif left_status == right_status == "correct":
            tally["both_correct"] += 1
        elif left_status == "correct":
            tally[f"only_{left}"] += 1
        elif right_status == "correct":
            tally[f"only_{right}"] += 1
        else:
            tally["both_wrong"] += 1
    tally["total"] = len(shared)
    return tally


def pairwise_methods(validation: pd.DataFrame) -> list[dict[str, object]]:
    methods = sorted(set(validation["method"].astype(str)))
    return [
        {"left": left, "right": right, **method_agreement(validation, left, right)}
        for left, right in combinations(methods, 2)
    ]
