"""Enamine bonus · joint. Several changes in ONE treated reference well.

The original comparison (``compare.py``) lets every measurement vote alone, so
different compounds of one class can supply the three agreeing directions.
This module asks the stricter question: does a single treated reference well,
against the DMSO wells of its own plate, show the pattern of X **at once**?

Primary pattern (``triplet``): nuclear area up (x002), mean DNA intensity down
(x003) and cell area up (x006). Everything else is a check of this pattern.

Unit of observation: ``dataset + slice + plate_id + well``. Values of different
wells, compounds or doses are never combined into one pattern. Aggregation runs
bottom-up so that dependent observations are not counted as independent
evidence: wells inside a dose, doses inside a compound, compounds inside a
class. A measurement that has no comparable reference column makes the pattern
*not evaluable* (empty field); it is never counted as a contradiction.

This module describes frequencies of a pattern among annotated references. A
frequency is not the probability that X acts by that mechanism. Nothing here
chooses a class.
"""

from __future__ import annotations

from collections.abc import Iterable
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from .compare import _controlled, _load_extracts
from .read import BonusInputError

METHOD_VERSION = "joint-1"
KEY = ["class_id", "subgroup", "dataset", "ref_compound"]
UNIT = ["dataset", "slice", "plate_id", "well"]
FEATURES = ("x001", "x002", "x003", "x004", "x006")
CUTOFFS = (Fraction(1, 2), Fraction(2, 3), Fraction(3, 4))
PRIMARY_CUTOFF = Fraction(2, 3)
PRIMARY = "triplet"
SD_LEVELS = (1, 1.5, 2, 2.5, 3)
SD_TOLERANCE = 1e-9  # a z exactly at the level passes despite float rounding
COUNT_WINDOW = (-40.0, 10.0)
EDGE_SCOPES = ("applied", "not_applied")
SOURCES = ("LINCS", "JUMP")
#: pattern -> (kind, measurements the pattern needs)
PATTERNS: dict[str, tuple[str, tuple[str, ...]]] = {
    "triplet": ("primary", ("x002", "x003", "x006")),
    "with_max": ("check", ("x002", "x003", "x004", "x006")),
    "outside_pair": ("check", ("x002", "x003")),
    "outside_triplet": ("check", ("x002", "x003", "x006")),
    **{f"pair_sd_{level:g}": ("check", ("x002", "x003")) for level in SD_LEVELS},
    "count_70_100": ("descriptive", ("x001",)),
    "count_60_110": ("descriptive", ("x001",)),
    "dna_up": ("descriptive", ("x003",)),
    "max_dna_up": ("descriptive", ("x004",)),
    "small_cell": ("descriptive", ("x006",)),
}
CORE_PATTERNS = ("triplet", "with_max", "outside_pair", "outside_triplet")
OBSERVATION_COLUMNS = (
    *UNIT, "class_id", "subgroup", "ref_compound", "dose", "edge_ok", "n_control",
    *(f"pct_{name}" for name in FEATURES),
    "z_x002", "z_x003", "above_x002", "below_x003", "above_x006",
    *PATTERNS,
)  # fmt: skip
SUMMARY_COLUMNS = (
    "edge_rule", "scope", "class_id", "subgroup", "dataset", "pattern", "unit",
    "cutoff", "passed", "total", "n_compounds", "n_plates", "ci_low", "ci_high",
)  # fmt: skip
COMPOUND_COLUMNS = (
    "edge_rule", "cutoff", "dataset", "class_id", "subgroup", "ref_compound",
    "pattern", "n_obs", "n_obs_passed", "n_plates", "n_doses", "n_doses_passed",
    "passed",
)  # fmt: skip
SENSITIVITY_COLUMNS = (
    "scenario", "dataset", "class_id", "pattern", "unit", "passed", "total",
)  # fmt: skip
MAGNITUDE_FEATURES = ("x002", "x003", "x004", "x006")
MAGNITUDE_SCALES = (10, 25)
MAGNITUDE_TOP = 10
MAGNITUDE_COLUMNS = (
    "scenario", "scale", "class_id", "n_candidates", "min_distance",
    "nearest_dataset", "nearest_compound", "nearest_dose", "nearest_count_pct",
    "in_top",
)  # fmt: skip
DISCRIMINATION_COLUMNS = (
    "unit", "dataset", "ref_compound", "class_id", "predicted", "correct",
    "n_training_compounds",
)  # fmt: skip
RANKING_COLUMNS = (
    "rank", "class_id", "sources_with_data", "sources_with_compound_pass",
    "sources_with_dose_pass", "worst_source_share", "well_share", "wells_passed",
    "wells_total",
)  # fmt: skip
#: two-sided 1 - 19/20 interval; written as a fraction on purpose, because the
#: 4T1 reproducibility cut-off must never appear as a number in this package
INTERVAL_ALPHA = Fraction(1, 20)


# ------------------------------------------------------------------ helpers
def cutoff_label(cutoff: Fraction) -> str:
    return f"{cutoff.numerator}/{cutoff.denominator}"


def _meets(passed: int, total: int, cutoff: Fraction) -> bool:
    """``passed / total >= cutoff`` without floating point."""
    return total > 0 and passed * cutoff.denominator >= total * cutoff.numerator


def clopper_pearson(passed: int, total: int) -> tuple[float, float]:
    """Exact two-sided interval for a binomial share (NaN pair when empty)."""
    if total <= 0:
        return float("nan"), float("nan")
    alpha = float(INTERVAL_ALPHA)
    low = 0.0 if passed == 0 else stats.beta.ppf(alpha / 2, passed, total - passed + 1)
    high = (
        1.0
        if passed == total
        else stats.beta.ppf(1 - alpha / 2, passed + 1, total - passed)
    )
    return float(low), float(high)


def _plan_mapping(measurements: pd.DataFrame) -> dict[str, dict[str, str]]:
    """``{dataset: {reference column: x feature}}`` for comparable measurements."""
    usable = measurements[
        (measurements["match"] != "unmapped") & (measurements["ref_feature"] != "")
    ]
    mapping: dict[str, dict[str, str]] = {}
    for dataset, group in usable.groupby("dataset", sort=False):
        pairs = dict(zip(group["ref_feature"], group["feature_id"], strict=True))
        if len(set(pairs.values())) != len(pairs):
            raise BonusInputError(f"{dataset}: two reference columns for one feature")
        mapping[str(dataset)] = {
            column: feature for column, feature in pairs.items() if feature in FEATURES
        }
    return mapping


def _labels(compounds: pd.DataFrame) -> pd.DataFrame:
    labels = compounds[KEY].drop_duplicates()
    if labels.duplicated(["dataset", "ref_compound"]).any():
        raise BonusInputError("a reference compound has two class labels")
    return labels


# ------------------------------------------------------------- observations
def _plate_observations(frame: pd.DataFrame, features: dict[str, str]) -> pd.DataFrame:
    control = frame[frame["role"] == "dmso"]
    treated = frame[frame["role"] == "treated"].copy()
    if len(control) < 2:
        raise BonusInputError(f"plate {frame['plate_id'].iloc[0]}: fewer than 2 DMSO")
    kept = set(_controlled(treated, control).index)
    treated["edge_ok"] = [int(index in kept) for index in treated.index]
    treated["n_control"] = len(control)
    for column, name in features.items():
        centre = float(control[column].median())
        spread = float(control[column].std(ddof=1))
        if centre <= 0 or not spread > 0:
            raise BonusInputError(
                f"invalid control of {column} on plate {frame['plate_id'].iloc[0]}"
            )
        value = treated[column]
        treated[f"pct_{name}"] = 100 * (value / centre - 1)
        treated[f"z_{name}"] = (value - float(control[column].mean())) / spread
        treated[f"above_{name}"] = (value > float(control[column].max())).astype(int)
        treated[f"below_{name}"] = (value < float(control[column].min())).astype(int)
    return treated


def evaluate_patterns(observations: pd.DataFrame) -> pd.DataFrame:
    """Add the 0/1 pattern columns; NaN where a needed measurement is missing."""
    frame = observations.copy()

    def has(*names: str) -> pd.Series:
        columns = [f"pct_{name}" for name in names]
        if not all(column in frame for column in columns):
            return pd.Series(False, index=frame.index)
        return frame[columns].notna().all(axis=1)

    def column(name: str) -> pd.Series:
        return frame.get(name, pd.Series(np.nan, index=frame.index))

    up2, down3, up6 = (column("pct_x002") > 0, column("pct_x003") < 0,
                       column("pct_x006") > 0)  # fmt: skip
    truth = {
        "triplet": up2 & down3 & up6,
        "with_max": up2 & down3 & up6 & (column("pct_x004") < 0),
        "outside_pair": (column("above_x002") == 1) & (column("below_x003") == 1),
        "outside_triplet": (column("above_x002") == 1)
        & (column("below_x003") == 1)
        & (column("above_x006") == 1),
        "count_70_100": column("pct_x001").between(-30, 0),
        "count_60_110": column("pct_x001").between(*COUNT_WINDOW),
        "dna_up": column("pct_x003") > 0,
        "max_dna_up": column("pct_x004") > 0,
        "small_cell": column("pct_x006") < 0,
    }
    for level in SD_LEVELS:
        truth[f"pair_sd_{level:g}"] = (column("z_x002") >= level - SD_TOLERANCE) & (
            column("z_x003") <= -level + SD_TOLERANCE
        )
    for name, (_, needs) in PATTERNS.items():
        needed = has(*needs)
        if name in ("outside_pair", "outside_triplet") or name.startswith("pair_sd"):
            needed &= frame.get("z_x002", pd.Series(np.nan, index=frame.index)).notna()
        frame[name] = np.where(needed, truth[name].astype(float), np.nan)
    return frame


def reference_observations(folder: Path) -> pd.DataFrame:
    """One row per treated reference well (both edge scopes), with all patterns.

    Raises ``BonusInputError`` when the extracts cannot be trusted; returns an
    empty frame with the contract columns when no extract exists at all.
    """
    folder = Path(folder)
    compounds = pd.read_csv(folder / "compounds.csv", dtype=str, keep_default_na=False)
    measurements = pd.read_csv(
        folder / "measurements.csv", dtype=str, keep_default_na=False
    )
    labels = _labels(compounds)
    mapping = _plan_mapping(measurements)
    frames = []
    for dataset, columns in mapping.items():
        for _, extract in _load_extracts(folder / "cache", dataset):
            missing = [name for name in columns if name not in extract.columns]
            present = {c: f for c, f in columns.items() if c in extract.columns}
            if missing and not present:
                continue
            frames.append(_plate_observations(extract, present))
    if not frames:
        return pd.DataFrame(columns=list(OBSERVATION_COLUMNS))
    raw = pd.concat(frames, ignore_index=True)
    merged = raw.merge(
        labels, on=["dataset", "ref_compound"], how="left", validate="many_to_one"
    )
    if merged["class_id"].isna().any():
        unknown = sorted(set(merged.loc[merged["class_id"].isna(), "ref_compound"]))
        raise BonusInputError(f"extract compound without class label: {unknown[0]}")
    if merged.duplicated(UNIT).any():
        raise BonusInputError("duplicate reference well identity")
    merged = evaluate_patterns(merged)
    for name in OBSERVATION_COLUMNS:
        if name not in merged:
            merged[name] = np.nan
    ordered = merged[list(OBSERVATION_COLUMNS)]
    return ordered.sort_values(UNIT, kind="mergesort").reset_index(drop=True)


# ------------------------------------------------------------- aggregation
def _scope(observations: pd.DataFrame, edge_rule: str) -> pd.DataFrame:
    if edge_rule == "applied":
        return observations[observations["edge_ok"] == 1]
    if edge_rule == "not_applied":
        return observations
    raise ValueError(edge_rule)


def _plate_count(observations: pd.DataFrame) -> int:
    return len(observations.drop_duplicates(subset=UNIT[:-1]))


def compound_calls(
    observations: pd.DataFrame, patterns: Iterable[str], cutoff: Fraction
) -> pd.DataFrame:
    """Equal weight of doses, then of compounds, for one cut-off.

    A dose passes when at least ``cutoff`` of its evaluable wells show the
    pattern; a compound passes when at least ``cutoff`` of its evaluable doses
    pass. Compounds without an evaluable dose are absent (not failures).
    """
    rows = []
    for name in patterns:
        evaluable = observations[observations[name].notna()]
        for key, group in evaluable.groupby(KEY, sort=True):
            doses = []
            for _, dose_group in group.groupby("dose", sort=True):
                shown = int(dose_group[name].sum())
                doses.append(_meets(shown, len(dose_group), cutoff))
            passed = _meets(sum(doses), len(doses), cutoff)
            rows.append(
                {
                    "cutoff": cutoff_label(cutoff),
                    **dict(zip(KEY, key, strict=True)),
                    "pattern": name,
                    "n_obs": len(group),
                    "n_obs_passed": int(group[name].sum()),
                    "n_plates": _plate_count(group),
                    "n_doses": len(doses),
                    "n_doses_passed": int(sum(doses)),
                    "passed": int(passed),
                }
            )
    return pd.DataFrame.from_records(
        rows, columns=[c for c in COMPOUND_COLUMNS if c != "edge_rule"]
    )


def compound_table(observations: pd.DataFrame) -> pd.DataFrame:
    """``bonus/joint_compounds.csv``: one verdict per compound, pattern, cut-off."""
    frames = []
    for edge_rule in EDGE_SCOPES:
        scope = _scope(observations, edge_rule)
        for cutoff in CUTOFFS:
            table = compound_calls(scope, PATTERNS, cutoff)
            table.insert(0, "edge_rule", edge_rule)
            frames.append(table)
    result = pd.concat(frames, ignore_index=True)
    return (
        result.reindex(columns=list(COMPOUND_COLUMNS))
        .sort_values(
            ["edge_rule", "cutoff", "pattern", "dataset", "class_id", "ref_compound"],
            kind="mergesort",
        )
        .reset_index(drop=True)
    )


def _summary_rows(
    scope_name: str,
    edge_rule: str,
    observations: pd.DataFrame,
    calls: pd.DataFrame,
    fields: list[str],
    patterns: Iterable[str],
) -> list[dict[str, object]]:
    rows = []
    sources = ("ALL", *sorted(set(observations["dataset"])))
    plate_counts: dict[tuple, int] = {}
    for name in patterns:
        evaluable = observations[observations[name].notna()]
        for dataset in sources:
            part = (
                evaluable
                if dataset == "ALL"
                else evaluable[evaluable["dataset"] == dataset]
            )
            for key, group in part.groupby(fields, sort=True):
                values = dict(zip(fields, key if isinstance(key, tuple) else (key,),
                                  strict=True))  # fmt: skip
                class_id = values["class_id"]
                subgroup = values.get("subgroup", "")
                passed, total = int(group[name].sum()), len(group)
                low, high = clopper_pearson(passed, total)
                n_plates = _plate_count(group)
                plate_counts[name, dataset, key] = n_plates
                rows.append(
                    {
                        "edge_rule": edge_rule, "scope": scope_name,
                        "class_id": class_id, "subgroup": subgroup,
                        "dataset": dataset, "pattern": name, "unit": "well",
                        "cutoff": "", "passed": passed, "total": total,
                        "n_compounds": group["ref_compound"].nunique(),
                        "n_plates": n_plates,
                        "ci_low": low, "ci_high": high,
                    }
                )  # fmt: skip
    called = calls[calls["pattern"].isin(list(patterns))]
    for name, cutoff in called.groupby(["pattern", "cutoff"], sort=True):
        pattern, label = name
        # Compounds of different sources are never pooled: one row per source.
        for dataset in sources[1:]:
            part = cutoff[cutoff["dataset"] == dataset]
            for key, group in part.groupby(fields, sort=True):
                values = dict(zip(fields, key if isinstance(key, tuple) else (key,),
                                  strict=True))  # fmt: skip
                passed, total = int(group["passed"].sum()), len(group)
                low, high = clopper_pearson(passed, total)
                rows.append(
                    {
                        "edge_rule": edge_rule, "scope": scope_name,
                        "class_id": values["class_id"],
                        "subgroup": values.get("subgroup", ""),
                        "dataset": dataset, "pattern": pattern, "unit": "compound",
                        "cutoff": label, "passed": passed, "total": total,
                        "n_compounds": total,
                        "n_plates": plate_counts[pattern, dataset, key],
                        "ci_low": low, "ci_high": high,
                    }
                )  # fmt: skip
    return rows


def summary_table(observations: pd.DataFrame, compounds: pd.DataFrame) -> pd.DataFrame:
    """``bonus/joint_summary.csv``: counts with numerator and denominator.

    ``unit`` is ``well`` (wells that show the pattern) or ``compound`` (compounds
    that pass the equal-weight dose and compound rule at ``cutoff``). Counts of
    wells are dependent observations; compounds are the unit of replication.
    """
    rows: list[dict[str, object]] = []
    for edge_rule in EDGE_SCOPES:
        scope = _scope(observations, edge_rule)
        calls = compounds[compounds["edge_rule"] == edge_rule]
        rows += _summary_rows(
            "class", edge_rule, scope, calls, ["class_id"], list(PATTERNS)
        )
        rows += _summary_rows(
            "subgroup", edge_rule, scope, calls, ["class_id", "subgroup"],
            list(CORE_PATTERNS),
        )  # fmt: skip
    table = pd.DataFrame.from_records(rows, columns=list(SUMMARY_COLUMNS))
    return table.sort_values(
        ["edge_rule", "scope", "pattern", "unit", "cutoff", "dataset", "class_id",
         "subgroup"],
        kind="mergesort",
    ).reset_index(drop=True)  # fmt: skip


def sensitivity_table(observations: pd.DataFrame) -> pd.DataFrame:
    """``bonus/joint_sensitivity.csv``: the primary pattern under one change.

    Scenarios: ``baseline`` (edge rule, 2/3 rule), ``leave_out:<compound>``
    (the compound is removed from its class), ``count_60_110`` (only wells that
    keep 60-110 percent of the plate's DMSO count; classes without such wells
    have ``total`` 0) and the retention bins ``retention_lt30``,
    ``retention_30_60`` (and ``count_60_110`` as the middle one) and
    ``retention_gt110``: does the pattern follow the class or the cell loss?
    """
    base = _scope(observations, "applied")
    rows: list[dict[str, object]] = []

    def add(scenario: str, frame: pd.DataFrame) -> None:
        evaluable = frame[frame[PRIMARY].notna()]
        wells = evaluable.groupby(["dataset", "class_id"])[PRIMARY].agg(["sum", "size"])
        calls = compound_calls(frame, [PRIMARY], PRIMARY_CUTOFF)
        grouped = calls.groupby(["dataset", "class_id"])["passed"].agg(["sum", "size"])
        for dataset in sorted(set(observations["dataset"])):
            for class_id in sorted(set(observations["class_id"])):
                for unit, source in (("well", wells), ("compound", grouped)):
                    key = (dataset, class_id)
                    passed, total = (
                        (int(source.loc[key, "sum"]), int(source.loc[key, "size"]))
                        if key in source.index
                        else (0, 0)
                    )
                    rows.append(
                        {"scenario": scenario, "dataset": dataset,
                         "class_id": class_id, "pattern": PRIMARY, "unit": unit,
                         "passed": passed, "total": total}
                    )  # fmt: skip

    add("baseline", base)
    for (dataset, compound), _ in base.groupby(["dataset", "ref_compound"]):
        kept = base[
            ~((base["dataset"] == dataset) & (base["ref_compound"] == compound))
        ]
        add(f"leave_out:{dataset}:{compound}", kept)
    window = base[base["count_60_110"] == 1]
    add("count_60_110", window)
    # retention bins: share of the plate's DMSO count kept by the treated well
    retained = 100 + base["pct_x001"]
    add("retention_lt30", base[retained < 30])
    add("retention_30_60", base[(retained >= 30) & (retained < 60)])
    add("retention_gt110", base[retained > 110])
    table = pd.DataFrame.from_records(rows, columns=list(SENSITIVITY_COLUMNS))
    return table.reset_index(drop=True)


def ranking_table(summary: pd.DataFrame, compounds: pd.DataFrame) -> pd.DataFrame:
    """``bonus/joint_ranking.csv``: classes ordered by the primary pattern.

    The order is lexicographic and written out so that nobody has to trust it:
    (1) in how many sources at least one compound passes the equal-weight rule
    (2) in how many sources at least one dose of a compound passes, (3) the
    lowest share of passing compounds over the sources that have data, (4) the
    share of wells with the pattern over both sources. Equal keys share a rank.
    The order was fixed after the first reading of the numbers; it describes
    agreement with the pattern and is not a probability of a class.
    """
    calls = compounds[
        (compounds["edge_rule"] == "applied")
        & (compounds["pattern"] == PRIMARY)
        & (compounds["cutoff"] == cutoff_label(PRIMARY_CUTOFF))
    ]
    wells = summary[
        (summary["edge_rule"] == "applied")
        & (summary["scope"] == "class")
        & (summary["pattern"] == PRIMARY)
        & (summary["unit"] == "well")
        & (summary["dataset"] == "ALL")
    ].set_index("class_id")
    rows = []
    for class_id, group in calls.groupby("class_id"):
        per_source = group.groupby("dataset").agg(
            passed=("passed", "sum"),
            total=("passed", "size"),
            doses=("n_doses_passed", "sum"),
        )
        shares = [
            Fraction(int(r.passed), int(r.total)) for r in per_source.itertuples()
        ]
        passed = int(wells.loc[class_id, "passed"]) if class_id in wells.index else 0
        total = int(wells.loc[class_id, "total"]) if class_id in wells.index else 0
        pooled = Fraction(passed, total) if total else Fraction(0)
        rows.append(
            {
                "class_id": class_id,
                "sources_with_data": len(per_source),
                "sources_with_compound_pass": int((per_source["passed"] > 0).sum()),
                "sources_with_dose_pass": int((per_source["doses"] > 0).sum()),
                "worst_source_share": float(min(shares)) if shares else 0.0,
                "well_share": float(pooled),
                "wells_passed": passed,
                "wells_total": total,
                "_key": (
                    int((per_source["passed"] > 0).sum()),
                    int((per_source["doses"] > 0).sum()),
                    min(shares) if shares else Fraction(0),
                    pooled,
                ),
            }
        )
    table = pd.DataFrame(rows)
    if table.empty:
        return pd.DataFrame(columns=list(RANKING_COLUMNS))
    order = sorted(set(table["_key"]), reverse=True)
    table["rank"] = [order.index(key) + 1 for key in table["_key"]]
    table = table.drop(columns=["_key"]).sort_values(["rank", "class_id"])
    return table[list(RANKING_COLUMNS)].reset_index(drop=True)


def magnitude_table(observations: pd.DataFrame, effects: pd.DataFrame) -> pd.DataFrame:
    """``bonus/joint_magnitude.csv``: which references are nearest in SIZE.

    Exploratory, decides nothing. The signs of the primary pattern say nothing
    about how large the changes are; this table puts X at EC80 (median percent
    change of x002, x003, x004, x006) next to every treated reference well and
    reports, per class, the smallest Euclidean distance in units of ``scale``
    percentage points, the well that attains it and how many of the
    ``MAGNITUDE_TOP`` nearest wells belong to the class. ``count_60_110`` keeps
    only wells that retain 60-110 percent of the plate's DMSO count.
    """
    target = effects[effects["ec"] == "EC80"].set_index("feature_id")["median_pct"]
    vector = target.reindex(list(MAGNITUDE_FEATURES)).astype(float).to_numpy()
    base = _scope(observations, "applied")
    rows = []
    for scenario, frame in (
        ("all", base),
        ("count_60_110", base[base["count_60_110"] == 1]),
    ):
        wells = frame.dropna(subset=[f"pct_{n}" for n in MAGNITUDE_FEATURES])
        values = wells[[f"pct_{n}" for n in MAGNITUDE_FEATURES]].to_numpy(float)
        for scale in MAGNITUDE_SCALES:
            distance = np.sqrt((((values - vector) / scale) ** 2).sum(axis=1))
            ranked = wells.assign(distance=distance).sort_values(
                ["distance", *UNIT], kind="mergesort"
            )
            top = set(ranked.head(MAGNITUDE_TOP).index)
            for class_id in sorted(set(base["class_id"])):
                part = ranked[ranked["class_id"] == class_id]
                best = part.iloc[0] if len(part) else None
                rows.append(
                    {
                        "scenario": scenario,
                        "scale": scale,
                        "class_id": class_id,
                        "n_candidates": len(part),
                        "min_distance": float(best["distance"])
                        if best is not None
                        else np.nan,
                        "nearest_dataset": best["dataset"] if best is not None else "",
                        "nearest_compound": best["ref_compound"]
                        if best is not None
                        else "",
                        "nearest_dose": best["dose"] if best is not None else "",
                        "nearest_count_pct": 100 + float(best["pct_x001"])
                        if best is not None
                        else np.nan,
                        "in_top": len(top & set(part.index)),
                    }
                )
    return pd.DataFrame.from_records(rows, columns=list(MAGNITUDE_COLUMNS))


def _sign_vectors(base: pd.DataFrame) -> pd.DataFrame:
    """Per compound: share of wells with each sign of X, doses weighted equally."""
    wanted = {"pct_x002": 1, "pct_x003": -1, "pct_x004": -1, "pct_x006": 1}
    rows = []
    for key, group in base.groupby(KEY, sort=True):
        shares = {}
        for column, direction in wanted.items():
            values = group.dropna(subset=[column])
            per_dose = (values[column] * direction > 0).groupby(values["dose"]).mean()
            shares[column] = float(per_dose.mean()) if len(per_dose) else np.nan
        rows.append({**dict(zip(KEY, key, strict=True)), **shares})
    return pd.DataFrame(rows).dropna()


def discrimination_table(
    observations: pd.DataFrame, effects: pd.DataFrame
) -> pd.DataFrame:
    """``bonus/joint_discrimination.csv``: can known compounds be told apart?

    Leave-one-compound-out nearest centroid on four sign shares per compound
    (the whole substance, all its doses, plates and sources, leaves training, so nothing
    leaks between doses or plates of one compound). With about twenty compounds
    in five classes this is a check of how little the signs identify a class,
    not a classifier of X: the ``X`` row only reports which centroid the sign of
    X at EC80 is closest to and carries no ``correct`` value.
    """
    vectors = _sign_vectors(_scope(observations, "applied"))
    columns = ["pct_x002", "pct_x003", "pct_x004", "pct_x006"]
    rows = []

    def centroid(train: pd.DataFrame) -> dict[str, np.ndarray]:
        return {
            klass: group[columns].to_numpy(float).mean(axis=0)
            for klass, group in train.groupby("class_id")
        }

    def nearest(point: np.ndarray, centres: dict[str, np.ndarray]) -> str:
        return min(
            sorted(centres), key=lambda k: float(np.linalg.norm(centres[k] - point))
        )

    for index, row in vectors.iterrows():
        train = vectors.drop(index)
        # the same substance measured in the other source is left out as well
        train = train[train["ref_compound"] != row["ref_compound"]]
        predicted = nearest(row[columns].to_numpy(float), centroid(train))
        rows.append(
            {"unit": "compound", "dataset": row["dataset"],
             "ref_compound": row["ref_compound"], "class_id": row["class_id"],
             "predicted": predicted,
             "correct": int(predicted == row["class_id"]),
             "n_training_compounds": len(train)}
        )  # fmt: skip
    target = effects[effects["ec"] == "EC80"].set_index("feature_id")["median_pct"]
    point = np.array(
        [float(target[n] * d > 0) for n, d in
         (("x002", 1), ("x003", -1), ("x004", -1), ("x006", 1))]
    )  # fmt: skip
    rows.append(
        {"unit": "x_ec80", "dataset": "", "ref_compound": "X", "class_id": "",
         "predicted": nearest(point, centroid(vectors)), "correct": "",
         "n_training_compounds": len(vectors)}
    )  # fmt: skip
    return pd.DataFrame.from_records(rows, columns=list(DISCRIMINATION_COLUMNS))


# ---------------------------------------------------------------- the whole
def joint_tables(folder: Path, effects: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Every joint table of one analysis, ready to be written by the stage."""
    observations = reference_observations(folder)
    if observations.empty:
        raise BonusInputError("no reference observations")
    compounds = compound_table(observations)
    summary = summary_table(observations, compounds)
    return {
        "joint_observations": observations,
        "joint_compounds": compounds,
        "joint_summary": summary,
        "joint_sensitivity": sensitivity_table(observations),
        "joint_ranking": ranking_table(summary, compounds),
        "joint_magnitude": magnitude_table(observations, effects),
        "joint_discrimination": discrimination_table(observations, effects),
    }
