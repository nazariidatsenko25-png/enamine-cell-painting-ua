"""P3.1 · the reference plan is fixed, keyed one to one and honest about gaps."""

import csv
import json
import tomllib
from pathlib import Path

import pandas as pd
import pytest

from enamine.bonus.read import BonusInputError
from enamine.bonus.references import MATCHES, build_plan, load_reference_plan

REFERENCES = Path("references")
CONTRACTS = Path("contracts")
PLAN_HEADER = [
    "ref_id", "dataset", "version", "url", "ref_compound", "annotation_url",
    "class_id", "cell_line", "dose", "timepoint",
]  # fmt: skip
MAP_HEADER = ["ref_id", "feature_id", "ref_feature", "match", "reason"]


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def write(path: Path, header: list[str], records: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=header)
        writer.writeheader()
        writer.writerows(records)


@pytest.fixture
def copy(tmp_path) -> tuple[Path, list[dict[str, str]], list[dict[str, str]]]:
    return tmp_path, rows(REFERENCES / "plan.csv"), rows(REFERENCES / "feature_map.csv")


def test_headers_follow_the_contract():
    schema = json.loads((CONTRACTS / "io.json").read_text())["csv"]
    assert list(rows(REFERENCES / "plan.csv")[0]) == PLAN_HEADER
    assert list(rows(REFERENCES / "feature_map.csv")[0]) == MAP_HEADER
    plan = load_reference_plan(REFERENCES)
    assert list(plan.columns) == schema["bonus/reference_plan.csv"]


def test_tables_join_one_to_one():
    plan = rows(REFERENCES / "plan.csv")
    mapping = rows(REFERENCES / "feature_map.csv")
    plan_ids = [row["ref_id"] for row in plan]
    assert len(plan_ids) == len(set(plan_ids))
    assert sorted(plan_ids) == sorted(row["ref_id"] for row in mapping)
    assert len(load_reference_plan(REFERENCES)) == len(plan)


def test_both_datasets_and_all_classes_are_planned():
    config = tomllib.loads(Path("configs/bonus.toml").read_text())
    plan = load_reference_plan(REFERENCES)
    assert set(plan["dataset"]) == set(config["references"])
    mapped = plan[plan["match"] != "unmapped"]
    for dataset in config["references"]:
        classes = set(mapped.loc[mapped["dataset"] == dataset, "class_id"])
        assert classes == set(config["classes"]), dataset


def test_every_feature_has_a_verdict_in_every_dataset():
    features = {row["feature_id"] for row in rows(CONTRACTS / "bonus_features.csv")}
    plan = load_reference_plan(REFERENCES)
    for _, group in plan.groupby("dataset"):
        assert set(group["feature_id"]) == features


def test_matches_and_reasons():
    plan = load_reference_plan(REFERENCES)
    assert set(plan["match"]) <= set(MATCHES)
    unmapped = plan[plan["match"] == "unmapped"]
    assert (unmapped["reason"].str.len() > 0).all()
    assert (unmapped["ref_feature"] == "").all()
    assert (unmapped["ref_compound"] == "").all()
    approximate = plan[plan["match"] == "approximate"]
    assert (approximate["reason"].str.len() > 0).all()
    mapped = plan[plan["match"] != "unmapped"]
    for column in ("ref_feature", "ref_compound", "url", "annotation_url", "version",
                   "cell_line", "dose", "timepoint", "class_id"):  # fmt: skip
        assert (mapped[column].str.len() > 0).all(), column


def test_fiber_length_and_spot_counts_stay_unmapped():
    plan = load_reference_plan(REFERENCES)
    for feature in ("x009", "x010", "x013", "x014", "x017", "x018"):
        assert set(plan.loc[plan["feature_id"] == feature, "match"]) == {"unmapped"}


def test_mean_and_integrated_intensity_are_not_mixed():
    plan = load_reference_plan(REFERENCES)
    used = set(plan["ref_feature"])
    assert not any("IntegratedIntensity" in name for name in used)
    mean = set(plan.loc[plan["feature_id"] == "x003", "ref_feature"]) - {""}
    assert mean == {"Nuclei_Intensity_MeanIntensity_DNA"}


def test_all_doses_of_a_chosen_compound_are_kept():
    plan = load_reference_plan(REFERENCES)
    mapped = plan[plan["match"] != "unmapped"]
    per_feature = mapped.groupby(["dataset", "ref_compound", "feature_id"])["dose"]
    doses = per_feature.apply(lambda values: tuple(sorted(values, key=float)))
    for (dataset, compound), group in doses.groupby(level=[0, 1]):
        assert len(set(group)) == 1, f"{dataset} {compound}: doses differ by feature"


def test_duplicate_ref_id_blocks(copy):
    folder, plan, mapping = copy
    write(folder / "plan.csv", PLAN_HEADER, plan + [plan[0]])
    write(folder / "feature_map.csv", MAP_HEADER, mapping)
    with pytest.raises(BonusInputError, match=plan[0]["ref_id"]):
        load_reference_plan(folder)


def test_duplicate_ref_id_in_feature_map_blocks(copy):
    folder, plan, mapping = copy
    write(folder / "plan.csv", PLAN_HEADER, plan)
    write(folder / "feature_map.csv", MAP_HEADER, mapping + [mapping[-1]])
    with pytest.raises(BonusInputError, match=mapping[-1]["ref_id"]):
        load_reference_plan(folder)


def test_key_mismatch_blocks(copy):
    folder, plan, mapping = copy
    write(folder / "plan.csv", PLAN_HEADER, plan[1:])
    write(folder / "feature_map.csv", MAP_HEADER, mapping)
    with pytest.raises(BonusInputError, match=plan[0]["ref_id"]):
        load_reference_plan(folder)


def test_unknown_match_blocks(copy):
    folder, plan, mapping = copy
    broken = [dict(mapping[0], match="similar")] + mapping[1:]
    write(folder / "plan.csv", PLAN_HEADER, plan)
    write(folder / "feature_map.csv", MAP_HEADER, broken)
    with pytest.raises(BonusInputError, match="similar"):
        load_reference_plan(folder)


def test_unmapped_without_reason_blocks(copy):
    folder, plan, mapping = copy
    index = next(i for i, row in enumerate(mapping) if row["match"] == "unmapped")
    broken = mapping[:index] + [dict(mapping[index], reason="")] + mapping[index + 1 :]
    write(folder / "plan.csv", PLAN_HEADER, plan)
    write(folder / "feature_map.csv", MAP_HEADER, broken)
    with pytest.raises(BonusInputError, match=mapping[index]["ref_id"]):
        load_reference_plan(folder)


def test_plan_is_rebuilt_from_the_curated_tables():
    plan, mapping = build_plan(REFERENCES)
    pd.testing.assert_frame_equal(
        plan, pd.read_csv(REFERENCES / "plan.csv", dtype=str, keep_default_na=False)
    )
    pd.testing.assert_frame_equal(
        mapping,
        pd.read_csv(REFERENCES / "feature_map.csv", dtype=str, keep_default_na=False),
    )
