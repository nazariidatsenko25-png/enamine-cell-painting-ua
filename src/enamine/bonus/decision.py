"""Enamine bonus · decision. Checks the biologist's verdicts; never guesses a class.

``decision.csv`` is written by a person. This module only refuses verdicts the
evidence table cannot carry:

* exactly one row per class and exactly one ``selected``;
* every cited evidence key exists, and every ``ref_id`` in the evidence exists
  in the reference plan;
* a ``rejected`` class cites at least one ``conflict`` row with a written
  contradiction on a measurement whose match is ``exact``, at the decisive EC
  level. A gap in the data (``unmapped``), an approximate match alone, or a
  conflict seen only at a lower level is not a rejection.

The result is ``complete`` when one class is selected and all others are
rejected, otherwise ``incomplete``.
"""

from __future__ import annotations

import pandas as pd

from .read import BonusInputError

DECISION_COLUMNS = ("class_id", "verdict", "evidence_keys", "reason", "confidence")
VERDICTS = ("selected", "rejected", "unresolved")
KEY_SEPARATOR = "+"
LIST_SEPARATOR = "|"
DECISIVE_LEVEL = "EC80"


def _evidence_keys(evidence: pd.DataFrame) -> pd.Series:
    return (
        evidence["class_id"]
        + KEY_SEPARATOR
        + evidence["ec"]
        + KEY_SEPARATOR
        + evidence["feature_id"]
    )


def _check_shape(
    decision: pd.DataFrame, classes: tuple[str, ...], require_selected: bool
) -> None:
    if list(decision.columns) != list(DECISION_COLUMNS):
        raise BonusInputError(f"decision: header {list(decision.columns)}")
    if sorted(decision["class_id"]) != sorted(classes):
        raise BonusInputError(
            f"decision: classes {sorted(decision['class_id'])}, expected {sorted(classes)}"
        )
    unknown = sorted(set(decision["verdict"]) - set(VERDICTS))
    if unknown:
        raise BonusInputError(f"decision: unknown verdict {', '.join(unknown)}")
    selected = int((decision["verdict"] == "selected").sum())
    if selected > 1 or (require_selected and selected != 1):
        raise BonusInputError(f"decision: {selected} selected classes, expected one")
    silent = decision.loc[decision["reason"].str.strip() == "", "class_id"].tolist()
    if silent:
        raise BonusInputError(f"decision: no reason for class {', '.join(silent)}")


def _check_references(evidence: pd.DataFrame, plan: pd.DataFrame) -> None:
    known = set(plan["ref_id"])
    indexed = plan.set_index("ref_id")
    for _, row in evidence.iterrows():
        refs = row["ref_ids"]
        missing = [
            ref for ref in str(refs).split(LIST_SEPARATOR) if ref and ref not in known
        ]
        if missing:
            raise BonusInputError(f"evidence cites unknown ref_id {missing[0]}")
        ids = [ref for ref in str(refs).split(LIST_SEPARATOR) if ref]
        if ids:
            chosen = indexed.loc[ids]
            if not (
                (chosen["class_id"] == row["class_id"])
                & (chosen["feature_id"] == row["feature_id"])
            ).all():
                raise BonusInputError(
                    "evidence cites reference for another class or measurement"
                )
    unmapped = set(plan.loc[plan["match"] == "unmapped", "feature_id"]) - set(
        plan.loc[plan["match"] != "unmapped", "feature_id"]
    )
    forged = evidence[
        evidence["feature_id"].isin(unmapped) & (evidence["relation"] != "unmapped")
    ]
    if not forged.empty:
        row = forged.iloc[0]
        raise BonusInputError(
            f"evidence: unmapped measurement {row['feature_id']} labelled {row['relation']}"
        )


def _check_rejection(
    class_id: str, cited: pd.DataFrame, plan: pd.DataFrame, decisive_level: str
) -> None:
    conflicts = cited[cited["relation"] == "conflict"]
    if conflicts.empty:
        raise BonusInputError(
            f"class {class_id}: rejected without a conflict row; a gap is not a rejection"
        )
    written = conflicts[conflicts["contradiction"].str.strip() != ""]
    if written.empty:
        raise BonusInputError(f"class {class_id}: rejected with an empty contradiction")

    def exact_sources(refs: str) -> bool:
        selected = plan[plan["ref_id"].isin(refs.split(LIST_SEPARATOR))]
        datasets = set(selected["dataset"])
        exact = set(selected.loc[selected["match"] == "exact", "dataset"])
        return bool(datasets) and datasets == exact

    exact = written[written["ref_ids"].map(exact_sources)]
    if exact.empty:
        raise BonusInputError(
            f"class {class_id}: rejection needs a conflict on an exact match"
        )
    if not (exact["ec"] == decisive_level).any():
        raise BonusInputError(
            f"class {class_id}: rejection needs a conflict at {decisive_level}"
        )


def validate_decision(
    evidence: pd.DataFrame,
    decision: pd.DataFrame,
    plan: pd.DataFrame,
    *,
    classes: tuple[str, ...],
    require_selected: bool = True,
    decisive_level: str = DECISIVE_LEVEL,
) -> str:
    """Return ``complete`` or ``incomplete``; raise when a verdict lacks proof."""
    _check_shape(decision, classes, require_selected)
    _check_references(evidence, plan)
    keyed = evidence.assign(key=_evidence_keys(evidence)).set_index("key")
    if keyed.index.has_duplicates:
        raise BonusInputError("duplicate evidence keys")

    for _, row in decision.iterrows():
        keys = [key for key in str(row["evidence_keys"]).split(LIST_SEPARATOR) if key]
        missing = [key for key in keys if key not in keyed.index]
        if missing:
            raise BonusInputError(f"decision cites unknown evidence {missing[0]}")
        foreign = [
            key for key in keys if not key.startswith(row["class_id"] + KEY_SEPARATOR)
        ]
        if foreign:
            raise BonusInputError(
                f"class {row['class_id']} cites evidence of another class: {foreign[0]}"
            )
        if row["verdict"] == "rejected":
            _check_rejection(row["class_id"], keyed.loc[keys], plan, decisive_level)

    for _, row in decision[decision["verdict"] == "selected"].iterrows():
        keys = [key for key in row["evidence_keys"].split(LIST_SEPARATOR) if key]
        support = keyed.loc[keys]
        if not (support["relation"] == "support").any():
            raise BonusInputError(f"class {row['class_id']}: selected without support")

    verdicts = decision["verdict"].tolist()
    done = (
        verdicts.count("selected") == 1
        and verdicts.count("rejected") == len(classes) - 1
    )
    if done:
        for _, row in decision.iterrows():
            keys = row["evidence_keys"].split(LIST_SEPARATOR)
            cited = keyed.loc[keys]
            counted = cited[
                cited["relation"]
                == ("support" if row["verdict"] == "selected" else "conflict")
            ]
            refs = {
                ref
                for value in counted["ref_ids"]
                for ref in value.split(LIST_SEPARATOR)
                if ref
            }
            datasets = set(plan.loc[plan["ref_id"].isin(refs), "dataset"])
            if datasets != {"LINCS", "JUMP"}:
                return "incomplete"
    return "complete" if done else "incomplete"
