"""P2.2 · independent audit of Plan A.

Nothing here calls ``warmup/metrics.py``. Rows B and O are rebuilt from the
organizer CSV with a local reader, so a mistake in Plan A cannot hide behind a
shared helper. Without the real CSV in ``data/raw`` the audit of A3 is skipped
and reported as a blocker; the structural checks still run on synthetic input.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path

import pandas as pd
import pytest

from enamine.main import selection as sel

REPO = Path(__file__).resolve().parents[2]
RAW = REPO / "data" / "raw" / "main-task"
SNAPSHOT = json.loads(
    (REPO / "contracts" / "snapshot.json").read_text(encoding="utf-8")
)["main"]
EXPECTED = {
    "dmso": {
        "count_mean": 3007.00,
        "count_cv": 0.122675059,
        "count_pct_dmso": 100.000000,
        "rms": 0.220884165,
        "median_r": -0.378873775,
        "signal": "weak",
    },
    "cmpd2_ec20": {
        "count_mean": 2027.75,
        "count_cv": 0.244451391,
        "count_pct_dmso": 67.434320,
        "rms": 6.809762770,
        "median_r": 0.624183905,
        "signal": "weak",
    },
}


def read_raw(path: Path, features: pd.DataFrame, mapping: pd.DataFrame) -> pd.DataFrame:
    """Local reader: header first, then dictionary order, no renaming heuristics."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    header, body = (
        rows[0],
        [row for row in rows[1:] if any(cell.strip() for cell in row)],
    )
    labels = features.set_index("source_label")["feature_id"]
    index = {name: position for position, name in enumerate(header)}
    for name in ("Row", "Column", "WELL LABEL", "Z", "T", "Plate ID"):
        if name not in index:
            raise AssertionError(f"metadata column {name} missing")
    records = []
    for row in body:
        well = f"{row[index['Row']].strip()}{int(row[index['Column']]):02d}"
        record: dict[str, object] = {"well": well}
        for label, feature_id in labels.items():
            record[feature_id] = float(row[index[label]])
        records.append(record)
    frame = pd.DataFrame(records)
    assert frame["well"].is_unique
    return frame.merge(mapping, on="well", how="inner", validate="one_to_one")


def audit_available() -> bool:
    path = RAW / SNAPSHOT["file"]
    if not path.is_file():
        return False
    return hashlib.sha256(path.read_bytes()).hexdigest() == SNAPSHOT["sha256"]


skip_without_raw = pytest.mark.skipif(
    not audit_available(),
    reason=(
        "blocker: organizer CSV absent or unexpected version in data/raw/main-task; "
        "A3 audit stays open, owner Person 1"
    ),
)


@pytest.fixture(scope="module")
def real_tables(features: pd.DataFrame) -> dict[str, pd.DataFrame]:
    mapping = pd.read_csv(REPO / "contracts" / "main_map.csv")
    wells = read_raw(RAW / SNAPSHOT["file"], features, mapping)
    return sel.recompute(wells, features)


@skip_without_raw
def test_scope_is_untouched(real_tables: dict[str, pd.DataFrame]) -> None:
    warmup = real_tables["warmup"]
    assert len(warmup) == 13
    assert set(warmup["n_wells"]) == {4}
    assert warmup["n_wells"].sum() == 52
    assert len(real_tables["pairs"]) == 78


@skip_without_raw
def test_selection_steps_match_snapshot(real_tables: dict[str, pd.DataFrame]) -> None:
    selection = real_tables["selection"]
    assert len(selection) == SNAPSHOT["feature_count"]
    constant = selection["reason"].eq("constant").sum()
    cv_dropped = selection.loc[selection["reason"].eq("low_cv"), "feature_id"]
    correlated = selection["reason"].eq("correlated").sum()
    steps = [
        SNAPSHOT["feature_count"],
        SNAPSHOT["feature_count"] - int(constant),
        SNAPSHOT["feature_count"] - int(constant) - len(cv_dropped),
    ]
    steps.append(steps[-1] - int(correlated))
    assert steps == SNAPSHOT["steps"]
    assert sorted(cv_dropped) == sorted(SNAPSHOT["cv_dropped"])
    assert sel.retained_ids(selection) == SNAPSHOT["retained_ids"]


@skip_without_raw
@pytest.mark.parametrize("condition", sorted(EXPECTED))
def test_control_rows_b_and_o(
    real_tables: dict[str, pd.DataFrame], condition: str
) -> None:
    row = real_tables["warmup"].set_index("condition_id").loc[condition]
    for field, expected in EXPECTED[condition].items():
        if isinstance(expected, str):
            assert row[field] == expected
            continue
        digits = len(str(expected).split(".")[1])
        assert round(float(row[field]), digits) == expected, field


@skip_without_raw
def test_retained_label_hash(
    real_tables: dict[str, pd.DataFrame], features: pd.DataFrame
) -> None:
    labels = features.set_index("feature_id")["source_label"]
    kept = sel.retained_ids(real_tables["selection"])
    payload = "\n".join(labels[name] for name in kept).encode("utf-8")
    assert hashlib.sha256(payload).hexdigest() == SNAPSHOT["retained_label_sha256"]


def test_rms_is_median_then_square() -> None:
    assert sel.rms(pd.Series([3.0, -4.0])) == pytest.approx(math.sqrt(12.5))
    assert sel.rms(pd.Series([0.0, 0.0])) == 0.0


def test_synthetic_structure(
    synthetic_wells: pd.DataFrame, features: pd.DataFrame
) -> None:
    tables = sel.recompute(synthetic_wells, features)
    assert len(tables["warmup"]) == 13
    assert len(tables["pairs"]) == 78
    assert tables["pairs"]["well_a"].lt(tables["pairs"]["well_b"]).all()
    assert len(sel.retained_ids(tables["selection"])) < len(features)
    assert len(tables["selection"]) == len(features)
    dmso = tables["warmup"].set_index("condition_id").loc["dmso"]
    assert dmso["count_pct_dmso"] == pytest.approx(100.0)
    assert dmso["n_wells"] == 4


def test_constant_and_low_cv_features_are_dropped(
    synthetic_wells: pd.DataFrame, features: pd.DataFrame
) -> None:
    selection = sel.fit(synthetic_wells, features).set_index("feature_id")
    assert selection.at["f002", "reason"] == "constant"
    assert selection.at["f003", "reason"] == "low_cv"
    assert selection.at["f004", "reason"] == "low_cv"
    assert selection.at["f088", "reason"] == "correlated"
    assert selection.at["f088", "conflict_id"] == "f001"
    assert abs(selection.at["f088", "pearson_r"]) > 0.95


def test_cv_threshold_passes_on_equality(
    tiny_wells: pd.DataFrame, tiny_features: pd.DataFrame
) -> None:
    """A CV exactly equal to cv_min is kept; one hair below the bar it is dropped."""
    observed = (
        sel.fit(tiny_wells, tiny_features).set_index("feature_id").at["f002", "dmso_cv"]
    )
    equal = sel.Rules(cv_min=observed)
    stricter = sel.Rules(cv_min=math.nextafter(observed, math.inf))
    assert (
        sel.fit(tiny_wells, tiny_features, rules=equal)
        .set_index("feature_id")
        .at["f002", "decision"]
        == "keep"
    )
    dropped = sel.fit(tiny_wells, tiny_features, rules=stricter).set_index("feature_id")
    assert dropped.at["f002", "decision"] == "drop"
    assert dropped.at["f002", "reason"] == "low_cv"


def test_correlation_threshold_passes_on_equality(
    tiny_wells: pd.DataFrame, tiny_features: pd.DataFrame
) -> None:
    """abs(r) exactly at abs_r_max is kept, just above it the later feature goes."""
    r = sel.pearson(tiny_wells["f003"].to_numpy(), tiny_wells["f004"].to_numpy())
    assert abs(r) == pytest.approx(0.95, abs=1e-9)
    equal = sel.fit(tiny_wells, tiny_features, rules=sel.Rules(abs_r_max=abs(r)))
    assert equal.set_index("feature_id").at["f004", "decision"] == "keep"
    lower = sel.Rules(abs_r_max=math.nextafter(abs(r), -math.inf))
    strict = sel.fit(tiny_wells, tiny_features, rules=lower).set_index("feature_id")
    assert strict.at["f004", "decision"] == "drop"
    assert strict.at["f004", "conflict_id"] == "f003"


def test_control_mean_and_sd_both_zero_stops_release(
    tiny_wells: pd.DataFrame, tiny_features: pd.DataFrame
) -> None:
    wells = tiny_wells.copy()
    wells.loc[wells["condition_id"] == "dmso", "f005"] = 0.0
    with pytest.raises(ValueError, match="f005"):
        sel.fit(wells, tiny_features)
