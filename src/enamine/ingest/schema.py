"""Validate the 4T1 dictionary and physical plate before matching raw rows."""

import json
import re
from pathlib import Path

import pandas as pd

METADATA = {"Row", "Column", "WELL LABEL", "Z", "T", "Plate ID"}
COUNT = "Nuclei Nuclei Count wv1"


def main_schema(contracts: Path) -> tuple[pd.DataFrame, dict[str, str]]:
    features = pd.read_csv(contracts / "main_features.csv").sort_values("priority")
    ids = [f"f{i:03}" for i in range(1, 239)]
    labels = features["source_label"]
    if (
        features["feature_id"].tolist() != ids
        or features["priority"].tolist() != list(range(1, 239))
        or not labels.is_unique
        or labels.isna().any()
        or labels.iloc[0] != COUNT
        or METADATA.intersection(labels)
    ):
        raise ValueError(
            f"Invalid main_features.csv, expected f001 = {COUNT} and 238 distinct labels"
        )

    plate = pd.read_csv(contracts / "main_map.csv", keep_default_na=False)
    conditions = {"B": ("dmso", "DMSO", "")}
    for rows, compound in (
        ("CDE", "Piperine"),
        ("FGH", "Cmpd 1"),
        ("IJO", "Cmpd 2"),
        ("LMN", "Cmpd 3"),
    ):
        for row, ec in zip(rows, ("EC90", "EC50", "EC20"), strict=True):
            condition_id = f"{compound}_{ec}".lower().replace(" ", "")
            conditions[row] = (condition_id, compound, ec)
    expected = {f"{row}0{i}" for row in conditions for i in range(2, 6)}
    if not plate.well.is_unique or set(plate.well) != expected:
        raise ValueError("Invalid main_map.csv coordinates, expected B02–O05 except K")
    if (
        not (plate.row + plate.col.astype(str).str.zfill(2)).equals(plate.well)
        or not (plate.replicate == plate.col - 1).all()
        or any(
            conditions[r.row] != (r.condition_id, r.compound, r.ec)
            for r in plate.itertuples()
        )
    ):
        raise ValueError("Invalid main_map.csv row/column, condition or replicate")
    metadata = (
        plate.drop(columns=["row", "col"]).sort_values("well").reset_index(drop=True)
    )
    schema = json.loads((contracts / "io.json").read_text(encoding="utf-8"))
    if [*metadata.columns, *ids] != schema["csv"]["main/wells.csv"]:
        raise ValueError("4T1 dictionary disagrees with io.json")
    return metadata, dict(zip(labels, ids, strict=True))


def coordinate(record: dict[str, str], line: int) -> str:
    row, col = record["Row"].strip(), record["Column"].strip()
    if not re.fullmatch(r"[A-P]", row) or not re.fullmatch(r"[0-9]{1,2}", col):
        raise ValueError(f"Line {line}: invalid Row or Column")
    well = row + col.zfill(2)
    label = re.fullmatch(r"([A-P])\s*-\s*([0-9]{1,2})", record["WELL LABEL"].strip())
    if not label or label[1] + label[2].zfill(2) != well:
        raise ValueError(f"{well}: WELL LABEL conflicts with Row or Column")
    for field in ("Z", "T"):
        if record[field].strip() != "1":
            raise ValueError(f"{well}: expected {field}=1")
    return well
