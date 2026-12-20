"""Enamine bonus · compare. Direction of X against annotated reference compounds.

Only signs are compared, and every sign is taken against the control of the
same plate: the treated median of one dose minus the DMSO median of that plate.
Full vectors of different platforms and cell lines are never correlated.

Rules (fixed in ``docs/biology/bonus_methodology.md`` before X was read):

* a compound has a stable sign when one non-flat direction covers at least two
  thirds of its plate × dose pairs, otherwise it is ``mixed``;
* a subgroup is ``mixed`` when its compounds point in opposite directions;
* a class conflicts with X inside a source only when every subgroup with data
  conflicts, so one agreeing subgroup protects the class;
* sources that disagree with each other give ``mixed``, never ``conflict``.

Added on 19.12.2026, after the first comparison showed noise counted as a sign
(methodology, section 10). A shift of X is evidence only when

* all three replicates lie on the same side of the control median,
* the median shift is at least ``MIN_ABS_Z`` control standard deviations, and
* every replicate lies outside the minimum to maximum range of the DMSO wells.

Otherwise the row is ``mixed``: neither support nor contradiction.

Added on 19.12.2026, after edge wells were found to carry a plate artefact
(methodology, section 11). A treated reference well on an outer row or column
is used only when the same plate has a DMSO well on that same edge; a corner
well needs both. Wells that fail give ``excluded`` rows, never a sign.

``reference_dilution`` and ``x_dilution`` are exploratory (section 12): they
describe how DNA intensity changes as the nucleus grows and decide nothing.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import numpy as np
import pandas as pd

from .read import BonusInputError

SIGN_COLUMNS = (
    "ref_id", "plate_id", "delta", "direction", "n_treated", "n_control",
    "source_sha256", "review_status",
)  # fmt: skip
EVIDENCE_COLUMNS = (
    "class_id", "ec", "feature_id", "x_delta", "x_sign", "ref_ids", "ref_sign",
    "relation", "contradiction", "count_context", "alternative", "limitation",
)  # fmt: skip
STABLE_NUMERATOR = 2
STABLE_DENOMINATOR = 3
TIE_TOLERANCE = 1e-12
MIN_ABS_Z = 1.0
FULL_REPLICATES = 3
CONTROL = "dmso"
REPLICATE_COLUMNS = ("raw_1", "raw_2", "raw_3")
DECIDED = ("support", "conflict")
LIST_SEPARATOR = "|"
OPPOSITE = {"up": "down", "down": "up"}
CROSS_LINE = "reference cell lines differ from MDA-MB-231"
EDGE_ROWS = ("A", "P")
EDGE_COLUMNS = (1, 24)
EXCLUDED_EDGE = "excluded: edge well without a DMSO control on the same plate edge"
REF_AREA = "Nuclei_AreaShape_Area"
REF_INTENSITY = "Nuclei_Intensity_MeanIntensity_DNA"
X_AREA = "x002"
X_INTENSITY = "x003"
MIN_AREA_SHIFT = 0.3
DILUTION_COLUMNS = (
    "dataset", "class_id", "subgroup", "ref_compound", "plate_id", "dose",
    "area_log2fc", "intensity_log2fc", "ratio",
)  # fmt: skip


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _direction(delta: float) -> str:
    if abs(delta) <= TIE_TOLERANCE:
        return "flat"
    return "up" if delta > 0 else "down"


def _load_extracts(cache: Path, dataset: str) -> list[tuple[str, pd.DataFrame]]:
    folder = Path(cache) / dataset
    if not folder.is_dir():
        return []
    extracts = []
    for path in sorted(folder.glob("*.csv")):
        frame = pd.read_csv(path, dtype={"dose": str, "ref_compound": str, "well": str})
        required = {
            "dataset",
            "slice",
            "plate_id",
            "well",
            "role",
            "ref_compound",
            "dose",
        }
        if not required <= set(frame) or frame.empty:
            raise BonusInputError(f"invalid extract schema: {path.name}")
        if (
            set(frame["dataset"]) != {dataset}
            or frame["plate_id"].nunique() != 1
            or frame["plate_id"].isna().any()
            or str(frame["plate_id"].iloc[0]) != path.stem.split("__", 1)[0]
            or frame["slice"].isna().any()
            or not frame["well"]
            .map(
                lambda w: (
                    isinstance(w, str)
                    and re.fullmatch(r"[A-P](?:0[1-9]|1[0-9]|2[0-4])", w) is not None
                )
            )
            .all()
            or frame["well"].duplicated().any()
            or not set(frame["role"]) <= {"dmso", "treated"}
        ):
            raise BonusInputError(f"invalid extract metadata: {path.name}")
        if not {"dmso", "treated"} <= set(frame["role"]):
            raise BonusInputError(f"extract lacks treatment or controls: {path.name}")
        treated = frame["role"] == "treated"
        if frame.loc[treated, ["dose", "ref_compound"]].isna().any().any():
            raise BonusInputError(f"missing treatment identifiers: {path.name}")
        numeric = frame.drop(columns=list(required)).apply(
            pd.to_numeric, errors="raise"
        )
        if not np.isfinite(numeric.to_numpy()).all():
            raise BonusInputError(f"non-finite measurements: {path.name}")
        frame[numeric.columns] = numeric
        extracts.append((_sha256(path), frame.fillna({"dose": "", "ref_compound": ""})))
    return extracts


def _unavailable(ref_id: str, reason: str) -> dict[str, object]:
    return {
        "ref_id": ref_id, "plate_id": "", "delta": float("nan"), "direction": "",
        "n_treated": 0, "n_control": 0, "source_sha256": "",
        "review_status": f"unavailable: {reason}",
    }  # fmt: skip


def _edges(well: str) -> frozenset[str]:
    """Outer edges of a 384-well plate that the well touches."""
    row, column = well[0].upper(), int(well[1:])
    edges = {f"row {row}"} if row in EDGE_ROWS else set()
    if column in EDGE_COLUMNS:
        edges.add(f"column {column}")
    return frozenset(edges)


def _controlled(treated: pd.DataFrame, control: pd.DataFrame) -> pd.DataFrame:
    """Treated wells whose every outer edge also holds a control well."""
    covered: frozenset[str] = frozenset().union(
        *(_edges(well) for well in control["well"])
    )
    keep = [_edges(well) <= covered for well in treated["well"]]
    return treated[keep]


def _plate_sign(ref: pd.Series, digest: str, frame: pd.DataFrame) -> dict | None:
    column = ref["ref_feature"]
    treated = frame[
        (frame["role"] == "treated")
        & (frame["ref_compound"] == ref["ref_compound"])
        & (frame["dose"] == ref["dose"])
    ]
    if treated.empty:
        return None
    if (
        "; " in ref["version"]
        and str(treated["slice"].iloc[0]) != ref["version"].rsplit("; ", 1)[-1]
    ):
        raise BonusInputError(f"reference slice mismatch for {ref['ref_id']}")
    plate = str(treated["plate_id"].iloc[0])
    if column not in frame.columns:
        return _unavailable(ref["ref_id"], f"{column} missing on plate {plate}") | {
            "plate_id": plate
        }
    control = frame[
        (frame["role"] == "dmso") & (frame["plate_id"].astype(str) == plate)
    ]
    treated = _controlled(treated, control)
    if treated.empty:
        return _unavailable(ref["ref_id"], "") | {
            "plate_id": plate, "review_status": EXCLUDED_EDGE
        }  # fmt: skip
    treated_values = treated[column].dropna()
    control_values = control[column].dropna()
    if treated_values.empty or control_values.empty:
        return _unavailable(ref["ref_id"], f"{column} empty on plate {plate}") | {
            "plate_id": plate
        }
    delta = float(treated_values.median() - control_values.median())
    return {
        "ref_id": ref["ref_id"], "plate_id": plate, "delta": delta,
        "direction": _direction(delta), "n_treated": len(treated_values),
        "n_control": len(control_values), "source_sha256": digest,
        "review_status": "computed",
    }  # fmt: skip


def reference_signs(plan: pd.DataFrame, cache: Path) -> pd.DataFrame:
    """Return ``bonus/reference_signs.csv``: one row per reference and plate."""
    mapped = plan[plan["match"] != "unmapped"]
    extracts = {d: _load_extracts(cache, d) for d in mapped["dataset"].unique()}
    rows = []
    for _, ref in mapped.iterrows():
        found = [
            row
            for digest, frame in extracts[ref["dataset"]]
            if (row := _plate_sign(ref, digest, frame)) is not None
        ]
        rows += found or [
            _unavailable(ref["ref_id"], "no extract for compound and dose")
        ]
    signs = pd.DataFrame.from_records(rows, columns=list(SIGN_COLUMNS))
    if signs.duplicated(["ref_id", "plate_id"]).any():
        raise BonusInputError("duplicate reference + plate keys")
    return signs


def _stable(directions: list[str]) -> str:
    """Sign of one compound over its plate × dose pairs, or mixed, or none."""
    if not directions:
        return "none"
    for sign in ("up", "down"):
        if (
            directions.count(sign) * STABLE_DENOMINATOR
            >= len(directions) * STABLE_NUMERATOR
        ):
            return sign
    return "mixed"


def _subgroup_sign(compound_signs: list[str]) -> str:
    known = [sign for sign in compound_signs if sign != "none"]
    if not known:
        return "none"
    stable = {sign for sign in known if sign in OPPOSITE}
    if len(stable) == 1:
        return stable.pop()
    return "mixed"


def _relation(x_sign: str, ref_signs: list[str]) -> str:
    """Relation of X to one source, given the signs of the class subgroups."""
    known = [sign for sign in ref_signs if sign != "none"]
    if not known:
        return "none"
    if x_sign not in OPPOSITE:
        return "mixed"
    if x_sign in known:
        return "support"
    if all(sign == OPPOSITE[x_sign] for sign in known):
        return "conflict"
    return "mixed"


def _combine(relations: list[str]) -> str:
    known = [relation for relation in relations if relation != "none"]
    if not known:
        return "unmapped"
    if len(set(known)) == 1:
        return known[0]
    return "mixed"


def _class_signs(
    refs: pd.DataFrame, signs: pd.DataFrame, compounds: pd.DataFrame
) -> dict[str, dict[str, str]]:
    """``{dataset: {subgroup: sign}}`` for one class and one measurement."""
    computed = signs[signs["review_status"] == "computed"]
    result: dict[str, dict[str, str]] = {}
    for dataset, group in refs.groupby("dataset", sort=False):
        chosen = compounds[compounds["dataset"] == dataset]
        subgroup_of = dict(
            zip(chosen["ref_compound"], chosen["subgroup"], strict=False)
        )
        per_subgroup: dict[str, list[str]] = {}
        for compound, compound_refs in group.groupby("ref_compound", sort=False):
            hits = computed[computed["ref_id"].isin(compound_refs["ref_id"])]
            sign = _stable(hits["direction"].tolist())
            per_subgroup.setdefault(subgroup_of.get(compound, compound), []).append(
                sign
            )
        result[dataset] = {name: _subgroup_sign(v) for name, v in per_subgroup.items()}
    return result


def _describe(class_signs: dict[str, dict[str, str]]) -> str:
    parts = [
        f"{dataset}: " + ", ".join(f"{name}={sign}" for name, sign in subgroups.items())
        for dataset, subgroups in class_signs.items()
    ]
    return "; ".join(parts)


def _count_context(counts: pd.DataFrame, ec: str) -> str:
    row = counts[counts["condition_id"] == f"x_{ec.lower()}"]
    if row.empty:
        return ""
    return f"nuclei {float(row['nuclei_pct_dmso'].iloc[0]):.1f}% of DMSO at {ec}"


def control_range(
    wells: pd.DataFrame, features: tuple[str, ...]
) -> dict[str, tuple[float, float]]:
    """Minimum and maximum of every measurement over the DMSO wells."""
    control = wells[wells["condition_id"] == CONTROL]
    return {
        name: (float(control[name].min()), float(control[name].max()))
        for name in features
    }


def _weakness(
    profile: pd.Series, limits: tuple[float, float] | None, min_abs_z: float
) -> str:
    """Why the shift of X is not evidence, or an empty string when it is."""
    sign = profile["direction"]
    if sign not in OPPOSITE:
        return ""
    same = int(profile["n_same"])
    if same < FULL_REPLICATES:
        return f"X sign not counted: only {same} of 3 replicates on this side"
    z = pd.to_numeric(profile["median_z"], errors="coerce")
    if pd.isna(z) or abs(z) < min_abs_z:
        return f"X sign not counted: median shift below {min_abs_z:g} control SD"
    if limits is not None:
        values = [float(profile[name]) for name in REPLICATE_COLUMNS]
        low, high = limits
        clear = (
            all(v > high for v in values)
            if sign == "up"
            else all(v < low for v in values)
        )
        if not clear:
            return "X sign not counted: a replicate lies inside the DMSO control range"
    return ""


def _limitation(
    refs: pd.DataFrame, profile: pd.Series, relation: str, weak: str
) -> str:
    notes = [weak] if weak else []
    if refs.empty:
        return "no comparable reference measurement; absence is not a contradiction"
    if (refs["match"] == "approximate").any():
        notes.append("approximate match: " + refs["reason"].iloc[0])
    if relation == "unmapped":
        notes.append("no reference data for this class and measurement")
    notes.append(CROSS_LINE)
    return "; ".join(notes)


def _evidence_row(
    class_id: str, profile: pd.Series, refs: pd.DataFrame, signs: pd.DataFrame,
    counts: pd.DataFrame, compounds: pd.DataFrame, weak: str,
) -> dict[str, object]:  # fmt: skip
    x_sign = profile["direction"]
    participating = refs[
        refs["ref_id"].isin(signs.loc[signs["review_status"] == "computed", "ref_id"])
    ]
    class_signs = _class_signs(refs, signs, compounds) if not refs.empty else {}
    relation = _combine(
        [_relation(x_sign, list(sub.values())) for sub in class_signs.values()]
    )
    if weak and relation in DECIDED:
        relation = "mixed"
    contradiction = ""
    if relation == "conflict":
        contradiction = (
            f"X {x_sign} at {profile['ec']} (delta {profile['delta']:.6g}; replicates "
            f"{profile['raw_1']:.6g}, {profile['raw_2']:.6g}, {profile['raw_3']:.6g}; "
            f"{int(profile['n_same'])}/3 on this side) against references "
            f"{_describe(class_signs)}"
        )
    return {
        "class_id": class_id,
        "ec": profile["ec"],
        "feature_id": profile["feature_id"],
        "x_delta": profile["delta"],
        "x_sign": x_sign,
        "ref_ids": LIST_SEPARATOR.join(participating["ref_id"]),
        "ref_sign": _describe(class_signs),
        "relation": relation,
        "contradiction": contradiction,
        "count_context": _count_context(counts, profile["ec"]),
        "alternative": (
            "Directional agreement alone does not distinguish mechanism; "
            "reference dose, cell line and density differ."
            if relation in DECIDED
            else "Missing measurements or unstable signs cannot exclude this class."
        ),
        "limitation": _limitation(refs, profile, relation, weak)
        + (
            "; usable signs absent in "
            + ", ".join(sorted(set(refs["dataset"]) - set(participating["dataset"])))
            if set(refs["dataset"]) - set(participating["dataset"])
            else ""
        ),
    }


def compare_references(
    plan: pd.DataFrame,
    signs: pd.DataFrame,
    profiles: pd.DataFrame,
    *,
    counts: pd.DataFrame,
    compounds: pd.DataFrame,
    classes: tuple[str, ...],
    control_range: dict[str, tuple[float, float]] | None = None,
    min_abs_z: float = MIN_ABS_Z,
) -> pd.DataFrame:
    """Return ``bonus/evidence.csv``: one row per class, EC and measurement."""
    mapped = plan[plan["match"] != "unmapped"]
    rows = []
    for class_id in classes:
        for _, profile in profiles.iterrows():
            refs = mapped[
                (mapped["class_id"] == class_id)
                & (mapped["feature_id"] == profile["feature_id"])
            ]
            limits = (control_range or {}).get(profile["feature_id"])
            weak = _weakness(profile, limits, min_abs_z)
            rows.append(
                _evidence_row(class_id, profile, refs, signs, counts, compounds, weak)
            )
    return pd.DataFrame.from_records(rows, columns=list(EVIDENCE_COLUMNS))


def _log2_change(treated: pd.Series, control: pd.Series) -> float:
    return float(np.log2(treated.median() / control.median()))


def _plate_dilution(
    frame: pd.DataFrame, min_area_shift: float
) -> list[dict[str, object]]:
    control = frame[frame["role"] == CONTROL]
    treated = _controlled(frame[frame["role"] == "treated"], control)
    rows = []
    for (compound, dose), wells in treated.groupby(
        ["ref_compound", "dose"], sort=False
    ):
        area = _log2_change(wells[REF_AREA], control[REF_AREA])
        if not area >= min_area_shift:
            continue
        intensity = _log2_change(wells[REF_INTENSITY], control[REF_INTENSITY])
        rows.append(
            {"ref_compound": compound, "dose": dose, "area_log2fc": area,
             "intensity_log2fc": intensity, "ratio": intensity / area}
        )  # fmt: skip
    return rows


def reference_dilution(
    cache: Path, compounds: pd.DataFrame, *, min_area_shift: float = MIN_AREA_SHIFT
) -> pd.DataFrame:
    """Exploratory: DNA intensity change per unit of nuclear area change.

    One row per reference compound, plate and dose whose nucleus grew by at
    least ``min_area_shift`` (log2) against the DMSO wells of the same plate.
    A ratio near zero means DNA was gained with the area; a ratio near minus
    one means the same DNA signal is spread over a larger nucleus.
    """
    rows: list[dict[str, object]] = []
    for dataset in compounds["dataset"].unique():
        chosen = compounds[compounds["dataset"] == dataset].drop_duplicates(
            "ref_compound"
        )
        labels = chosen.set_index("ref_compound")[["class_id", "subgroup"]]
        for _, extract in _load_extracts(cache, dataset):
            if not {REF_AREA, REF_INTENSITY} <= set(extract.columns):
                continue
            for plate, frame in extract.groupby(
                extract["plate_id"].astype(str), sort=False
            ):
                for row in _plate_dilution(frame, min_area_shift):
                    if row["ref_compound"] in labels.index:
                        label = labels.loc[row["ref_compound"]].to_dict()
                        rows.append(
                            {"dataset": dataset, "plate_id": plate} | label | row
                        )
    return pd.DataFrame.from_records(rows, columns=list(DILUTION_COLUMNS))


def x_dilution(wells: pd.DataFrame, level: str = "EC80") -> pd.DataFrame:
    """Exploratory: the same ratio for every X well of one EC level."""
    control = wells[wells["condition_id"] == CONTROL]
    treated = wells[wells["ec"] == level]
    area = np.log2(treated[X_AREA] / control[X_AREA].median())
    intensity = np.log2(treated[X_INTENSITY] / control[X_INTENSITY].median())
    return pd.DataFrame(
        {
            "well": treated["well"].to_numpy(),
            "area_log2fc": area.to_numpy(),
            "intensity_log2fc": intensity.to_numpy(),
            "ratio": (intensity / area).to_numpy(),
        }
    )
