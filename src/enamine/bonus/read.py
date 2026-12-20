"""Enamine bonus · read. Import of the X experiment, limited to H14–L17.

The organizer CSV holds 85 wells of one plate. Only the 20 wells listed in
``contracts/bonus_map.csv`` belong to the X experiment. They are selected by
coordinate before any control statistic exists, so the other 65 wells cannot
influence a mean, a median or an SD.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

import pandas as pd

META_COLUMNS = ("Row", "Column", "WELL LABEL", "Z", "T", "Plate ID")
WELL_COLUMNS = ("well", "condition_id", "compound", "ec", "replicate")
MAP_FILE = "bonus_map.csv"
FEATURES_FILE = "bonus_features.csv"
EXPECTED_PLANE = "1"


class BonusInputError(ValueError):
    """The bonus CSV or its contracts cannot be used as they are."""


def _read_table(path: Path) -> tuple[list[str], list[list[str]]]:
    if not path.is_file():
        raise BonusInputError(f"Missing file: {path}")
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        raise BonusInputError(f"Cannot read {path}: {error}") from error
    if not rows:
        raise BonusInputError(f"Empty file: {path}")
    return rows[0], rows[1:]


def _read_dicts(path: Path, required: tuple[str, ...]) -> list[dict[str, str]]:
    header, rows = _read_table(path)
    missing = [name for name in required if name not in header]
    if missing:
        raise BonusInputError(f"{path} lacks columns: {', '.join(missing)}")
    return [dict(zip(header, row, strict=True)) for row in rows]


def _check_header(header: list[str], labels: list[str]) -> None:
    repeated = sorted({name for name in header if header.count(name) > 1})
    if repeated:
        raise BonusInputError(f"Duplicate columns in header: {', '.join(repeated)}")
    missing = [name for name in (*META_COLUMNS, *labels) if name not in header]
    if missing:
        raise BonusInputError(f"Missing columns in header: {', '.join(missing)}")
    unknown = [name for name in header if name not in (*META_COLUMNS, *labels)]
    if unknown:
        raise BonusInputError(f"Unknown columns in header: {', '.join(unknown)}")


def _well_id(row: dict[str, str], line: int) -> str:
    letter = row["Row"].strip()
    try:
        column = int(row["Column"])
    except ValueError as error:
        raise BonusInputError(f"Line {line}: bad Column {row['Column']!r}") from error
    if len(letter) != 1 or not letter.isalpha() or column < 1:
        raise BonusInputError(f"Line {line}: bad coordinate {letter!r}, {column}")
    return f"{letter.upper()}{column:02d}"


def _index_by_well(
    header: list[str], rows: list[list[str]]
) -> dict[str, dict[str, str]]:
    by_well: dict[str, dict[str, str]] = {}
    for line, values in enumerate(rows, start=2):
        if len(values) != len(header):
            raise BonusInputError(
                f"Line {line}: {len(values)} fields, expected {len(header)}"
            )
        row = dict(zip(header, values, strict=True))
        well = _well_id(row, line)
        if well in by_well:
            raise BonusInputError(f"Duplicate well {well} at line {line}")
        by_well[well] = row
    return by_well


def _check_scope_row(well: str, row: dict[str, str]) -> None:
    label = f"{row['Row'].strip().upper()} - {int(row['Column'])}"
    if row["WELL LABEL"].strip() != label:
        raise BonusInputError(
            f"Well {well}: label {row['WELL LABEL']!r} disagrees with coordinates"
        )
    for plane in ("Z", "T"):
        if row[plane].strip() != EXPECTED_PLANE:
            raise BonusInputError(f"Well {well}: {plane}={row[plane]!r}, expected 1")


def _number(well: str, label: str, text: str, is_count: bool) -> float:
    try:
        value = float(text)
    except ValueError as error:
        raise BonusInputError(
            f"Well {well}: {label} is not numeric: {text!r}"
        ) from error
    if not math.isfinite(value):
        raise BonusInputError(f"Well {well}: {label} is not finite: {text!r}")
    if is_count and value < 0:
        raise BonusInputError(f"Well {well}: {label} is negative: {text!r}")
    return value


def read_bonus(path: Path, contracts: Path) -> pd.DataFrame:
    """Return the 20 × 19 matrix of the X experiment with its well labels.

    Columns follow ``bonus/wells.csv`` in ``contracts/io.json``. Rows follow
    the order of ``contracts/bonus_map.csv``. Raises ``BonusInputError``
    instead of dropping wells or filling gaps.
    """
    mapping = _read_dicts(Path(contracts) / MAP_FILE, WELL_COLUMNS)
    features = _read_dicts(
        Path(contracts) / FEATURES_FILE,
        ("feature_id", "source_label", "is_direct_count"),
    )
    labels = [feature["source_label"] for feature in features]
    if len(features) != 19 or {feature["feature_id"] for feature in features} != {
        f"x{i:03d}" for i in range(1, 20)
    }:
        raise BonusInputError("expected 19 distinct measurements")
    expected = {}
    control_rep = 0
    for row in "HIJKL":
        for col in range(14, 18):
            well = f"{row}{col}"
            if row in "IJK" and col != 14:
                ec = {15: "EC80", 16: "EC50", 17: "EC20"}[col]
                expected[well] = (f"x_{ec.lower()}", "X", ec, str("IJK".index(row) + 1))
            else:
                control_rep += 1
                expected[well] = ("dmso", "DMSO", "", str(control_rep))
    actual = {
        entry["well"]: tuple(entry[key] for key in WELL_COLUMNS[1:])
        for entry in mapping
    }
    if len(mapping) != 20 or actual != expected:
        raise BonusInputError("scope map disagrees with H14–L17 assignment")

    header, rows = _read_table(Path(path))
    _check_header(header, labels)
    by_well = _index_by_well(header, rows)

    absent = [entry["well"] for entry in mapping if entry["well"] not in by_well]
    if absent:
        raise BonusInputError(f"Wells missing from the scope: {', '.join(absent)}")

    if len(rows) != 85:
        raise BonusInputError(f"expected 85 raw wells, got {len(rows)}")

    plates = {by_well[entry["well"]]["Plate ID"].strip() for entry in mapping}
    if len(plates) != 1:
        raise BonusInputError(f"Scope spans several plates: {sorted(plates)}")

    records = []
    for entry in mapping:
        well = entry["well"]
        row = by_well[well]
        _check_scope_row(well, row)
        values = {
            feature["feature_id"]: _number(
                well,
                feature["source_label"],
                row[feature["source_label"]],
                feature["is_direct_count"] == "1",
            )
            for feature in features
        }
        records.append(
            {
                "well": well,
                "condition_id": entry["condition_id"],
                "compound": entry["compound"],
                "ec": entry["ec"],
                "replicate": int(entry["replicate"]),
                **values,
            }
        )

    columns = [*WELL_COLUMNS, *(feature["feature_id"] for feature in features)]
    wells = pd.DataFrame.from_records(records, columns=columns)
    feature_ids = columns[len(WELL_COLUMNS) :]
    return wells.astype({name: "float64" for name in feature_ids})
