"""Enamine bonus · package. One offline stage for compound X.

``run`` reads the organiser table, writes the profile tables and the figure,
and, when the local reference extracts are present, the comparison with LINCS
and JUMP, the checked decision and the mechanism note. It never opens the
network: extracts are prepared beforehand by ``python -m enamine.bonus.fetch``.

A synthetic input gives the core tables and figure. A real input without
extracts also records unavailable comparisons. Both remain incomplete.
"""

from __future__ import annotations

import json
import tomllib
from io import StringIO
from pathlib import Path

import numpy as np
import pandas as pd

from ..pack.manifest import sha256, write_manifest
from .assessment import (
    ASSESSMENT,
    REFERENCE_COVERAGE,
    _reference_state,
    assess,
    cache_hashes,
    validate_joint_review,
    write_assessment,
)
from .compare import SIGN_COLUMNS, compare_references, control_range, reference_signs
from .decision import validate_decision
from .effects import x_effects
from .joint import METHOD_VERSION, joint_tables
from .plots import plot_x
from .profile import WELL_COLUMNS, count_summary, feature_columns, summarize
from .read import FEATURES_FILE, MAP_FILE, BonusInputError, read_bonus
from .references import DEFAULT_FOLDER, load_reference_plan
from .review import algorithm_sha256, check_proposed_review, reviewed_inputs

STAGE = "bonus"
CONTRACTS = Path("contracts")
SYNTHETIC_INPUT = "input.csv"
MOA_SOURCE = Path("docs/biology/moa.md")
FLOAT_FORMAT = "%.10g"
NO_EXTRACTS = (
    "no usable reference signs in references/cache; "
    "prepare them with python -m enamine.bonus.fetch"
)
SYNTHETIC_ONLY = "synthetic input: comparison with real references skipped"
UNRESOLVED = (
    "decision incomplete: classes without a counted contradiction remain unresolved"
)


def _source(raw_dir: Path) -> tuple[Path, bool]:
    """Return the input table and whether it is the synthetic fixture."""
    snapshot = json.loads((CONTRACTS / "snapshot.json").read_text(encoding="utf-8"))[
        STAGE
    ]
    real = Path(raw_dir) / snapshot["file"]
    if real.is_file():
        actual = sha256(real)
        if actual != snapshot["sha256"]:
            raise ValueError(
                f"Unexpected bonus CSV version: {real.name} "
                f"(expected sha256 {snapshot['sha256']}, got {actual})"
            )
        return real, False
    fixture = Path(raw_dir) / SYNTHETIC_INPUT
    if fixture.is_file():
        return fixture, True
    raise FileNotFoundError(
        f"bonus input not found in {raw_dir}: expected {snapshot['file']}"
    )


def _write(frame: pd.DataFrame, path: Path) -> None:
    frame.to_csv(path, index=False, lineterminator="\n", float_format=FLOAT_FORMAT)


def _feature_labels() -> dict[str, str]:
    table = pd.read_csv(CONTRACTS / "bonus_features.csv", dtype=str)
    return dict(zip(table["feature_id"], table["source_label"], strict=True))


JOINT_TABLES = (
    "joint_observations.csv",
    "joint_compounds.csv",
    "joint_summary.csv",
    "joint_sensitivity.csv",
    "joint_ranking.csv",
    "joint_magnitude.csv",
    "joint_discrimination.csv",
)
JOINT_REVIEW = "joint_review.csv"
JOINT_DECISION = "joint_decision.csv"
EXTENDED_V4 = "extended_v4.json"


def _reviewed_inputs(out: Path, folder: Path) -> bool:
    """An expert narrative is valid only for its explicitly reviewed inputs."""
    return reviewed_inputs(out, folder)


def _csv_text(frame: pd.DataFrame) -> pd.DataFrame:
    return pd.read_csv(
        StringIO(frame.to_csv(index=False, float_format=FLOAT_FORMAT)),
        dtype=str,
        keep_default_na=False,
    )


def _same_numbers(
    left: pd.DataFrame, right: pd.DataFrame, float_columns: tuple[str, ...] = ()
) -> bool:
    """Compare CSV text exactly except for explicitly declared floating fields."""
    if left.shape != right.shape or list(left.columns) != list(right.columns):
        return False
    for name in left.columns:
        if name not in float_columns:
            if not left[name].equals(right[name]):
                return False
            continue
        missing = right[name].eq("")
        if not left[name].eq("").equals(missing):
            return False
        one = pd.to_numeric(left.loc[~missing, name], errors="coerce")
        two = pd.to_numeric(right.loc[~missing, name], errors="coerce")
        if (
            not np.isfinite(one).all()
            or not np.isfinite(two).all()
            # The derived tables carry ten significant digits. Exact well
            # round-tripping removes loss of precision before recomputation.
            or not np.allclose(one, two, rtol=1e-8, atol=1e-10)
        ):
            return False
    return True


def verify_profile_tables(out: Path) -> pd.DataFrame:
    """Rebuild the X tables from the scoped wells with their own DMSO group."""
    wells = pd.read_csv(out / "wells.csv", dtype=str, keep_default_na=False)
    mapping = pd.read_csv(
        CONTRACTS / MAP_FILE, usecols=WELL_COLUMNS, dtype=str, keep_default_na=False
    )
    features = pd.read_csv(CONTRACTS / FEATURES_FILE, dtype=str)
    ids = features["feature_id"].tolist()
    if list(wells.columns) != [*WELL_COLUMNS, *ids]:
        raise BonusInputError("X wells differ from the measurement schema")
    if not wells[list(WELL_COLUMNS)].equals(mapping[list(WELL_COLUMNS)]):
        raise BonusInputError("X well metadata differs from the scope map")
    try:
        measurements = wells[ids].astype(float)
    except ValueError as error:
        raise BonusInputError("X wells contain a nonnumeric measurement") from error
    counts = features.loc[features["is_direct_count"] == "1", "feature_id"]
    if (
        not np.isfinite(measurements).all().all()
        or (measurements[counts] < 0).any().any()
    ):
        raise BonusInputError("X wells contain invalid measurements")
    wells = pd.concat([wells[list(WELL_COLUMNS)], measurements], axis=1)
    tables = (
        (
            "x_profiles", summarize,
            ("raw_1", "raw_2", "raw_3", "ctrl_mean", "ctrl_sd", "median_raw",
             "delta", "median_z"),
        ),
        (
            "x_counts", count_summary,
            ("nuclei_mean", "nuclei_pct_dmso", "cells_mean", "cells_pct_dmso"),
        ),
        (
            "x_effects", x_effects,
            ("median_pct", "min_pct", "max_pct", "mean_pct", "z", "same_column_pct",
             "paired_row_pct", "loo_min_pct", "loo_max_pct"),
        ),
    )  # fmt: skip
    for name, calculate, float_columns in tables:
        stored = pd.read_csv(out / f"{name}.csv", dtype=str, keep_default_na=False)
        if not _same_numbers(stored, _csv_text(calculate(wells)), float_columns):
            raise BonusInputError(f"{name} differs from the X wells")
    return wells


def _effects_for_joint(effects: pd.DataFrame) -> pd.DataFrame:
    """X effects after one CSV round trip, so a stage and its verifier agree."""
    return pd.read_csv(StringIO(effects.to_csv(index=False, float_format=FLOAT_FORMAT)))


def _verify_joint(out: Path, references: Path, reviewed: bool) -> None:
    present = [name for name in JOINT_TABLES if (out / name).exists()]
    if present and len(present) != len(JOINT_TABLES):
        raise BonusInputError("incomplete joint table set")
    if not present:
        if (out / JOINT_DECISION).exists():
            raise BonusInputError("joint decision without joint tables")
        return
    if not (out / "evidence.csv").exists():
        raise BonusInputError("joint tables without the reference comparison")
    if not reviewed:
        rebuilt = joint_tables(
            references, _effects_for_joint(pd.read_csv(out / "x_effects.csv"))
        )
        for name in JOINT_TABLES:
            stored = pd.read_csv(out / name, dtype=str, keep_default_na=False)
            if not stored.equals(_csv_text(rebuilt[name.removesuffix(".csv")])):
                raise BonusInputError(f"{name} differs from current local extracts")


def verify_comparison(out: Path, references: Path = DEFAULT_FOLDER) -> None:
    """Reject expert material detached from the reviewed source facts."""
    wells = verify_profile_tables(out)
    comparison = ("reference_plan.csv", "reference_signs.csv", "evidence.csv")
    present = [name for name in comparison if (out / name).exists()]
    if present and len(present) != len(comparison):
        raise BonusInputError("incomplete comparison table set")
    if present:
        plan = pd.read_csv(out / comparison[0], dtype=str, keep_default_na=False)
        expected_plan = load_reference_plan(references)
        if not plan.equals(expected_plan):
            raise BonusInputError("reference plan differs from curated mapping")
        signs = pd.read_csv(out / comparison[1], dtype=str, keep_default_na=False)
        if (
            list(signs.columns) != list(SIGN_COLUMNS)
            or signs.duplicated(["ref_id", "plate_id"]).any()
        ):
            raise BonusInputError("invalid reference sign schema or duplicate key")
        mapped = set(plan.loc[plan["match"] != "unmapped", "ref_id"])
        if set(signs["ref_id"]) != mapped:
            raise BonusInputError("reference sign keys differ from mapped plan")
        computed = signs[signs["review_status"] == "computed"]
        delta = pd.to_numeric(computed["delta"], errors="raise")
        direction = np.where(
            delta.abs() <= 1e-12, "flat", np.where(delta > 0, "up", "down")
        )
        if (
            not np.isfinite(delta).all()
            or not (computed["direction"] == direction).all()
            or not computed["source_sha256"].str.fullmatch(r"[0-9a-f]{64}").all()
            or (pd.to_numeric(computed["n_treated"]) < 1).any()
            or (pd.to_numeric(computed["n_control"]) < 1).any()
        ):
            raise BonusInputError("invalid computed reference sign")
        unavailable = signs[signs["review_status"] != "computed"]
        if (
            not (unavailable["direction"] == "").all()
            or not unavailable["review_status"]
            .str.startswith(("excluded:", "unavailable:"))
            .all()
        ):
            raise BonusInputError("unavailable reference contains a sign")
        cache = references / "cache"
        # Full reviewed outputs can be independently authenticated offline.
        # Partial outputs require the actual local extracts for recomputation.
        if not _reviewed_inputs(out, references):
            rebuilt_signs = reference_signs(plan, cache)
            expected_signs = pd.read_csv(
                StringIO(rebuilt_signs.to_csv(index=False, float_format=FLOAT_FORMAT)),
                dtype=str,
                keep_default_na=False,
            )
            if not signs.equals(expected_signs):
                raise BonusInputError(
                    "reference signs differ from current local extracts"
                )
        evidence = pd.read_csv(out / comparison[2], keep_default_na=False, dtype=str)
        profiles = pd.read_csv(out / "x_profiles.csv")
        counts = pd.read_csv(out / "x_counts.csv")
        compounds = pd.read_csv(
            references / "compounds.csv", dtype=str, keep_default_na=False
        )
        rebuilt = compare_references(
            plan,
            signs,
            profiles,
            counts=counts,
            compounds=compounds,
            classes=("A", "B", "C", "D", "E"),
            control_range=control_range(wells, tuple(feature_columns(wells))),
        )
        expected_evidence = pd.read_csv(
            StringIO(rebuilt.to_csv(index=False, float_format=FLOAT_FORMAT)),
            keep_default_na=False,
            dtype=str,
        )
        if not evidence.equals(expected_evidence):
            raise BonusInputError(
                "evidence differs from computed reference signs and profiles"
            )
    reviewed = _reviewed_inputs(out, references)
    _verify_joint(out, references, reviewed)
    decision = out / "decision.csv"
    note = out / "moa.md"
    joint_decision = out / JOINT_DECISION
    if not decision.exists() == note.exists() == joint_decision.exists():
        raise BonusInputError("decision and mechanism note must travel together")
    if decision.exists():
        have = {path.name for path in out.iterdir() if path.is_file()}
        if _reference_state(out, references, have)["status"] != "complete":
            raise BonusInputError(
                "expert decision requires complete reference coverage"
            )
        if not reviewed:
            raise BonusInputError(
                "expert decision inputs differ from reviewed evidence"
            )
        verdicts = pd.read_csv(decision, dtype=str, keep_default_na=False)
        reviewed = pd.read_csv(
            references / "decision.csv", dtype=str, keep_default_na=False
        )
        if not verdicts.equals(reviewed) or sha256(note) != sha256(MOA_SOURCE):
            raise BonusInputError(
                "expert decision or mechanism note differs from reviewed source"
            )
        evidence = pd.read_csv(out / "evidence.csv", keep_default_na=False, dtype=str)
        plan = pd.read_csv(out / "reference_plan.csv", keep_default_na=False, dtype=str)
        validate_decision(evidence, verdicts, plan, classes=("A", "B", "C", "D", "E"))
        review = pd.read_csv(
            references / JOINT_REVIEW, dtype=str, keep_default_na=False
        )
        if not pd.read_csv(joint_decision, dtype=str, keep_default_na=False).equals(
            review
        ):
            raise BonusInputError("joint decision differs from reviewed source")
        validate_joint_review(
            pd.read_csv(out / "joint_summary.csv", dtype=str, keep_default_na=False),
            pd.read_csv(out / "joint_ranking.csv", dtype=str, keep_default_na=False),
            review,
            verdicts,
            classes=("A", "B", "C", "D", "E"),
        )
        ext_out = out / EXTENDED_V4
        ext_ref = references / EXTENDED_V4
        if ext_out.exists() != ext_ref.is_file():
            raise BonusInputError(
                "extended_v4.json presence differs from reviewed source"
            )
        if ext_out.exists() and sha256(ext_out) != sha256(ext_ref):
            raise BonusInputError("extended_v4.json differs from reviewed source")
    elif (out / EXTENDED_V4).exists():
        raise BonusInputError("extended_v4.json without reviewed decision")
    if (out / ASSESSMENT).exists():
        recorded = json.loads((out / ASSESSMENT).read_text(encoding="utf-8"))
        if recorded != assess(out, references, classes=("A", "B", "C", "D", "E")):
            raise BonusInputError("assessment differs from the stage tables")


def _compare(
    out: Path, wells: pd.DataFrame, profiles: pd.DataFrame, counts: pd.DataFrame,
    classes: tuple[str, ...], folder: Path, reference_inputs: dict[str, str],
) -> tuple[str, str]:  # fmt: skip
    """Write the comparison tables and return the checked decision status."""
    plan = load_reference_plan(folder)
    try:
        signs = reference_signs(plan, folder / "cache")
    except (ValueError, OSError) as error:
        return "incomplete", f"reference comparison blocked: {error}"
    compounds = pd.read_csv(folder / "compounds.csv", dtype=str, keep_default_na=False)
    evidence = compare_references(
        plan, signs, profiles, counts=counts, compounds=compounds, classes=classes,
        control_range=control_range(wells, tuple(feature_columns(wells))),
    )  # fmt: skip
    _write(plan, out / "reference_plan.csv")
    _write(signs, out / "reference_signs.csv")
    _write(evidence, out / "evidence.csv")
    if not (signs["review_status"] == "computed").any():
        return "incomplete", NO_EXTRACTS
    try:
        joint = joint_tables(folder, _effects_for_joint(x_effects(wells)))
    except BonusInputError as error:
        return "incomplete", f"joint analysis blocked: {error}"
    for name, table in joint.items():
        _write(table, out / f"{name}.csv")
    have = {"joint_observations.csv", "reference_signs.csv"}
    coverage = _reference_state(out, folder, have, reference_inputs=reference_inputs)
    if coverage["status"] != "complete":
        return "incomplete", "reference coverage incomplete; expert decision withheld"
    if not _reviewed_inputs(out, folder):
        return (
            "incomplete",
            "reference facts differ from reviewed inputs; expert decision withheld",
        )
    status, decision, review = check_proposed_review(out, folder, classes)
    _write(decision, out / "decision.csv")
    _write(review, out / JOINT_DECISION)
    (out / "moa.md").write_text(
        MOA_SOURCE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    if (folder / EXTENDED_V4).is_file():
        (out / EXTENDED_V4).write_text(
            (folder / EXTENDED_V4).read_text(encoding="utf-8"), encoding="utf-8"
        )
    return status, UNRESOLVED if status != "complete" else ""


def run(
    raw_dir: Path, out: Path, config: Path, references: Path = DEFAULT_FOLDER
) -> Path:
    """Build ``outputs/<run_id>/bonus/`` and return the path of its manifest."""
    settings = tomllib.loads(Path(config).read_text(encoding="utf-8"))
    source, synthetic = _source(Path(raw_dir))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)

    wells = read_bonus(source, CONTRACTS)
    if not synthetic:
        snapshot = json.loads((CONTRACTS / "snapshot.json").read_text())[STAGE]
        if (
            len(wells) != snapshot["scope_rows"]
            or len(feature_columns(wells)) != snapshot["feature_count"]
            or wells["condition_id"].value_counts().to_dict() != snapshot["conditions"]
        ):
            raise BonusInputError("bonus scope disagrees with pinned snapshot")
    profiles = summarize(wells)
    counts = count_summary(wells)
    wells.to_csv(out / "wells.csv", index=False, lineterminator="\n")
    _write(profiles, out / "x_profiles.csv")
    _write(counts, out / "x_counts.csv")
    _write(x_effects(wells), out / "x_effects.csv")
    plot_x(profiles, counts, out / "figures" / "x.png", labels=_feature_labels())

    folder = Path(references)
    reference_files: dict[str, str] = {}
    if not synthetic:
        for name in (
            "compounds.csv",
            "measurements.csv",
            "plan.csv",
            "feature_map.csv",
            "decision.csv",
            JOINT_REVIEW,
            "reviewed.json",
            REFERENCE_COVERAGE,
            EXTENDED_V4,
        ):
            if (folder / name).is_file():
                reference_files[name] = sha256(folder / name)
        reference_files.update(cache_hashes(folder))
        if MOA_SOURCE.is_file():
            reference_files["docs/biology/moa.md"] = sha256(MOA_SOURCE)
    classes = tuple(settings["classes"])
    warnings: list[str] = []
    status = "incomplete"
    if synthetic:
        warnings.append(SYNTHETIC_ONLY)
    else:
        status, warning = _compare(
            out, wells, profiles, counts, classes, folder, reference_files
        )
        if warning:
            warnings.append(warning)
    write_assessment(out, folder, classes=classes, reference_inputs=reference_files)
    return write_manifest(
        out,
        {
            "stage": STAGE,
            "input_sha256": sha256(source),
            "synthetic": synthetic,
            "status": status,
            "warnings": warnings,
            "reference_inputs": reference_files,
            "method_version": METHOD_VERSION,
            "algorithm_sha256": algorithm_sha256(),
        },
    )
