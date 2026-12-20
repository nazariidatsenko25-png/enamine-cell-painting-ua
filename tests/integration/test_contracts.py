import csv
import json
from pathlib import Path

import pytest


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.mark.parametrize("name,n,m", [("main", 52, 238), ("bonus", 20, 19)])
def test_handoff(name, n, m):
    root = Path("contracts")
    schema = json.loads((root / "io.json").read_text())["csv"]
    features = read(root / f"{name}_features.csv")
    mapping = read(root / f"{name}_map.csv")
    path = Path("tests/fixtures/synthetic") / name
    source = read(path / "input.csv")
    wells = read(path / "wells.csv")
    assert len(schema) == 30
    assert len(features) == m
    assert len(mapping) == len(wells) == n
    assert list(wells[0]) == schema[f"{name}/wells.csv"]
    raw = {row["Row"] + row["Column"].zfill(2): row for row in source}
    assert len(raw) == len(source) == (52 if name == "main" else 85)
    by_id = {row["well"]: row for row in mapping}
    assert len(by_id) == n
    assert set(by_id) == {row["well"] for row in wells}
    for row in wells:
        key = row["well"]
        assert raw[key]["Plate ID"] == "SYNTHETIC_ONLY"
        assert all(row[k] == by_id[key][k] for k in list(row)[:5])
        for f in features:
            assert row[f["feature_id"]] == raw[key][f["source_label"]]
    if name == "main":
        assert all(by_id[f"O0{i}"]["condition_id"] == "cmpd2_ec20" for i in range(2, 6))
        assert not any(k.startswith("K") for k in by_id)
    else:
        assert set(by_id) == {f"{r}{i}" for r in "HIJKL" for i in range(14, 18)}
        assert sum(row["condition_id"] == "dmso" for row in wells) == 11
