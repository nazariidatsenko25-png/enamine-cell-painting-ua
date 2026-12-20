"""Read unfiltered 4T1 wells, preserving the contract order and input provenance."""

import csv
import hashlib
import io
import math
from collections import Counter
from pathlib import Path

import pandas as pd

from .schema import COUNT, METADATA, coordinate, main_schema


def _value(raw: str, label: str, well: str) -> float:
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{well}: invalid number in {label}") from None
    if not math.isfinite(value) or (label == COUNT and value < 0):
        raise ValueError(f"{well}: invalid measurement in {label}")
    return value


def read_main(path: Path, contracts: Path) -> pd.DataFrame:
    plate, features = main_schema(contracts)
    data = path.read_bytes()
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader, [])
    duplicates = [name for name, n in Counter(header).items() if n > 1]
    if duplicates:
        raise ValueError(f"Duplicate CSV headers: {duplicates}")
    expected = METADATA.union(features)
    if expected != set(header):
        raise ValueError(
            f"Missing {sorted(expected - set(header))}, unexpected {sorted(set(header) - expected)}"
        )

    values = {}
    plate_ids = set()
    for fields in reader:
        if len(fields) != len(header):
            raise ValueError(f"Line {reader.line_num}: expected {len(header)} fields")
        record = dict(zip(header, fields, strict=True))
        well = coordinate(record, reader.line_num)
        if well in values:
            raise ValueError(f"Duplicate well: {well}")
        plate_id = record["Plate ID"].strip()
        plate_ids.add(plate_id)
        if not plate_id or len(plate_ids) != 1:
            raise ValueError(f"{well}: missing or inconsistent Plate ID")
        values[well] = [_value(record[label], label, well) for label in features]

    missing, extra = set(plate.well) - values.keys(), values.keys() - set(plate.well)
    if missing or extra:
        raise ValueError(
            f"Missing wells {sorted(missing)}, unexpected wells {sorted(extra)}"
        )
    measurements = pd.DataFrame(
        [values[well] for well in plate.well],
        columns=list(features.values()),
        dtype="float64",
    )
    wells = pd.concat([plate, measurements], axis=1)
    wells.attrs.update(
        synthetic=plate_ids == {"SYNTHETIC_ONLY"},
        input_sha256=hashlib.sha256(data).hexdigest(),
        contracts=str(contracts),
    )
    return wells
