"""Joint (same-well) pattern: identity of the unit, aggregation and thresholds.

Synthetic reference folders are written to ``tmp_path``: one plate per file,
six DMSO wells around 100 (median 100, minimum 98, maximum 102) and treated
wells with exactly chosen values, so every expectation is computed by hand.
"""

from __future__ import annotations

import csv
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from enamine.bonus import joint
from enamine.bonus.read import BonusInputError

REF_COLUMNS = {
    "x001": "cell_count",
    "x002": "Nuclei_AreaShape_Area",
    "x003": "Nuclei_Intensity_MeanIntensity_DNA",
    "x004": "Nuclei_Intensity_MaxIntensity_DNA",
    "x006": "Cells_AreaShape_Area",
}
CONTROL_OFFSETS = (-2, -1, 0, 0, 1, 2)  # median 100, minimum 98, maximum 102
COMPOUND_COLUMNS = [
    "dataset", "class_id", "subgroup", "ref_compound", "compound_id",
    "moa_annotation", "annotation_url", "cell_line", "timepoint", "slice",
    "doses", "url", "version", "note",
]  # fmt: skip


def treated(area=100.0, mean=100.0, maxi=100.0, cell=100.0, count=1000.0):
    return {"x002": area, "x003": mean, "x004": maxi, "x006": cell, "x001": count}


TRIPLE = treated(area=110, mean=90, maxi=90, cell=110)


def write_folder(
    root: Path,
    plates: list[dict],
    *,
    mapped: tuple[str, ...] = tuple(REF_COLUMNS),
    labels: dict[tuple[str, str], tuple[str, str]] | None = None,
) -> Path:
    """``plates``: dataset, plate, compound, wells (list of (dose, values))."""
    folder = root / "references"
    cache = folder / "cache"
    labels = dict(labels or {})
    for plate in plates:
        target = cache / plate["dataset"]
        target.mkdir(parents=True, exist_ok=True)
        columns = [REF_COLUMNS[name] for name in REF_COLUMNS]
        rows = []
        for index, offset in enumerate(CONTROL_OFFSETS):
            well = f"B{index + 2:02d}"
            rows.append(
                [plate["dataset"], "s1", plate["plate"], well, "dmso", "", ""]
                + [
                    1000 + offset * 5 if n == "x001" else 100 + offset
                    for n in REF_COLUMNS
                ]
            )
        for index, (dose, values) in enumerate(plate["wells"]):
            well = f"C{index + 3:02d}"
            rows.append(
                [plate["dataset"], "s1", plate["plate"], well, "treated",
                 plate["compound"], dose]
                + [values[name] for name in REF_COLUMNS]
            )  # fmt: skip
        header = ["dataset", "slice", "plate_id", "well", "role", "ref_compound",
                  "dose", *columns]  # fmt: skip
        path = target / f"{plate['plate']}__{plate['compound']}.csv"
        with path.open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(rows)
        labels.setdefault(
            (plate["dataset"], plate["compound"]),
            (plate.get("class", "C"), plate.get("subgroup", "topo")),
        )
    with (folder / "compounds.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=COMPOUND_COLUMNS)
        writer.writeheader()
        for (dataset, compound), (klass, sub) in labels.items():
            writer.writerow(
                dict.fromkeys(COMPOUND_COLUMNS, "")
                | {"dataset": dataset, "class_id": klass, "subgroup": sub,
                   "ref_compound": compound}
            )  # fmt: skip
    datasets = sorted({p["dataset"] for p in plates})
    with (folder / "measurements.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["dataset", "feature_id", "ref_feature", "match", "reason"])
        for dataset in datasets:
            for feature, column in REF_COLUMNS.items():
                if feature in mapped:
                    writer.writerow([dataset, feature, column, "exact", ""])
                else:
                    writer.writerow([dataset, feature, "", "unmapped", "absent"])
    return folder


def one_plate(wells, *, compound="cmpd", dataset="LINCS", **extra):
    return {"dataset": dataset, "plate": "P1", "compound": compound, "wells": wells,
            **extra}  # fmt: skip


def compound_rows(folder: Path, pattern: str = "triplet", cutoff=Fraction(2, 3)):
    observations = joint.reference_observations(folder)
    base = observations[observations["edge_ok"] == 1]
    return joint.compound_calls(base, [pattern], cutoff)


# ------------------------------------------------------------- the unit
def test_pattern_needs_all_changes_in_one_well(tmp_path):
    """Three wells, each with ONE of the three changes, never make a triplet."""
    wells = [
        ("1", treated(area=110)),
        ("1", treated(mean=90)),
        ("1", treated(cell=110)),
    ]
    folder = write_folder(tmp_path, [one_plate(wells)])
    observations = joint.reference_observations(folder)
    assert observations["triplet"].sum() == 0
    assert len(observations) == 3
    # the same three changes in one well do make the pattern
    together = write_folder(tmp_path / "b", [one_plate([("1", TRIPLE)])])
    assert joint.reference_observations(together)["triplet"].tolist() == [1.0]


def test_changes_of_different_compounds_or_doses_are_not_mixed(tmp_path):
    """The area change of one compound plus the DNA fall of another is no triplet."""
    plates = [
        one_plate([("1", treated(area=110, cell=110))], compound="one"),
        one_plate([("1", treated(mean=90))], compound="two"),
    ]
    plates[1]["plate"] = "P2"
    folder = write_folder(tmp_path, plates)
    observations = joint.reference_observations(folder)
    assert observations["triplet"].sum() == 0
    assert set(observations["ref_compound"]) == {"one", "two"}


def test_unit_identity_is_dataset_slice_plate_well(tmp_path):
    folder = write_folder(tmp_path, [one_plate([("1", TRIPLE), ("2", TRIPLE)])])
    observations = joint.reference_observations(folder)
    assert not observations.duplicated(joint.UNIT).any()
    assert list(observations.columns) == list(joint.OBSERVATION_COLUMNS)


def test_duplicate_well_in_two_extracts_is_refused(tmp_path):
    plates = [one_plate([("1", TRIPLE)])]
    folder = write_folder(tmp_path, plates)
    source = next((folder / "cache/LINCS").glob("*.csv"))
    # the same plate and well under another file name: a duplicated identity
    (folder / "cache/LINCS" / "P1__copy.csv").write_text(source.read_text())
    with pytest.raises(BonusInputError, match="duplicate"):
        joint.reference_observations(folder)


# ------------------------------------------------------- boundary values
def test_zero_change_is_not_a_direction(tmp_path):
    """Exactly the DMSO median is neither up nor down: the strict pattern fails."""
    folder = write_folder(
        tmp_path,
        [one_plate([("1", treated(area=100, mean=90, cell=110)),
                    ("1", treated(area=110, mean=100, cell=110))])],
    )  # fmt: skip
    assert joint.reference_observations(folder)["triplet"].sum() == 0


def test_range_check_needs_values_beyond_the_control_extremes(tmp_path):
    wells = [
        ("1", treated(area=102, mean=98, cell=110)),  # equal to max / min: not outside
        ("1", treated(area=102.01, mean=97.99, cell=110)),
    ]
    observations = joint.reference_observations(
        write_folder(tmp_path, [one_plate(wells)])
    )
    assert observations["outside_pair"].tolist() == [0.0, 1.0]
    assert observations["triplet"].tolist() == [1.0, 1.0]


def test_sd_threshold_is_inclusive(tmp_path):
    sd = float(np.std(100 + np.array(CONTROL_OFFSETS), ddof=1))
    wells = [("1", treated(area=100 + 2 * sd, mean=100 - 2 * sd, cell=110))]
    observations = joint.reference_observations(
        write_folder(tmp_path, [one_plate(wells)])
    )
    assert observations["pair_sd_2"].tolist() == [1.0]
    assert observations["pair_sd_2.5"].tolist() == [0.0]


@pytest.mark.parametrize(
    ("passed", "total", "cutoff", "expected"),
    [
        (1, 2, Fraction(1, 2), True),  # tie passes
        (1, 3, Fraction(1, 2), False),
        (2, 3, Fraction(2, 3), True),  # exactly two thirds
        (1, 2, Fraction(2, 3), False),
        (3, 4, Fraction(3, 4), True),
        (2, 3, Fraction(3, 4), False),
    ],
)
def test_cutoffs_use_exact_fractions(passed, total, cutoff, expected):
    assert joint._meets(passed, total, cutoff) is expected


# ---------------------------------------------------------- aggregation
def test_unequal_replicates_do_not_change_dose_weight(tmp_path):
    """One dose has 1 well, the other 10: each dose still counts once."""
    wells = [("low", TRIPLE)] + [("high", treated()) for _ in range(10)]
    folder = write_folder(tmp_path, [one_plate(wells)])
    row = compound_rows(folder, cutoff=Fraction(1, 2)).iloc[0]
    assert (row["n_obs"], row["n_obs_passed"]) == (11, 1)
    assert (row["n_doses"], row["n_doses_passed"]) == (2, 1)
    assert row["passed"] == 1  # 1 of 2 doses meets the 1/2 cut-off
    assert compound_rows(folder, cutoff=Fraction(2, 3)).iloc[0]["passed"] == 0


def test_compounds_have_equal_weight_inside_a_class(tmp_path):
    """A compound with many wells must not outweigh a compound with one."""
    plates = [
        one_plate([("1", TRIPLE)] * 1, compound="small"),
        one_plate([("1", treated())] * 12, compound="large"),
    ]
    plates[1]["plate"] = "P2"
    folder = write_folder(tmp_path, plates)
    observations = joint.reference_observations(folder)
    compounds = joint.compound_table(observations)
    summary = joint.summary_table(observations, compounds)
    row = summary[
        (summary["edge_rule"] == "applied") & (summary["scope"] == "class")
        & (summary["pattern"] == "triplet") & (summary["unit"] == "compound")
        & (summary["cutoff"] == "2/3")
    ].iloc[0]  # fmt: skip
    assert (row["passed"], row["total"]) == (1, 2)
    wells = summary[
        (summary["scope"] == "class") & (summary["pattern"] == "triplet")
        & (summary["unit"] == "well") & (summary["dataset"] == "LINCS")
        & (summary["edge_rule"] == "applied")
    ].iloc[0]  # fmt: skip
    assert (wells["passed"], wells["total"]) == (1, 13)


def test_aurora_and_plk_subgroups_stay_apart(tmp_path):
    plates = [
        one_plate(
            [("1", TRIPLE)] * 3, compound="aur", **{"class": "D", "subgroup": "Aurora"}
        ),
        one_plate(
            [("1", treated())] * 3, compound="plk", **{"class": "D", "subgroup": "PLK"}
        ),
    ]
    plates[1]["plate"] = "P2"
    folder = write_folder(tmp_path, plates)
    observations = joint.reference_observations(folder)
    summary = joint.summary_table(observations, joint.compound_table(observations))
    sub = summary[
        (summary["scope"] == "subgroup") & (summary["pattern"] == "triplet")
        & (summary["unit"] == "well") & (summary["dataset"] == "LINCS")
        & (summary["edge_rule"] == "applied")
    ].set_index("subgroup")  # fmt: skip
    assert (sub.loc["Aurora", "passed"], sub.loc["Aurora", "total"]) == (3, 3)
    assert (sub.loc["PLK", "passed"], sub.loc["PLK", "total"]) == (0, 3)


def test_plate_counts_use_unique_evaluable_plate_keys():
    observations = pd.DataFrame(
        [
            ("LINCS", "s1", "p1", "C", "topo", "a", "low", 1, 1),
            ("LINCS", "s1", "p1", "C", "topo", "a", "high", 1, 0),
            ("LINCS", "s1", "p1", "C", "topo", "b", "high", 1, 1),
            ("LINCS", "s2", "p1", "C", "topo", "b", "low", 0, 0),
            ("LINCS", "s3", "p1", "C", "topo", "b", "low", 1, np.nan),
            ("JUMP", "s1", "p1", "C", "topo", "c", "low", 1, 0),
        ],
        columns=[*joint.UNIT[:-1], "class_id", "subgroup", "ref_compound",
                 "dose", "edge_ok", "triplet"],
    )  # fmt: skip
    for name in joint.PATTERNS.keys() - {"triplet"}:
        observations[name] = np.nan
    calls = joint.compound_table(observations)
    summary = joint.summary_table(observations, calls)
    for edge_rule, plate_count in (("applied", 1), ("not_applied", 2)):
        source = summary.query("edge_rule == @edge_rule and dataset == 'LINCS'")
        assert set(source["scope"]) == {"class", "subgroup"}
        assert set(source["cutoff"]) == {"", "1/2", "2/3", "3/4"}
        assert set(source["n_plates"]) == {plate_count}
        assert set(source["n_compounds"]) == {2}
        pooled = summary.query("edge_rule == @edge_rule and dataset == 'ALL'")
        assert set(pooled["n_plates"]) == {plate_count + 1}
        compound = calls.query("edge_rule == @edge_rule and ref_compound == 'b'")
        assert compound["n_plates"].tolist() == [plate_count] * 3


def test_sources_are_never_pooled_at_compound_level(tmp_path):
    plates = [
        one_plate([("1", TRIPLE)], compound="a", dataset="LINCS"),
        one_plate([("1", treated())], compound="b", dataset="JUMP"),
    ]
    folder = write_folder(tmp_path, plates)
    observations = joint.reference_observations(folder)
    summary = joint.summary_table(observations, joint.compound_table(observations))
    by_source = summary[
        (summary["unit"] == "compound") & (summary["pattern"] == "triplet")
        & (summary["scope"] == "class")
        & (summary["cutoff"] == "2/3") & (summary["edge_rule"] == "applied")
    ].set_index("dataset")  # fmt: skip
    assert set(by_source.index) == {"LINCS", "JUMP"}
    assert (
        by_source.loc["LINCS", "passed"] == 1 and by_source.loc["JUMP", "passed"] == 0
    )
    ranking = joint.ranking_table(summary, joint.compound_table(observations))
    assert ranking["sources_with_compound_pass"].tolist() == [1]
    assert ranking["sources_with_data"].tolist() == [2]


# ------------------------------------------------- missing measurements
def test_missing_comparable_feature_is_not_a_contradiction(tmp_path):
    """Without a cell-area column the triplet cannot be evaluated at all."""
    folder = write_folder(
        tmp_path,
        [one_plate([("1", TRIPLE)])],
        mapped=("x001", "x002", "x003", "x004"),
    )
    observations = joint.reference_observations(folder)
    assert observations["triplet"].isna().all()
    assert observations["pair_sd_1"].tolist() == [1.0]  # needs only x002/x003
    summary = joint.summary_table(observations, joint.compound_table(observations))
    assert summary[summary["pattern"] == "triplet"].empty
    assert (joint.compound_table(observations)["pattern"] != "triplet").all()


def test_count_window_counts_only_wells_that_keep_cells(tmp_path):
    wells = [("1", treated(area=110, mean=90, cell=110, count=500)),
             ("1", treated(area=110, mean=90, cell=110, count=950))]  # fmt: skip
    observations = joint.reference_observations(
        write_folder(tmp_path, [one_plate(wells)])
    )
    assert observations["count_60_110"].tolist() == [0.0, 1.0]
    sensitivity = joint.sensitivity_table(observations)
    window = sensitivity[
        (sensitivity["scenario"] == "count_60_110") & (sensitivity["unit"] == "well")
    ]
    assert (window["passed"].iloc[0], window["total"].iloc[0]) == (1, 1)


def test_class_without_wells_in_count_window_has_zero_denominator(tmp_path):
    folder = write_folder(
        tmp_path, [one_plate([("1", treated(area=110, mean=90, cell=110, count=300))])]
    )
    observations = joint.reference_observations(folder)
    window = joint.sensitivity_table(observations)
    window = window[window["scenario"] == "count_60_110"]
    assert (window["total"] == 0).all() and (window["passed"] == 0).all()


def test_edge_rule_marks_wells_but_keeps_them_for_the_sensitivity(tmp_path):
    folder = write_folder(tmp_path, [one_plate([("1", TRIPLE)])])
    path = next((folder / "cache/LINCS").glob("*.csv"))
    text = path.read_text().replace("C03", "A03")  # edge row A, no DMSO on row A
    path.write_text(text)
    observations = joint.reference_observations(folder)
    assert observations["edge_ok"].tolist() == [0]
    summary = joint.summary_table(observations, joint.compound_table(observations))
    wells = summary[
        (summary["pattern"] == "triplet") & (summary["unit"] == "well")
        & (summary["dataset"] == "LINCS") & (summary["scope"] == "class")
    ].set_index("edge_rule")  # fmt: skip
    assert "applied" not in wells.index
    assert wells.loc["not_applied", "passed"] == 1


# --------------------------------------------------- cache failure modes
def test_empty_cache_gives_no_observations_and_no_tables(tmp_path):
    folder = write_folder(tmp_path, [one_plate([("1", TRIPLE)])])
    for path in (folder / "cache/LINCS").glob("*.csv"):
        path.unlink()
    assert joint.reference_observations(folder).empty
    with pytest.raises(BonusInputError, match="no reference observations"):
        joint.joint_tables(folder, pd.DataFrame())


def test_corrupt_extract_is_refused(tmp_path):
    folder = write_folder(tmp_path, [one_plate([("1", TRIPLE)])])
    (folder / "cache/LINCS/P9__bad.csv").write_text("wrong,columns\n1,2\n")
    with pytest.raises(BonusInputError):
        joint.reference_observations(folder)


def test_partial_cache_yields_only_the_extracts_present(tmp_path):
    plates = [
        one_plate([("1", TRIPLE)], compound="a"),
        one_plate([("1", TRIPLE)], compound="b"),
    ]
    plates[1]["plate"] = "P2"
    folder = write_folder(tmp_path, plates)
    next(iter(sorted((folder / "cache/LINCS").glob("P2__*.csv")))).unlink()
    observations = joint.reference_observations(folder)
    assert set(observations["ref_compound"]) == {"a"}


def test_unlabelled_compound_in_extract_is_refused(tmp_path):
    folder = write_folder(tmp_path, [one_plate([("1", TRIPLE)])])
    (folder / "compounds.csv").write_text(",".join(COMPOUND_COLUMNS) + "\n")
    with pytest.raises(BonusInputError, match="without class label"):
        joint.reference_observations(folder)


def test_two_labels_for_one_compound_are_refused(tmp_path):
    folder = write_folder(tmp_path, [one_plate([("1", TRIPLE)])])
    text = (folder / "compounds.csv").read_text().splitlines()
    (folder / "compounds.csv").write_text(
        "\n".join([*text, text[1].replace(",C,", ",D,")]) + "\n"
    )
    with pytest.raises(BonusInputError, match="two class labels"):
        joint.reference_observations(folder)


def test_degenerate_control_is_refused(tmp_path):
    folder = write_folder(tmp_path, [one_plate([("1", TRIPLE)])])
    path = next((folder / "cache/LINCS").glob("*.csv"))
    lines = path.read_text().splitlines()
    flat = [lines[0]] + [
        ",".join(row.split(",")[:7] + ["100"] * 5) if ",dmso," in row else row
        for row in lines[1:]
    ]
    path.write_text("\n".join(flat) + "\n")
    with pytest.raises(BonusInputError, match="invalid control"):
        joint.reference_observations(folder)


def test_clopper_pearson_interval_of_three_of_three_is_wide():
    low, high = joint.clopper_pearson(3, 3)
    assert high == 1.0 and 0.28 < low < 0.30
    assert np.isnan(joint.clopper_pearson(0, 0)[0])


# ----------------------------------------- magnitude and discrimination
def _effects(area=10.0, mean=-10.0, maxi=-10.0, cell=10.0):
    return pd.DataFrame(
        {
            "ec": ["EC80"] * 4,
            "feature_id": ["x002", "x003", "x004", "x006"],
            "median_pct": [area, mean, maxi, cell],
        }
    )


def test_magnitude_names_the_class_nearest_in_size(tmp_path):
    plates = [
        one_plate([("1", treated(area=110, mean=90, maxi=90, cell=110))], compound="near"),
        one_plate([("1", treated(area=150, mean=70, maxi=70, cell=150))], compound="far",
                  **{"class": "D", "subgroup": "x"}),
    ]  # fmt: skip
    plates[1]["plate"] = "P2"
    observations = joint.reference_observations(write_folder(tmp_path, plates))
    table = joint.magnitude_table(observations, _effects())
    best = table[(table["scenario"] == "all") & (table["scale"] == 10)].set_index(
        "class_id"
    )
    assert best.loc["C", "min_distance"] == pytest.approx(0.0, abs=1e-9)
    assert best.loc["C", "in_top"] == 1 and best.loc["D", "in_top"] == 1
    assert best.loc["D", "min_distance"] > best.loc["C", "min_distance"]


def test_leave_one_compound_out_never_trains_on_the_same_substance(tmp_path):
    """The same drug in the other source is removed from training with it."""
    plates = [
        one_plate([("1", TRIPLE)], compound="same", dataset="LINCS"),
        one_plate([("1", TRIPLE)], compound="same", dataset="JUMP"),
        one_plate([("1", treated(area=90, mean=110, maxi=110, cell=90))],
                  compound="other", dataset="LINCS", **{"class": "D", "subgroup": "x"}),
    ]  # fmt: skip
    plates[1]["plate"], plates[2]["plate"] = "P2", "P3"
    observations = joint.reference_observations(write_folder(tmp_path, plates))
    table = joint.discrimination_table(observations, _effects())
    rows = table[table["unit"] == "compound"]
    same = rows[rows["ref_compound"] == "same"]
    assert set(same["n_training_compounds"]) == {1}  # only "other" remains
    assert (rows[rows["ref_compound"] == "same"]["predicted"] == "D").all()
    assert (rows[rows["ref_compound"] == "same"]["correct"] == 0).all()
    assert table[table["unit"] == "x_ec80"]["correct"].iloc[0] == ""
