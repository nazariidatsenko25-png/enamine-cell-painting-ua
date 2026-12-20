"""P3.2 · the X experiment is the H14–L17 rectangle and nothing else."""

import csv
from pathlib import Path

import pandas as pd
import pytest

from enamine.bonus.read import BonusInputError, read_bonus

CONTRACTS = Path("contracts")
FIXTURE = Path("tests/fixtures/synthetic/bonus")
META = ["well", "condition_id", "compound", "ec", "replicate"]
FEATURES = [f"x{i:03d}" for i in range(1, 20)]
SCOPE = {f"{row}{col}" for row in "HIJKL" for col in range(14, 18)}


def load_rows(path: Path) -> tuple[list[str], list[list[str]]]:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.reader(stream))
    return rows[0], rows[1:]


def save_rows(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def well_of(row: list[str]) -> str:
    return f"{row[0]}{int(row[1]):02d}"


@pytest.fixture
def source() -> tuple[list[str], list[list[str]]]:
    return load_rows(FIXTURE / "input.csv")


def test_import_matches_expected_wells():
    wells = read_bonus(FIXTURE / "input.csv", CONTRACTS)
    expected = pd.read_csv(FIXTURE / "wells.csv", keep_default_na=False)

    assert list(wells.columns) == META + FEATURES
    assert wells["well"].tolist() == expected["well"].tolist()
    assert set(wells["well"]) == SCOPE
    for column in ("condition_id", "compound", "ec"):
        assert wells[column].tolist() == expected[column].tolist()
    assert wells["replicate"].tolist() == expected["replicate"].astype(int).tolist()
    assert all(wells[f].dtype == "float64" for f in FEATURES)
    pd.testing.assert_frame_equal(
        wells[FEATURES], expected[FEATURES].astype("float64"), check_exact=True
    )


def test_scope_counts_are_11_dmso_and_3_per_level():
    wells = read_bonus(FIXTURE / "input.csv", CONTRACTS)
    counts = wells["condition_id"].value_counts().to_dict()
    assert counts == {"dmso": 11, "x_ec80": 3, "x_ec50": 3, "x_ec20": 3}
    by_well = wells.set_index("well")["condition_id"]
    for row in "IJK":
        assert by_well[f"{row}15"] == "x_ec80"
        assert by_well[f"{row}16"] == "x_ec50"
        assert by_well[f"{row}17"] == "x_ec20"


def test_outside_wells_never_reach_the_output(tmp_path, source):
    header, rows = source
    outside = [row for row in rows if well_of(row) not in SCOPE]
    assert len(outside) == 65

    changed = [
        row if well_of(row) in SCOPE else row[:5] + ["123456.5"] * 19 + row[24:]
        for row in rows
    ]
    baseline = read_bonus(FIXTURE / "input.csv", CONTRACTS)
    result = read_bonus(save_rows(tmp_path / "changed.csv", header, changed), CONTRACTS)
    pd.testing.assert_frame_equal(result, baseline, check_exact=True)


def test_outside_garbage_does_not_block_the_scope(tmp_path, source):
    header, rows = source
    changed = [
        row if well_of(row) in SCOPE else row[:5] + ["n/a"] * 19 + row[24:]
        for row in rows
    ]
    baseline = read_bonus(FIXTURE / "input.csv", CONTRACTS)
    result = read_bonus(save_rows(tmp_path / "garbage.csv", header, changed), CONTRACTS)
    pd.testing.assert_frame_equal(result, baseline, check_exact=True)


def test_row_order_does_not_matter(tmp_path, source):
    header, rows = source
    baseline = read_bonus(FIXTURE / "input.csv", CONTRACTS)
    result = read_bonus(
        save_rows(tmp_path / "reversed.csv", header, rows[::-1]), CONTRACTS
    )
    pd.testing.assert_frame_equal(result, baseline, check_exact=True)


def test_duplicate_i15_blocks(tmp_path, source):
    header, rows = source
    duplicate = next(row for row in rows if well_of(row) == "I15")
    path = save_rows(tmp_path / "dup.csv", header, rows + [duplicate])
    with pytest.raises(BonusInputError, match="I15"):
        read_bonus(path, CONTRACTS)


def test_missing_h14_blocks(tmp_path, source):
    header, rows = source
    kept = [row for row in rows if well_of(row) != "H14"]
    path = save_rows(tmp_path / "missing.csv", header, kept)
    with pytest.raises(BonusInputError, match="H14"):
        read_bonus(path, CONTRACTS)


def test_duplicate_header_blocks(tmp_path, source):
    header, rows = source
    broken = header[:6] + [header[5]] + header[7:]
    path = save_rows(tmp_path / "header.csv", broken, rows)
    with pytest.raises(BonusInputError, match="Nuclei Nuclei Count wv1"):
        read_bonus(path, CONTRACTS)


def test_missing_feature_column_blocks(tmp_path, source):
    header, rows = source
    index = header.index("Organelles 2 Average Fiber Length wv3")
    path = save_rows(
        tmp_path / "column.csv",
        header[:index] + header[index + 1 :],
        [row[:index] + row[index + 1 :] for row in rows],
    )
    with pytest.raises(BonusInputError, match="Average Fiber Length"):
        read_bonus(path, CONTRACTS)


def test_label_disagreeing_with_coordinates_blocks(tmp_path, source):
    header, rows = source
    changed = [
        row[:2] + ["K - 15"] + row[3:] if well_of(row) == "J15" else row for row in rows
    ]
    path = save_rows(tmp_path / "label.csv", header, changed)
    with pytest.raises(BonusInputError, match="J15"):
        read_bonus(path, CONTRACTS)


@pytest.mark.parametrize("bad", ["", "abc", "inf", "nan"])
def test_non_numeric_value_inside_scope_blocks(tmp_path, source, bad):
    header, rows = source
    changed = [
        row[:6] + [bad] + row[7:] if well_of(row) == "K16" else row for row in rows
    ]
    path = save_rows(tmp_path / "value.csv", header, changed)
    with pytest.raises(BonusInputError, match="K16"):
        read_bonus(path, CONTRACTS)


def test_negative_count_inside_scope_blocks(tmp_path, source):
    header, rows = source
    changed = [
        row[:5] + ["-1"] + row[6:] if well_of(row) == "L17" else row for row in rows
    ]
    path = save_rows(tmp_path / "count.csv", header, changed)
    with pytest.raises(BonusInputError, match="L17"):
        read_bonus(path, CONTRACTS)


def test_low_cell_count_is_kept(tmp_path, source):
    header, rows = source
    changed = [
        row[:5] + ["0"] + row[6:] if well_of(row) == "I15" else row for row in rows
    ]
    wells = read_bonus(save_rows(tmp_path / "low.csv", header, changed), CONTRACTS)
    assert len(wells) == 20
    assert wells.set_index("well").loc["I15", "x001"] == 0.0


def test_bom_is_accepted(tmp_path):
    text = (FIXTURE / "input.csv").read_text(encoding="utf-8")
    path = tmp_path / "bom.csv"
    path.write_text(text, encoding="utf-8-sig")
    baseline = read_bonus(FIXTURE / "input.csv", CONTRACTS)
    pd.testing.assert_frame_equal(read_bonus(path, CONTRACTS), baseline)


def test_groups_of_organelles_stay_distinct():
    with (CONTRACTS / "bonus_features.csv").open(
        encoding="utf-8", newline=""
    ) as stream:
        features = list(csv.DictReader(stream))
    objects = {row["feature_id"]: row["object"] for row in features}
    assert {objects[f"x{i:03d}"] for i in range(9, 13)} == {"Organelles"}
    assert {objects[f"x{i:03d}"] for i in range(13, 17)} == {"Organelles 1"}
    assert {objects[f"x{i:03d}"] for i in range(17, 20)} == {"Organelles 2"}
    assert {row["channel"] for row in features} == {"wv1", "wv3", "wv4", "wv5"}
