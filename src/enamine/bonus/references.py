"""Enamine bonus · references. The external comparison plan, fixed before X is read.

Two curated tables in ``references/`` hold the decisions:

* ``compounds.csv`` lists every chosen reference compound with its dataset,
  slice, annotation and all doses available in that slice.
* ``measurements.csv`` says, per dataset and X measurement, which reference
  column is comparable (``exact``, ``approximate``) or why none is (``unmapped``).

``build_plan`` expands them into the contract tables ``plan.csv`` and
``feature_map.csv``: one ``ref_id`` per dataset × compound × dose × measurement.
``load_reference_plan`` joins the two one to one and refuses anything ambiguous.

Rebuild the contract tables after editing the curated ones:
    uv run --locked python -m enamine.bonus.references
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from .read import BonusInputError

LOG = logging.getLogger(__name__)

MATCHES = ("exact", "approximate", "unmapped")
PLAN_COLUMNS = (
    "ref_id", "dataset", "version", "url", "ref_compound", "annotation_url",
    "class_id", "cell_line", "dose", "timepoint",
)  # fmt: skip
MAP_COLUMNS = ("ref_id", "feature_id", "ref_feature", "match", "reason")
COMPOUND_COLUMNS = (
    "dataset", "class_id", "subgroup", "ref_compound", "compound_id",
    "moa_annotation", "annotation_url", "cell_line", "timepoint", "slice",
    "doses", "url", "version", "note",
)  # fmt: skip
MEASUREMENT_COLUMNS = ("dataset", "feature_id", "ref_feature", "match", "reason")
DOSE_SEPARATOR = "|"
DEFAULT_FOLDER = Path("references")


def _read(path: Path, columns: tuple[str, ...]) -> pd.DataFrame:
    if not path.is_file():
        raise BonusInputError(f"Missing file: {path}")
    try:
        table = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")
    except (OSError, UnicodeDecodeError, pd.errors.ParserError) as error:
        raise BonusInputError(f"Cannot read {path}: {error}") from error
    if list(table.columns) != list(columns):
        raise BonusInputError(
            f"{path}: header {list(table.columns)}, expected {list(columns)}"
        )
    return table


def _slug(text: str) -> str:
    return "".join(char.lower() if char.isalnum() else "-" for char in text).strip("-")


def _unique(table: pd.DataFrame, name: str) -> None:
    repeated = table.loc[table["ref_id"].duplicated(), "ref_id"].tolist()
    if repeated:
        raise BonusInputError(f"{name}: duplicate ref_id {', '.join(repeated[:5])}")


def build_plan(folder: Path = DEFAULT_FOLDER) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Expand the curated tables into ``plan.csv`` and ``feature_map.csv`` rows."""
    compounds = _read(Path(folder) / "compounds.csv", COMPOUND_COLUMNS)
    measurements = _read(Path(folder) / "measurements.csv", MEASUREMENT_COLUMNS)
    plan_rows: list[dict[str, str]] = []
    map_rows: list[dict[str, str]] = []

    for dataset, group in measurements.groupby("dataset", sort=False):
        chosen = compounds[compounds["dataset"] == dataset]
        for _, measure in group.iterrows():
            if measure["match"] == "unmapped":
                ref_id = f"{dataset.lower()}.unmapped.{measure['feature_id']}"
                plan_rows.append(
                    dict.fromkeys(PLAN_COLUMNS, "")
                    | {"ref_id": ref_id, "dataset": dataset}
                )
                map_rows.append({"ref_id": ref_id, **measure[list(MAP_COLUMNS[1:])]})
                continue
            for _, compound in chosen.iterrows():
                for dose in compound["doses"].split(DOSE_SEPARATOR):
                    ref_id = ".".join(
                        (dataset.lower(), _slug(compound["ref_compound"]), dose,
                         measure["feature_id"])
                    )  # fmt: skip
                    plan_rows.append(
                        {
                            "ref_id": ref_id,
                            "dataset": dataset,
                            "version": f"{compound['version']}; {compound['slice']}",
                            "url": compound["url"],
                            "ref_compound": compound["ref_compound"],
                            "annotation_url": compound["annotation_url"],
                            "class_id": compound["class_id"],
                            "cell_line": compound["cell_line"],
                            "dose": dose,
                            "timepoint": compound["timepoint"],
                        }
                    )
                    map_rows.append(
                        {"ref_id": ref_id, **measure[list(MAP_COLUMNS[1:])]}
                    )

    plan = pd.DataFrame.from_records(plan_rows, columns=list(PLAN_COLUMNS))
    mapping = pd.DataFrame.from_records(map_rows, columns=list(MAP_COLUMNS))
    _unique(plan, "plan")
    return plan, mapping


def load_reference_plan(folder: Path = DEFAULT_FOLDER) -> pd.DataFrame:
    """Return ``bonus/reference_plan.csv``: plan and feature map joined one to one."""
    plan = _read(Path(folder) / "plan.csv", PLAN_COLUMNS)
    mapping = _read(Path(folder) / "feature_map.csv", MAP_COLUMNS)
    _unique(plan, "plan.csv")
    _unique(mapping, "feature_map.csv")

    difference = sorted(set(plan["ref_id"]) ^ set(mapping["ref_id"]))
    if difference:
        raise BonusInputError(
            f"ref_id present in only one table: {', '.join(difference[:5])}"
        )
    unknown = sorted(set(mapping["match"]) - set(MATCHES))
    if unknown:
        raise BonusInputError(f"Unknown match value: {', '.join(unknown)}")
    silent = mapping[(mapping["match"] != "exact") & (mapping["reason"] == "")]
    if not silent.empty:
        raise BonusInputError(
            f"Missing reason for: {', '.join(silent['ref_id'].tolist()[:5])}"
        )
    return plan.merge(mapping, on="ref_id", how="inner", validate="one_to_one")


def write_plan(folder: Path = DEFAULT_FOLDER) -> tuple[Path, Path]:
    plan, mapping = build_plan(folder)
    plan_path = Path(folder) / "plan.csv"
    map_path = Path(folder) / "feature_map.csv"
    plan.to_csv(plan_path, index=False, encoding="utf-8", lineterminator="\n")
    mapping.to_csv(map_path, index=False, encoding="utf-8", lineterminator="\n")
    return plan_path, map_path


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for written in write_plan():
        LOG.info("written %s", written)
