"""P2.4 · sensitivity of the effect order to one omitted DMSO well (B1).

This is a sensitivity check of the control, not a confidence interval. The
warm-up mask stays exactly as Plan A fixed it; only the centre and the SD are
recomputed from three control wells.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from enamine.main import selection as sel
from enamine.main import sensitivity

CONTROL_WELLS = ("B02", "B03", "B04", "B05")


def test_grid_is_forty_eight_rows(
    synthetic_wells: pd.DataFrame, synthetic_selection: pd.DataFrame
) -> None:
    table = sensitivity.evaluate_controls(synthetic_wells, synthetic_selection)
    assert len(table) == 48
    assert set(table["omitted_well"]) == set(CONTROL_WELLS)
    assert table.groupby("omitted_well").size().eq(12).all()
    assert "dmso" not in set(table["condition_id"])
    assert not table[["condition_id", "omitted_well"]].duplicated().any()


def test_feature_count_is_not_changed(
    synthetic_wells: pd.DataFrame, synthetic_selection: pd.DataFrame
) -> None:
    """Omitting a control well must not trigger a new selection round."""
    before = sel.retained_ids(synthetic_selection)
    sensitivity.evaluate_controls(synthetic_wells, synthetic_selection)
    assert sel.retained_ids(synthetic_selection) == before


def test_zero_sd_after_omission_gives_na_with_the_feature_id(
    synthetic_wells: pd.DataFrame, synthetic_selection: pd.DataFrame
) -> None:
    wells = synthetic_wells.copy()
    kept = sel.retained_ids(synthetic_selection)[1]
    wells[kept] = wells[kept].astype("float64")
    control = wells["condition_id"] == "dmso"
    wells.loc[control, kept] = [7.0, 7.0, 7.0, 11.0]
    table = sensitivity.evaluate_controls(wells, synthetic_selection)
    blocked = table[table["omitted_well"] == "B05"]
    assert blocked["valid"].eq(0).all()
    assert blocked["rms"].isna().all()
    assert blocked["reason"].str.contains(kept).all()
    assert len(table) == 48
    assert table[table["omitted_well"] != "B05"]["valid"].eq(1).all()


def test_order_unchanged_when_controls_are_symmetric() -> None:
    wells = _three_level_wells(STABLE)
    features = _three_features()
    selection = sel.fit(wells, features)
    table = sensitivity.evaluate_controls(wells, selection)
    summary = sensitivity.order_summary(table, _baseline(wells, selection))
    assert summary == [{"compound": "A", "unchanged": 4, "changed": 0, "unknown": 0}]


def test_order_changes_when_one_control_drives_the_sd() -> None:
    """Omitting B05 shrinks the SD of f003 and moves the strongest level."""
    wells = _three_level_wells(FLIP)
    features = _three_features()
    selection = sel.fit(wells, features)
    table = sensitivity.evaluate_controls(wells, selection)
    baseline = _baseline(wells, selection).set_index("condition_id")
    assert baseline.at["a_ec20", "rms"] < baseline.at["a_ec90", "rms"]
    flipped = table.set_index(["condition_id", "omitted_well"])
    assert flipped.at[("a_ec20", "B05"), "rms"] > flipped.at[("a_ec90", "B05"), "rms"]
    summary = sensitivity.order_summary(table, _baseline(wells, selection))
    assert summary == [{"compound": "A", "unchanged": 3, "changed": 1, "unknown": 0}]


def test_unknown_order_when_rms_is_na(
    synthetic_wells: pd.DataFrame, synthetic_selection: pd.DataFrame
) -> None:
    wells = synthetic_wells.copy()
    kept = sel.retained_ids(synthetic_selection)[1]
    wells[kept] = wells[kept].astype("float64")
    wells.loc[wells["condition_id"] == "dmso", kept] = [7.0, 7.0, 7.0, 11.0]
    table = sensitivity.evaluate_controls(wells, synthetic_selection)
    baseline = _baseline(wells, synthetic_selection)
    summary = sensitivity.order_summary(table, baseline)
    assert all(row["unknown"] >= 1 for row in summary)
    assert all(
        sum(row[key] for key in ("unchanged", "changed", "unknown")) == 4
        for row in summary
    )


def test_summary_sums_to_four_per_compound(
    synthetic_wells: pd.DataFrame, synthetic_selection: pd.DataFrame
) -> None:
    table = sensitivity.evaluate_controls(synthetic_wells, synthetic_selection)
    baseline = _baseline(synthetic_wells, synthetic_selection)
    summary = sensitivity.order_summary(table, baseline)
    assert len(summary) == 4
    assert {row["compound"] for row in summary} == {
        "Piperine",
        "Cmpd 1",
        "Cmpd 2",
        "Cmpd 3",
    }
    for row in summary:
        assert row["unchanged"] + row["changed"] + row["unknown"] == 4


def test_rms_matches_a_manual_recount(
    synthetic_wells: pd.DataFrame, synthetic_selection: pd.DataFrame
) -> None:
    table = sensitivity.evaluate_controls(
        synthetic_wells, synthetic_selection
    ).set_index(["condition_id", "omitted_well"])
    kept = sel.retained_ids(synthetic_selection)
    control = synthetic_wells[synthetic_wells["condition_id"] == "dmso"]
    kept_control = control[control["well"] != "B02"][kept].astype("float64")
    mean = kept_control.mean()
    sd = kept_control.std(ddof=1)
    block = synthetic_wells[synthetic_wells["condition_id"] == "cmpd2_ec20"][
        kept
    ].astype("float64")
    z = (block - mean) / sd
    expected = np.sqrt(np.square(z.median()).sum() / len(kept))
    assert table.at[("cmpd2_ec20", "B02"), "rms"] == pytest.approx(expected)


STABLE = {
    "dmso": {
        "f001": [100, 104, 101, 107],
        "f002": [10, 11, 10, 11],
        "f003": [10, 12, 10, 12],
    },
    "EC20": {
        "f001": [102, 103, 101, 104],
        "f002": [11.0, 11.1, 11.1, 11.2],
        "f003": [13, 13.5, 13.5, 14],
    },
    "EC50": {
        "f001": [95, 96, 94, 97],
        "f002": [12.4, 12.5, 12.5, 12.6],
        "f003": [16, 16.5, 16.5, 17],
    },
    "EC90": {
        "f001": [80, 82, 81, 83],
        "f002": [14.4, 14.5, 14.5, 14.6],
        "f003": [20, 20.5, 20.5, 21],
    },
}
FLIP = {
    "dmso": {
        "f001": [100, 104, 101, 107],
        "f002": [10, 11, 10, 11],
        "f003": [10, 12, 10, 22],
    },
    "EC20": {
        "f001": [102, 103, 101, 104],
        "f002": [10.4, 10.5, 10.5, 10.6],
        "f003": [24, 25, 25, 26],
    },
    "EC50": {
        "f001": [99, 101, 100, 102],
        "f002": [12.4, 12.5, 12.5, 12.6],
        "f003": [13, 13.5, 13.5, 14],
    },
    "EC90": {
        "f001": [98, 99, 100, 101],
        "f002": [12.9, 13.0, 13.0, 13.1],
        "f003": [13.5, 14, 14, 14.5],
    },
}
LETTERS = {"EC20": "C", "EC50": "D", "EC90": "E"}


def _three_features() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "feature_id": ["f001", "f002", "f003"],
            "source_label": [
                "Nuclei Nuclei Count wv1",
                "Nuclei Area wv1",
                "Cells Area wv3",
            ],
            "object": ["Nuclei", "Nuclei", "Cells"],
            "measurement": ["Nuclei Count", "Area", "Area"],
            "channel": ["wv1", "wv1", "wv3"],
            "priority": [1, 2, 3],
            "is_direct_count": [1, 0, 0],
        }
    )


def _three_level_wells(design: dict[str, dict[str, list[float]]]) -> pd.DataFrame:
    rows = []
    for position, well in enumerate(CONTROL_WELLS):
        rows.append(
            {
                "well": well,
                "condition_id": "dmso",
                "compound": "DMSO",
                "ec": "",
                "replicate": position + 1,
                **{
                    name: float(values[position])
                    for name, values in design["dmso"].items()
                },
            }
        )
    for level in ("EC20", "EC50", "EC90"):
        for replicate in range(4):
            rows.append(
                {
                    "well": f"{LETTERS[level]}0{replicate + 2}",
                    "condition_id": f"a_{level.lower()}",
                    "compound": "A",
                    "ec": level,
                    "replicate": replicate + 1,
                    **{
                        name: float(values[replicate])
                        for name, values in design[level].items()
                    },
                }
            )
    return pd.DataFrame(rows)


def _baseline(wells: pd.DataFrame, selection: pd.DataFrame) -> pd.DataFrame:
    z = sel.transform(wells, selection)
    profiles = sel.profiles(z)
    labels = wells[["condition_id", "compound", "ec"]].drop_duplicates("condition_id")
    rms = pd.DataFrame(
        {
            "condition_id": profiles.index,
            "rms": [sel.rms(profiles.loc[name]) for name in profiles.index],
        }
    )
    return rms.merge(labels, on="condition_id", how="left")
