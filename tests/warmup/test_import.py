import csv
import hashlib
from pathlib import Path

import pandas as pd
import pytest

from enamine.ingest.read import read_main

FIXTURE = Path("tests/fixtures/synthetic/main")
CONTRACTS = Path("contracts")
COUNT = "Nuclei Nuclei Count wv1"


@pytest.fixture
def rows():
    with (FIXTURE / "input.csv").open(newline="", encoding="utf-8") as stream:
        return list(csv.reader(stream))


def write_input(tmp_path, rows):
    path = tmp_path / "plate.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        csv.writer(stream).writerows(rows)
    return path


def test_exact_import_and_permutations(rows, tmp_path):
    expected = pd.read_csv(
        FIXTURE / "wells.csv",
        keep_default_na=False,
        converters={f"f{i:03}": float for i in range(1, 239)},
    )
    assert expected.shape == (52, 243)
    assert expected.well.is_unique
    assert expected.groupby("condition_id").size().tolist() == [4] * 13
    reordered = [row[::-1] for row in [rows[0], *rows[:0:-1]]]
    for path in [FIXTURE / "input.csv", write_input(tmp_path, reordered)]:
        actual = read_main(path, CONTRACTS)
        pd.testing.assert_frame_equal(actual, expected, check_exact=True)
        assert actual.attrs["synthetic"] is True
        assert (
            actual.attrs["input_sha256"]
            == hashlib.sha256(path.read_bytes()).hexdigest()
        )


def test_low_counts_are_data(rows, tmp_path):
    rows[1][rows[0].index(COUNT)] = "1"
    wells = read_main(write_input(tmp_path, rows), CONTRACTS)
    assert wells.set_index("well").loc["B02", "f001"] == 1


@pytest.mark.parametrize(
    "case,match",
    [
        ("wrong_row", "K02"),
        ("missing", "B02"),
        ("duplicate", "B02"),
        ("renamed", COUNT),
        ("duplicate_header", COUNT),
        ("truncated", "244"),
        ("extra_cell", "244"),
    ],
)
def test_bad_plate(rows, tmp_path, case, match):
    if case == "wrong_row":
        row = next(row for row in rows if row[:2] == ["O", "2"])
        row[:3] = ["K", "2", "K - 2"]
    elif case == "missing":
        rows.pop(1)
    elif case == "duplicate":
        rows[2][:3] = ["B", "02", "B - 02"]
    elif case == "renamed":
        rows[0][rows[0].index(COUNT)] = "Nuclei Count wv1"
    elif case == "duplicate_header":
        rows[0][rows[0].index("Nuclei Area wv1")] = COUNT
    elif case == "truncated":
        rows[1].pop()
    elif case == "extra_cell":
        rows[1].append("overflow")
    with pytest.raises(ValueError, match=match):
        read_main(write_input(tmp_path, rows), CONTRACTS)


@pytest.mark.parametrize(
    "field,value",
    [
        ("WELL LABEL", "B - 3"),
        ("Column", "2.1"),
        ("Row", ""),
        ("Plate ID", "other"),
        ("Plate ID", " "),
        ("Z", "2"),
        ("T", ""),
        (COUNT, "-1"),
        ("Nuclei Area wv1", "nan"),
        ("Nuclei Area wv1", "inf"),
        ("Nuclei Area wv1", "-inf"),
        ("Nuclei Area wv1", ""),
        ("Nuclei Area wv1", "oops"),
    ],
)
def test_bad_field(rows, tmp_path, field, value):
    rows[1][rows[0].index(field)] = value
    with pytest.raises(ValueError, match=field):
        read_main(write_input(tmp_path, rows), CONTRACTS)


@pytest.mark.parametrize("field", ["condition_id", "compound", "ec", "priority"])
def test_corrupt_contract(tmp_path, field):
    for name in ("main_features.csv", "main_map.csv", "io.json"):
        (tmp_path / name).write_bytes((CONTRACTS / name).read_bytes())
    path = tmp_path / ("main_features.csv" if field == "priority" else "main_map.csv")
    table = pd.read_csv(path, keep_default_na=False)
    if field == "priority":
        table.loc[237, field] = None
    elif field == "condition_id":
        table.loc[[4, 8], field] = table.loc[[8, 4], field].tolist()
    else:
        table.loc[table.row == "O", field] = "invalid"
    table.to_csv(path, index=False)
    with pytest.raises(ValueError, match=path.name):
        read_main(FIXTURE / "input.csv", tmp_path)
