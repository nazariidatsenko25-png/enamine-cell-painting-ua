"""Standalone offline dashboard for one run (Person 4).

``build_demo(run_dir, out)`` reads ``main/``, ``analysis/`` and ``bonus/`` of a
single run in read-only mode, checks manifests, hashes, headers and keys, and
writes ``out/index.html`` (all data, styles and script inlined) together with
``out/manifest.json``. The page displays values that the stages already wrote.
The only numbers computed here are the descriptive ones of ``_derived_main``
(column 2 against columns 3-5, correlation of RMS with nuclei count, correlation
between median profiles, size of the control-sensitivity shift); each names its
source table. Nothing is computed in the browser.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import json
import math
import re
import statistics
from pathlib import Path

from scipy import stats

from ..bonus.assessment import validate_reason
from ..bonus.read import BonusInputError
from ..pack.manifest import write_manifest

ROOT = Path(__file__).resolve().parents[3]
CONTRACTS = ROOT / "contracts"
TEMPLATE = ROOT / "frontend" / "src"
INTERPRETATION = ROOT / "docs" / "biology" / "biological_interpretation.md"

COMPOUNDS = ["piperine", "cmpd1", "cmpd2", "cmpd3"]
METHODS = ["count", "full", "no_counts"]
ECS = ["EC20", "EC50", "EC90"]
CONTROLS = ["B02", "B03", "B04", "B05"]
CHANNELS = ["wv1", "wv2", "wv3", "wv4", "wv5"]
BONUS_ECS = ["EC20", "EC50", "EC80"]
VERDICTS = {"selected", "rejected", "unresolved"}
FIGURES = ["dose", "profiles", "overlap", "validation", "x"]
# subsets under frontend/src/fonts (SIL OFL 1.1, see OFL-*.txt there): family, weight, file
FONTS = [
    ("Onest", 400, "onest-400.woff2"),
    ("Onest", 500, "onest-500.woff2"),
    ("Onest", 600, "onest-600.woff2"),
    ("Onest", 700, "onest-700.woff2"),
    ("JetBrains Mono", 400, "jbmono-400.woff2"),
    ("JetBrains Mono", 500, "jbmono-500.woff2"),
    ("JetBrains Mono", 700, "jbmono-700.woff2"),
]


class BuildError(ValueError):
    """Input run cannot be shown without misleading the audience."""


# ---------------------------------------------------------------- primitives
def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _schema() -> dict[str, list[str]]:
    return json.loads((CONTRACTS / "io.json").read_text(encoding="utf-8"))["csv"]


def _read_csv(path: Path) -> tuple[list[str], list[dict]]:
    if not path.is_file():
        raise BuildError(f"missing file: {path}")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, None)
        if not header:
            raise BuildError(f"empty header: {path}")
        if len(set(header)) != len(header):
            raise BuildError(f"duplicate column in header: {path}")
        rows = []
        for line in reader:
            if not line:
                continue
            if len(line) != len(header):
                raise BuildError(f"row width differs from header: {path}")
            rows.append(dict(zip(header, line)))
    return header, rows


def _table(stage: Stage, name: str, schema: dict) -> list[dict]:
    path = stage.file(name)
    header, rows = _read_csv(path)
    expected = schema[f"{stage.name}/{name}"]
    if header != expected:
        missing = [c for c in expected if c not in header]
        raise BuildError(f"header mismatch in {stage.name}/{name}: missing {missing}")
    return rows


def num(value: str, where: str = "") -> float | None:
    """Empty field is NA (None). Never turn NA into zero."""
    if value is None or value == "":
        return None
    try:
        out = float(value)
    except ValueError as exc:
        raise BuildError(f"not a number {value!r} {where}") from exc
    if not math.isfinite(out):
        raise BuildError(f"non-finite value {value!r} {where}")
    return out


def _int(value: str, where: str = "") -> int | None:
    out = num(value, where)
    if out is None:
        return None
    if out != int(out):
        raise BuildError(f"not an integer {value!r} {where}")
    return int(out)


def _bool01(value: str, where: str = "") -> bool:
    if value not in ("0", "1"):
        raise BuildError(f"boolean must be 0/1, got {value!r} {where}")
    return value == "1"


def _unique(rows: list[dict], keys: tuple[str, ...], where: str) -> dict:
    out = {}
    for row in rows:
        key = tuple(row[k] for k in keys)
        if key in out:
            raise BuildError(f"duplicate key {key} in {where}")
        out[key] = row
    return out


def _slug(value: str, where: str) -> str:
    """Accept compound slug or plate-map label, return the slug."""
    if value in COMPOUNDS:
        return value
    label = value.lower().replace(" ", "")
    if label in COMPOUNDS:
        return label
    raise BuildError(f"unknown compound {value!r} in {where}")


# ----------------------------------------------------------------- manifests
class Stage:
    def __init__(self, run_dir: Path, name: str):
        self.name = name
        self.dir = run_dir / name
        path = self.dir / "manifest.json"
        if not path.is_file():
            raise BuildError(f"missing manifest: {name}/manifest.json")
        try:
            self.info = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise BuildError(f"invalid manifest {name}/manifest.json: {exc}") from exc
        self.manifest_sha256 = _sha256(path)
        self.artifacts = {a.get("path"): a for a in self.info.get("artifacts", [])}
        self.used: dict[str, str] = {}

    def has(self, name: str) -> bool:
        return name in self.artifacts and (self.dir / name).is_file()

    def file(self, name: str) -> Path:
        path = self.dir / name
        if path.is_symlink():
            raise BuildError(f"linked artifact not allowed: {self.name}/{name}")
        if not path.is_file():
            raise BuildError(f"missing file: {self.name}/{name}")
        if name not in self.artifacts:
            raise BuildError(f"{self.name}/{name} is not listed in manifest")
        actual = _sha256(path)
        if self.artifacts[name].get("sha256") != actual:
            raise BuildError(f"sha256 mismatch for {self.name}/{name}")
        self.used[name] = actual
        return path


def _stages(run_dir: Path) -> dict[str, Stage]:
    if not (run_dir / "main").is_dir():
        raise BuildError(f"run has no main/: {run_dir}")
    stages = {"main": Stage(run_dir, "main")}
    for name in ("analysis", "bonus"):
        if (run_dir / name).exists():
            stages[name] = Stage(run_dir, name)
    for stage in stages.values():
        rid = stage.info.get("run_id")
        if rid != run_dir.name:
            raise BuildError(
                f"run_id {rid!r} in {stage.name}/manifest.json differs from run "
                f"directory {run_dir.name!r}"
            )
    main_flag = stages["main"].info.get("synthetic")
    if not isinstance(main_flag, bool):
        raise BuildError("main/manifest.json must declare synthetic: true/false")
    for stage in stages.values():
        flag = stage.info.get("synthetic", main_flag)
        if flag is not main_flag:
            raise BuildError(
                f"synthetic flag of {stage.name} ({flag}) differs from main "
                f"({main_flag}): synthetic and real results cannot be mixed"
            )
    return stages


# -------------------------------------------------------------------- loaders
def _load_main(stage: Stage, schema: dict, mode: str) -> dict:
    plate = list(csv.DictReader((CONTRACTS / "main_map.csv").open(encoding="utf-8")))
    pmap = {r["well"]: r for r in plate}
    features = {
        r["feature_id"]: r
        for r in csv.DictReader(
            (CONTRACTS / "main_features.csv").open(encoding="utf-8")
        )
    }
    wells = _table(stage, "wells.csv", schema)
    wmap = _unique(wells, ("well",), "main/wells.csv")
    if {k[0] for k in wmap} != set(pmap):
        raise BuildError("main/wells.csv wells differ from contracts/main_map.csv")
    for (well,), row in wmap.items():
        for key in ("condition_id", "compound", "ec", "replicate"):
            if row[key] != pmap[well][key]:
                raise BuildError(f"{well}: {key} {row[key]!r} differs from plate map")
    conditions = {r["condition_id"] for r in plate}

    warm = _table(stage, "warmup.csv", schema)
    _unique(warm, ("condition_id",), "main/warmup.csv")
    if {r["condition_id"] for r in warm} != conditions:
        raise BuildError("main/warmup.csv must contain the 13 plate-map conditions")
    pairs = _table(stage, "pairs.csv", schema)
    _unique(pairs, ("condition_id", "well_a", "well_b"), "main/pairs.csv")
    by_pair: dict[str, list] = {c: [] for c in conditions}
    for r in pairs:
        if r["condition_id"] not in conditions or not r["well_a"] < r["well_b"]:
            raise BuildError(f"invalid pair row {r['condition_id']} {r['well_a']}")
        for w in (r["well_a"], r["well_b"]):
            if pmap.get(w, {}).get("condition_id") != r["condition_id"]:
                raise BuildError(f"pair well {w} not in {r['condition_id']}")
        by_pair[r["condition_id"]].append(
            {
                "well_a": r["well_a"],
                "well_b": r["well_b"],
                "r": num(r["r"], "main/pairs.csv r"),
                "reason": r["reason"],
            }
        )
    if len(pairs) != 6 * len(conditions):
        raise BuildError(f"main/pairs.csv must have {6 * len(conditions)} rows")

    p_header, prof_rows = _read_csv(stage.file("profiles.csv"))
    z_header, z_rows = _read_csv(stage.file("z_wells.csv"))
    fids = p_header[1:]
    if p_header[:1] != ["condition_id"] or z_header[:2] != ["well", "condition_id"]:
        raise BuildError("header mismatch in main/profiles.csv or main/z_wells.csv")
    if z_header[2:] != fids or not fids:
        raise BuildError(
            "main/z_wells.csv and main/profiles.csv disagree on features F"
        )
    if any(f not in features for f in fids):
        raise BuildError("unknown feature id in main/profiles.csv")
    prio = [int(features[f]["priority"]) for f in fids]
    if prio != sorted(prio):
        raise BuildError("features F must follow contract priority order")
    if mode == "real" and p_header != schema["main/profiles.csv"]:
        raise BuildError(
            "header mismatch in main/profiles.csv vs contracts/io.json (real)"
        )
    if mode == "real" and z_header != schema["main/z_wells.csv"]:
        raise BuildError(
            "header mismatch in main/z_wells.csv vs contracts/io.json (real)"
        )
    pr = _unique(prof_rows, ("condition_id",), "main/profiles.csv")
    if {k[0] for k in pr} != conditions:
        raise BuildError("main/profiles.csv must contain the 13 conditions")
    zr = _unique(z_rows, ("well",), "main/z_wells.csv")
    if {k[0] for k in zr} != set(pmap):
        raise BuildError("main/z_wells.csv must contain the 52 wells")
    for (well,), row in zr.items():
        if row["condition_id"] != pmap[well]["condition_id"]:
            raise BuildError(f"{well}: condition differs in main/z_wells.csv")

    cond_out = []
    for r in warm:
        cid = r["condition_id"]
        where = f"main/warmup.csv {cid}"
        signal = r["signal"]
        if signal not in ("signal", "weak", "unknown"):
            raise BuildError(f"unexpected signal {signal!r} in {where}")
        cond_out.append(
            {
                "condition_id": cid,
                "compound": r["compound"],
                "compound_id": "dmso" if cid == "dmso" else cid.split("_")[0],
                "ec": r["ec"],
                "n_wells": _int(r["n_wells"], where),
                "count_mean": num(r["count_mean"], where),
                "count_cv": num(r["count_cv"], where),
                "count_pct_dmso": num(r["count_pct_dmso"], where),
                "n_features": _int(r["n_features"], where),
                "rms": num(r["rms"], where),
                "median_r": num(r["median_r"], where),
                "valid_pairs": _int(r["valid_pairs"], where),
                "signal": signal,
                "reason": r["reason"],
                "pairs": sorted(by_pair[cid], key=lambda p: (p["well_a"], p["well_b"])),
                "wells": sorted(w for w in pmap if pmap[w]["condition_id"] == cid),
            }
        )
    order = {c: i for i, c in enumerate(r["condition_id"] for r in plate)}
    cond_out.sort(key=lambda c: order[c["condition_id"]])

    count_label = next(f for f in features.values() if f["feature_id"] == "f001")
    plate_out = []
    for r in plate:
        plate_out.append(
            {
                "well": r["well"],
                "row": r["row"],
                "col": int(r["col"]),
                "condition_id": r["condition_id"],
                "compound": r["compound"],
                "ec": r["ec"],
                "replicate": int(r["replicate"]),
                "count": num(
                    wmap[(r["well"],)]["f001"], f"main/wells.csv {r['well']} f001"
                ),
            }
        )
    return {
        "plate": {
            "rows": [chr(65 + i) for i in range(16)],
            "cols": 24,
            "wells": plate_out,
            "count_label": count_label["source_label"],
        },
        "conditions": cond_out,
        "F": fids,
        "features": {
            f: {
                k: features[f][k]
                for k in (
                    "source_label",
                    "object",
                    "measurement",
                    "channel",
                    "structure",
                    "is_direct_count",
                )
            }
            for f in features
        },
        "profiles": {
            k[0]: [num(v[f], f"main/profiles.csv {k[0]} {f}") for f in fids]
            for k, v in pr.items()
        },
        "z_wells": {
            k[0]: [num(v[f], f"main/z_wells.csv {k[0]} {f}") for f in fids]
            for k, v in zr.items()
        },
        "selection_steps": stage.info.get("selection_steps"),
        "n_features": stage.info.get("n_features", len(fids)),
    }


def _load_analysis(stage: Stage, schema: dict, conditions: list[dict], fids) -> dict:
    treated = [c["condition_id"] for c in conditions if c["condition_id"] != "dmso"]
    ec_of = {c["condition_id"]: c["ec"] for c in conditions}
    out: dict = {}

    dose = _table(stage, "dose.csv", schema)
    _unique(dose, ("compound",), "analysis/dose.csv")
    out["dose"] = []
    for r in dose:
        w = f"analysis/dose.csv {r['compound']}"
        out["dose"].append(
            {
                "compound": _slug(r["compound"], w),
                **{
                    k: num(r[k], w)
                    for k in ("rms20", "rms50", "rms90", "d20_50", "d50_90")
                },
                "trend": r["trend"],
                "first_signal_ec": r["first_signal_ec"],
                "interpretation": r["interpretation"],
            }
        )
    if sorted(d["compound"] for d in out["dose"]) != sorted(COMPOUNDS):
        raise BuildError("analysis/dose.csv must have the four compounds")

    drivers = _table(stage, "drivers.csv", schema)
    _unique(drivers, ("condition_id", "feature_id"), "analysis/drivers.csv")
    by_cond: dict[str, list] = {c: [] for c in treated}
    for r in drivers:
        if r["condition_id"] not in by_cond:
            raise BuildError(
                f"unknown condition {r['condition_id']} in analysis/drivers.csv"
            )
        if r["feature_id"] not in fids:
            raise BuildError(f"driver {r['feature_id']} not in selected features F")
        w = f"analysis/drivers.csv {r['condition_id']} {r['feature_id']}"
        by_cond[r["condition_id"]].append(
            {
                "feature_id": r["feature_id"],
                "rank": _int(r["rank"], w),
                "median_z": num(r["median_z"], w),
                "share": num(r["share"], w),
                "channel": r["channel"],
                "object": r["object"],
            }
        )
    for rows in by_cond.values():
        rows.sort(key=lambda d: d["rank"])
    out["drivers"] = by_cond

    channels = _table(stage, "channels.csv", schema)
    _unique(channels, ("condition_id", "channel"), "analysis/channels.csv")
    if len(channels) != 5 * len(treated):
        raise BuildError(f"analysis/channels.csv must have {5 * len(treated)} rows")
    out["channels"] = []
    for r in channels:
        w = f"analysis/channels.csv {r['condition_id']} {r['channel']}"
        if r["channel"] not in CHANNELS or r["condition_id"] not in by_cond:
            raise BuildError(f"unexpected key in {w}")
        out["channels"].append(
            {
                "condition_id": r["condition_id"],
                "channel": r["channel"],
                "n_features": _int(r["n_features"], w),
                "mean_z2": num(r["mean_z2"], w),
                "share": num(r["share"], w),
            }
        )

    overlap = _table(stage, "overlap.csv", schema)
    _unique(overlap, ("ec", "compound_a", "compound_b", "k"), "analysis/overlap.csv")
    if len(overlap) != 36:
        raise BuildError("analysis/overlap.csv must have 36 rows")
    out["overlap"] = []
    for r in overlap:
        w = f"analysis/overlap.csv {r['ec']} {r['compound_a']} {r['compound_b']} k={r['k']}"
        a, b = _slug(r["compound_a"], w), _slug(r["compound_b"], w)
        if a == b or r["ec"] not in ECS or r["k"] not in ("5", "10"):
            raise BuildError(f"invalid key in {w}")
        out["overlap"].append(
            {
                "ec": r["ec"],
                "a": a,
                "b": b,
                "k": int(r["k"]),
                "common_ids": [x for x in r["common_ids"].split("|") if x],
                "n_common": _int(r["n_common"], w),
                "n_union": _int(r["n_union"], w),
                "jaccard": num(r["jaccard"], w),
                "sign_agreement": num(r["sign_agreement"], w),
                "profile_r": num(r["profile_r"], w),
                "reason": r["reason"],
            }
        )

    out["findings"] = _table(stage, "findings.csv", schema)
    out["challenge"] = _load_challenge(stage, schema, treated, ec_of, by_cond)
    sens = _table(stage, "sensitivity.csv", schema)
    _unique(sens, ("condition_id", "omitted_well"), "analysis/sensitivity.csv")
    if {(r["condition_id"], r["omitted_well"]) for r in sens} != {
        (c, w) for c in treated for w in CONTROLS
    }:
        raise BuildError(
            "analysis/sensitivity.csv must have 12 conditions x B02-B05 = 48 rows"
        )
    rows = []
    for r in sens:
        w = f"analysis/sensitivity.csv {r['condition_id']} {r['omitted_well']}"
        valid = _bool01(r["valid"], w)
        rms = num(r["rms"], w)
        if valid and rms is None:
            raise BuildError(f"valid row without rms in {w}")
        if not valid and not r["reason"]:
            raise BuildError(f"NA row without reason in {w}")
        rows.append(
            {
                "condition_id": r["condition_id"],
                "omitted_well": r["omitted_well"],
                "rms": rms,
                "valid": valid,
                "reason": r["reason"],
            }
        )
    summary = None
    if stage.has("sensitivity_summary.json"):
        summary = json.loads(
            stage.file("sensitivity_summary.json").read_text(encoding="utf-8")
        )
        if not isinstance(summary, list) or len(summary) != 4:
            raise BuildError("analysis/sensitivity_summary.json must have four records")
        for rec in summary:
            rec["compound"] = _slug(
                str(rec.get("compound")), "sensitivity_summary.json"
            )
            vals = [rec.get(k) for k in ("unchanged", "changed", "unknown")]
            if not all(isinstance(v, int) and v >= 0 for v in vals) or sum(vals) != 4:
                raise BuildError(
                    "sensitivity_summary.json counts must be integers summing to 4"
                )
    out["sensitivity"] = {"rows": rows, "summary": summary}

    figures = {}
    for name in FIGURES[:4]:
        rel = f"figures/{name}.png"
        if stage.has(rel):
            figures[name] = base64.b64encode(stage.file(rel).read_bytes()).decode()
    out["figures"] = figures
    return out


def _tally(cases: dict) -> dict:
    """Row counts of validation.csv statuses (no statistics)."""
    per = {}
    for m in METHODS:
        st = [c[m]["status"] for c in cases.values()]
        determined = len(st) - st.count("abstain")
        per[m] = {
            "correct": st.count("correct"),
            "wrong": st.count("wrong"),
            "abstain": st.count("abstain"),
            "determined": determined,
            "total": len(st),
        }
    pair = {
        "both_correct": 0,
        "only_count": 0,
        "only_no_counts": 0,
        "both_wrong": 0,
        "any_abstain": 0,
    }
    for c in cases.values():
        a, b = c["count"]["status"], c["no_counts"]["status"]
        if "abstain" in (a, b):
            pair["any_abstain"] += 1
        elif a == b == "correct":
            pair["both_correct"] += 1
        elif a == "correct":
            pair["only_count"] += 1
        elif b == "correct":
            pair["only_no_counts"] += 1
        else:
            pair["both_wrong"] += 1
    return {"methods": per, "count_vs_no_counts": pair}


def _load_challenge(
    stage: Stage, schema: dict, treated: list[str], ec_of: dict, drivers: dict
) -> dict:
    rows = _table(stage, "validation.csv", schema)
    _unique(rows, ("method", "condition_id"), "analysis/validation.csv")
    keys = {(r["method"], r["condition_id"]) for r in rows}
    expected = {(m, c) for m in METHODS for c in treated}
    if keys != expected:
        lost = sorted(expected - keys)
        extra = sorted(keys - expected)
        raise BuildError(
            f"analysis/validation.csv must be 12 x 3: missing {lost[:3]}, extra {extra[:3]}"
        )
    cases: dict[str, dict] = {c: {} for c in treated}
    for r in rows:
        w = f"analysis/validation.csv {r['method']} {r['condition_id']}"
        truth = _slug(r["truth"], w)
        if truth != r["condition_id"].split("_")[0]:
            raise BuildError(f"truth differs from condition in {w}")
        if r["heldout_ec"] != ec_of[r["condition_id"]]:
            raise BuildError(f"heldout_ec differs from condition EC in {w}")
        status = r["status"]
        if status not in ("correct", "wrong", "abstain"):
            raise BuildError(f"unexpected status {status!r} in {w}")
        if status == "abstain":
            if r["predicted"] or not r["reason"]:
                raise BuildError(f"abstain needs empty predicted and a reason in {w}")
            predicted = None
        else:
            predicted = _slug(r["predicted"], w)
            if (predicted == truth) != (status == "correct"):
                raise BuildError(f"status contradicts predicted/truth in {w}")
        cases[r["condition_id"]][r["method"]] = {
            "predicted": predicted,
            "abstained": status == "abstain",
            "scores": [num(r[f"score_{c}"], w) for c in COMPOUNDS],
            "gap": num(r["gap"], w),
            "status": status,
            "reason": r["reason"],
            "truth": truth,
        }
    # Card order: hash of run and condition, never sorted by compound or EC.
    run_id = stage.info["run_id"]
    order = sorted(
        treated, key=lambda c: hashlib.sha256(f"{run_id}:{c}".encode()).hexdigest()
    )
    cards, reveal = [], []
    for n, cid in enumerate(order, 1):
        m = cases[cid]
        cards.append(
            {
                "n": n,
                "heldout_ec": ec_of[cid],
                "methods": {
                    k: {x: m[k][x] for x in ("predicted", "abstained", "scores", "gap")}
                    for k in METHODS
                },
            }
        )
        reveal.append(
            {
                "n": n,
                "condition_id": cid,
                "truth": m[METHODS[0]]["truth"],
                "methods": {
                    k: {"status": m[k]["status"], "reason": m[k]["reason"]}
                    for k in METHODS
                },
                "drivers": drivers.get(cid, [])[:5],
            }
        )
    payload = {"cards": reveal, "tally": _tally(cases)}
    blob = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode()).decode()
    return {"cards": cards, "reveal": blob}


# ------------------------------------------------------------------- bonus
CLASS_IDS = ("A", "B", "C", "D", "E")
SOURCES = ("LINCS", "JUMP")
EDGE_RULES = ("applied", "not_applied")
CUTOFFS = ("1/2", "2/3", "3/4")
STANCES = ("leading", "main_alternative", "disfavoured", "unresolved")
CONFIDENCES = ("low", "moderate", "high")
PRIMARY = "triplet"
PRIMARY_CUTOFF = "2/3"
JOINT_FILES = (
    "joint_observations.csv",
    "joint_compounds.csv",
    "joint_summary.csv",
    "joint_sensitivity.csv",
    "joint_ranking.csv",
    "joint_magnitude.csv",
    "joint_discrimination.csv",
)
#: errors that make the derived (hypothesis-carrying) part of the page unusable.
#: They never stop the page: the hypothesis is withheld instead.
DERIVED_ERRORS = (ValueError, KeyError, TypeError, OSError, AttributeError)
ASSESSMENT_STATES = {
    "profile": {"complete", "absent"},
    "comparison": {"done", "absent"},
    "joint_analysis": {"complete", "absent"},
}


def _keys(name: str) -> tuple[str, ...]:
    from ..pack.verify import KEYS

    return tuple(KEYS[name].split())


def _share(passed: str, total: str, where: str) -> tuple[int, int]:
    p, t = _int(passed, where), _int(total, where)
    if p is None or t is None or p < 0 or p > t:
        raise BuildError(f"invalid count {passed!r}/{total!r} {where}")
    return p, t


def _cutoff_met(passed: int, total: int, cutoff: str) -> bool:
    """``passed / total >= cutoff`` in integers; a check, not a statistic."""
    num_, den = (int(x) for x in cutoff.split("/"))
    return total > 0 and passed * den >= total * num_


def _in(value: str, allowed, what: str, where: str) -> str:
    if value not in allowed:
        raise BuildError(f"unexpected {what} {value!r} in {where}")
    return value


def _joint_summary(stage: Stage, schema: dict) -> dict:
    rows = _table(stage, "joint_summary.csv", schema)
    _unique(rows, _keys("joint_summary"), "bonus/joint_summary.csv")
    out = []
    for r in rows:
        w = f"bonus/joint_summary.csv {r['class_id']} {r['dataset']} {r['pattern']}"
        _in(r["edge_rule"], EDGE_RULES, "edge_rule", w)
        _in(r["scope"], ("class", "subgroup"), "scope", w)
        _in(r["class_id"], CLASS_IDS, "class", w)
        _in(r["dataset"], ("ALL", *SOURCES), "dataset", w)
        _in(r["unit"], ("well", "compound"), "unit", w)
        if (r["unit"] == "well") != (r["cutoff"] == ""):
            raise BuildError(f"cut-off must be empty for wells only in {w}")
        if r["cutoff"]:
            _in(r["cutoff"], CUTOFFS, "cut-off", w)
        if not r["pattern"]:
            raise BuildError(f"empty pattern in {w}")
        passed, total = _share(r["passed"], r["total"], w)
        low, high = num(r["ci_low"], w), num(r["ci_high"], w)
        if total and (
            low is None
            or high is None
            or not low - 1e-9 <= passed / total <= high + 1e-9
        ):
            raise BuildError(f"interval does not contain the share in {w}")
        out.append(
            [
                r["edge_rule"], r["scope"], r["class_id"], r["subgroup"],
                r["dataset"], r["pattern"], r["unit"], r["cutoff"], passed, total,
                _int(r["n_compounds"], w), _int(r["n_plates"], w), low, high,
            ]
        )  # fmt: skip
    return {"cols": list(schema["bonus/joint_summary.csv"]), "rows": out}


def _joint_compounds(stage: Stage, schema: dict) -> dict:
    rows = _table(stage, "joint_compounds.csv", schema)
    _unique(rows, _keys("joint_compounds"), "bonus/joint_compounds.csv")
    out = []
    for r in rows:
        w = f"bonus/joint_compounds.csv {r['dataset']} {r['ref_compound']} {r['pattern']}"
        _in(r["edge_rule"], EDGE_RULES, "edge_rule", w)
        _in(r["cutoff"], CUTOFFS, "cut-off", w)
        _in(r["class_id"], CLASS_IDS, "class", w)
        _in(r["dataset"], SOURCES, "dataset", w)
        obs, obs_passed = _share(r["n_obs_passed"], r["n_obs"], w)[::-1]
        doses, doses_passed = _share(r["n_doses_passed"], r["n_doses"], w)[::-1]
        flag = _bool01(r["passed"], w)
        if flag != _cutoff_met(doses_passed, doses, r["cutoff"]):
            raise BuildError(f"passed contradicts the dose rule in {w}")
        out.append(
            [
                r["edge_rule"], r["cutoff"], r["dataset"], r["class_id"],
                r["subgroup"], r["ref_compound"], r["pattern"], obs, obs_passed,
                _int(r["n_plates"], w), doses, doses_passed, int(flag),
            ]
        )  # fmt: skip
    return {"cols": list(schema["bonus/joint_compounds.csv"]), "rows": out}


def _joint_sensitivity(stage: Stage, schema: dict) -> dict:
    rows = _table(stage, "joint_sensitivity.csv", schema)
    _unique(rows, _keys("joint_sensitivity"), "bonus/joint_sensitivity.csv")
    out = []
    for r in rows:
        w = f"bonus/joint_sensitivity.csv {r['scenario']} {r['dataset']} {r['class_id']}"
        _in(r["dataset"], SOURCES, "dataset", w)
        _in(r["class_id"], CLASS_IDS, "class", w)
        _in(r["unit"], ("well", "compound"), "unit", w)
        passed, total = _share(r["passed"], r["total"], w)
        out.append(
            [r["scenario"], r["dataset"], r["class_id"], r["pattern"], r["unit"],
             passed, total]
        )  # fmt: skip
    return {"cols": list(schema["bonus/joint_sensitivity.csv"]), "rows": out}


def _joint_ranking(stage: Stage, schema: dict) -> list[dict]:
    rows = _table(stage, "joint_ranking.csv", schema)
    _unique(rows, _keys("joint_ranking"), "bonus/joint_ranking.csv")
    out = []
    for r in rows:
        w = f"bonus/joint_ranking.csv {r['class_id']}"
        _in(r["class_id"], CLASS_IDS, "class", w)
        passed, total = _share(r["wells_passed"], r["wells_total"], w)
        out.append(
            {
                "rank": _int(r["rank"], w),
                "class_id": r["class_id"],
                "sources_with_data": _int(r["sources_with_data"], w),
                "sources_with_compound_pass": _int(r["sources_with_compound_pass"], w),
                "sources_with_dose_pass": _int(r["sources_with_dose_pass"], w),
                "wells_passed": passed,
                "wells_total": total,
            }
        )
    return sorted(out, key=lambda r: (r["rank"], r["class_id"]))


def _joint_magnitude(stage: Stage, schema: dict) -> list[dict]:
    rows = _table(stage, "joint_magnitude.csv", schema)
    _unique(rows, _keys("joint_magnitude"), "bonus/joint_magnitude.csv")
    out = []
    for r in rows:
        w = f"bonus/joint_magnitude.csv {r['scenario']} {r['scale']} {r['class_id']}"
        _in(r["class_id"], CLASS_IDS, "class", w)
        n = _int(r["n_candidates"], w)
        distance = num(r["min_distance"], w)
        if n is None or n < 0 or (n == 0) != (distance is None):
            raise BuildError(f"distance and candidates disagree in {w}")
        out.append(
            {
                "scenario": r["scenario"],
                "scale": num(r["scale"], w),
                "class_id": r["class_id"],
                "n_candidates": n,
                "min_distance": distance,
                "nearest_dataset": r["nearest_dataset"],
                "nearest_compound": r["nearest_compound"],
                "nearest_dose": r["nearest_dose"],
                "nearest_count_pct": num(r["nearest_count_pct"], w),
                "in_top": _int(r["in_top"], w),
            }
        )
    return out


def _joint_discrimination(stage: Stage, schema: dict) -> list[dict]:
    rows = _table(stage, "joint_discrimination.csv", schema)
    _unique(rows, _keys("joint_discrimination"), "bonus/joint_discrimination.csv")
    out = []
    for r in rows:
        w = f"bonus/joint_discrimination.csv {r['unit']} {r['ref_compound']}"
        _in(r["unit"], ("compound", "x_ec80"), "unit", w)
        _in(r["predicted"], CLASS_IDS, "predicted class", w)
        if r["unit"] == "compound":
            _in(r["dataset"], SOURCES, "dataset", w)
            _in(r["class_id"], CLASS_IDS, "class", w)
            correct = _bool01(r["correct"], w)
            if correct != (r["predicted"] == r["class_id"]):
                raise BuildError(f"correct contradicts predicted/class in {w}")
        else:
            if r["correct"] or r["class_id"]:
                raise BuildError(f"the X row must not carry a true class in {w}")
            correct = None
        out.append(
            {
                "unit": r["unit"],
                "dataset": r["dataset"],
                "ref_compound": r["ref_compound"],
                "class_id": r["class_id"],
                "predicted": r["predicted"],
                "correct": None if correct is None else int(correct),
                "n_training": _int(r["n_training_compounds"], w),
            }
        )
    if sum(r["unit"] == "x_ec80" for r in out) > 1:
        raise BuildError("more than one X row in joint_discrimination.csv")
    return out


def _resolve_key(summary: dict, key: str) -> list:
    """The one class-scope summary row a ``class:dataset:pattern:unit[@cut]`` names."""
    base, _, cutoff = key.partition("@")
    parts = base.split(":")
    if len(parts) != 4:
        raise BuildError(f"malformed joint key {key!r}")
    class_id, dataset, pattern, unit = parts
    hits = [
        r
        for r in summary["rows"]
        if (r[0], r[1], r[2], r[4], r[5], r[6], r[7])
        == ("applied", "class", class_id, dataset, pattern, unit, cutoff)
    ]
    if len(hits) != 1:
        raise BuildError(f"joint key {key!r} names no summary row")
    return hits[0]


def _joint_decision(stage: Stage, schema: dict, summary: dict) -> list[dict]:
    rows = _table(stage, "joint_decision.csv", schema)
    _unique(rows, _keys("joint_decision"), "bonus/joint_decision.csv")
    if {r["class_id"] for r in rows} != set(CLASS_IDS):
        raise BuildError("bonus/joint_decision.csv must have exactly the five classes")
    stances = [r["stance"] for r in rows]
    if any(s not in STANCES for s in stances):
        raise BuildError("bonus/joint_decision.csv has an unknown stance")
    if stances.count("leading") != 1 or stances.count("main_alternative") > 1:
        raise BuildError(
            "joint decision needs one leading class, at most one alternative"
        )
    out = []
    for r in rows:
        w = f"bonus/joint_decision.csv {r['class_id']}"
        _in(r["confidence"], CONFIDENCES, "confidence", w)
        if not r["reason"].strip():
            raise BuildError(f"no written reason in {w}")
        try:
            validate_reason(r["reason"])
        except BonusInputError as exc:
            raise BuildError(f"{w}: {exc}") from exc
        keys = [k for k in r["joint_keys"].split("|") if k]
        if r["stance"] != "unresolved" and not keys:
            raise BuildError(f"{w} cites nothing")
        for key in keys:
            if not key.startswith(r["class_id"] + ":"):
                raise BuildError(f"{w} cites another class: {key}")
            _resolve_key(summary, key)
        out.append(
            {
                "class_id": r["class_id"],
                "stance": r["stance"],
                "joint_keys": keys,
                "reason": r["reason"],
                "confidence": r["confidence"],
            }
        )
    return out


def _check_joint_consistency(
    summary: dict, compounds: dict, sensitivity: dict, ranking: list[dict]
) -> None:
    """Tables written by different steps must agree on every shared count."""
    tally: dict[tuple, list[int]] = {}
    for r in compounds["rows"]:
        k = (r[0], r[1], r[2], r[3], r[6])  # edge, cutoff, dataset, class, pattern
        t = tally.setdefault(k, [0, 0])
        t[0] += r[12]
        t[1] += 1
    seen = set()
    well_plate_counts = {tuple(r[:6]): r[11] for r in summary["rows"] if r[6] == "well"}
    for r in summary["rows"]:
        if r[6] == "compound" and well_plate_counts.get(tuple(r[:6])) != r[11]:
            raise BuildError(
                "joint_summary plate count differs between wells and compounds "
                f"({r[0]} {r[1]} {r[2]} {r[3]} {r[4]} {r[5]} {r[7]})"
            )
        if r[1] == "class" and r[6] == "compound":
            k = (r[0], r[7], r[4], r[2], r[5])
            seen.add(k)
            if tally.get(k) != [r[8], r[9]]:
                raise BuildError(
                    "joint_summary compound counts differ from joint_compounds "
                    f"({r[2]} {r[4]} {r[5]} {r[7]})"
                )
    if seen != set(tally):
        raise BuildError("joint_compounds has groups that joint_summary lacks")
    index = {
        (r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]): (r[8], r[9])
        for r in summary["rows"]
        if r[1] == "class"
    }
    for scenario, dataset, class_id, pattern, unit, passed, total in sensitivity[
        "rows"
    ]:
        if scenario != "baseline" or pattern != PRIMARY:
            continue
        key = ("applied", "class", class_id, "", dataset, pattern, unit)
        key += (PRIMARY_CUTOFF if unit == "compound" else "",)
        if index.get(key, (0, 0)) != (passed, total):
            raise BuildError(
                f"joint_sensitivity baseline differs from joint_summary ({class_id} {dataset} {unit})"
            )
    for r in ranking:
        key = ("applied", "class", r["class_id"], "", "ALL", PRIMARY, "well", "")
        if index.get(key) != (r["wells_passed"], r["wells_total"]):
            raise BuildError(
                f"joint_ranking wells differ from joint_summary ({r['class_id']})"
            )


def _assessment(stage: Stage, decision_rows: list[dict]) -> dict:
    path = stage.file("assessment.json")
    try:
        a = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BuildError(f"bonus/assessment.json is not JSON: {exc}") from exc
    if not isinstance(a, dict):
        raise BuildError("bonus/assessment.json must be an object")
    for key, allowed in ASSESSMENT_STATES.items():
        value = a.get("profile", {}).get("status") if key == "profile" else a.get(key)
        _in(value, allowed, key, "bonus/assessment.json")
    refs = a.get("references")
    if not isinstance(refs, dict) or refs.get("status") not in (
        "complete", "partial", "absent",
    ):  # fmt: skip
        raise BuildError("bonus/assessment.json: invalid references block")
    review = a.get("expert_review", {}).get("status")
    _in(review, ("verified", "withheld", "absent"), "expert_review", "assessment")
    of, rejected = a.get("of"), a.get("formally_rejected")
    if not (isinstance(of, int) and isinstance(rejected, int) and 0 <= rejected <= of):
        raise BuildError("bonus/assessment.json: invalid rejected counts")
    if not isinstance(a.get("limitations"), list) or not isinstance(
        a.get("disfavoured"), list
    ):
        raise BuildError("bonus/assessment.json: limitations/disfavoured must be lists")
    for key in ("leading_hypothesis", "main_alternative"):
        if a.get(key) is not None:
            _in(a[key], CLASS_IDS, key, "bonus/assessment.json")
    if a.get("confidence") is not None:
        _in(a["confidence"], CONFIDENCES, "confidence", "bonus/assessment.json")
    if (a.get("leading_hypothesis") is None) != (a.get("confidence") is None):
        raise BuildError("bonus/assessment.json: hypothesis and confidence disagree")
    regime = a.get("count_regime")
    if regime is not None and not isinstance(regime, dict):
        raise BuildError("bonus/assessment.json: invalid count_regime")
    disc = a.get("discrimination")
    if disc is not None:
        share = disc.get("majority_class_share") if isinstance(disc, dict) else 0
        if not (
            isinstance(disc, dict)
            and isinstance(disc.get("correct"), int)
            and isinstance(disc.get("of"), int)
            and 0 <= disc["correct"] <= disc["of"]
            and (share is None or (isinstance(share, (int, float)) and 0 < share <= 1))
            and disc.get("x_nearest_centroid") in (None, *CLASS_IDS)
        ):
            raise BuildError("bonus/assessment.json: invalid discrimination")
    return a


def _check_discrimination(a: dict, rows: list[dict]) -> None:
    """The assessment may quote only what joint_discrimination.csv carries."""
    disc = a.get("discrimination")
    known = [r for r in rows if r["unit"] == "compound"]
    x_row = [r for r in rows if r["unit"] == "x_ec80"]
    if disc is None:
        return
    if (
        disc["of"] != len(known)
        or disc["correct"] != sum(r["correct"] for r in known)
        or disc["x_nearest_centroid"] != (x_row[0]["predicted"] if x_row else None)
    ):
        raise BuildError("assessment discrimination differs from the table")


def _check_assessment(
    a: dict, status: str, decision: list[dict], joint_rows: list[dict]
):
    """The assessment may name only what the tables carry."""
    verdicts = [r["verdict"] for r in decision]
    if a["formally_rejected"] != verdicts.count("rejected"):
        raise BuildError("assessment formally_rejected differs from decision.csv")
    if status == "complete" and a["formally_rejected"] != a["of"]:
        raise BuildError("bonus marked complete but not every alternative is rejected")
    by_stance = {s: [r for r in joint_rows if r["stance"] == s] for s in STANCES}
    if a["leading_hypothesis"] is None:
        if joint_rows:
            raise BuildError(
                "assessment withholds a hypothesis but joint_decision names one"
            )
        return
    if not joint_rows or len(by_stance["leading"]) != 1:
        raise BuildError("assessment names a hypothesis without a joint decision")
    lead = by_stance["leading"][0]
    alt = by_stance["main_alternative"]
    if (
        lead["class_id"] != a["leading_hypothesis"]
        or lead["confidence"] != a["confidence"]
        or (alt[0]["class_id"] if alt else None) != a["main_alternative"]
        or sorted(r["class_id"] for r in by_stance["disfavoured"])
        != sorted(a["disfavoured"])
    ):
        raise BuildError("assessment disagrees with joint_decision.csv")
    if [r["class_id"] for r in decision if r["verdict"] == "selected"] != [
        a["leading_hypothesis"]
    ]:
        raise BuildError("decision.csv and assessment name different leading classes")


def _reference_sources(stage: Stage, schema: dict) -> list[dict]:
    if not stage.has("reference_plan.csv"):
        return []
    plan = _table(stage, "reference_plan.csv", schema)
    seen: dict[tuple, dict] = {}
    for r in plan:
        if not r["version"]:
            continue
        key = (r["dataset"], r["version"], r["cell_line"], r["timepoint"], r["url"])
        seen.setdefault(
            key,
            {
                "dataset": r["dataset"],
                "version": r["version"],
                "cell_line": r["cell_line"],
                "timepoint": r["timepoint"],
                "url": r["url"],
            },
        )
    return sorted(seen.values(), key=lambda s: (s["dataset"], s["version"]))


def _bonus_map(stage: Stage, schema: dict) -> list[dict]:
    """The H14-L17 block: contract coordinates plus the nuclei count per well."""
    plate = list(csv.DictReader((CONTRACTS / "bonus_map.csv").open(encoding="utf-8")))
    wells = _table(stage, "wells.csv", schema)
    by_well = _unique(wells, ("well",), "bonus/wells.csv")
    if {k[0] for k in by_well} != {r["well"] for r in plate}:
        raise BuildError("bonus/wells.csv wells differ from contracts/bonus_map.csv")
    out = []
    for r in plate:
        row = by_well[(r["well"],)]
        for key in ("condition_id", "compound", "ec", "replicate"):
            if row[key] != r[key]:
                raise BuildError(f"{r['well']}: {key} differs from the bonus plate map")
        out.append(
            {
                "well": r["well"],
                "row": r["row"],
                "col": int(r["col"]),
                "condition_id": r["condition_id"],
                "ec": r["ec"],
                "replicate": int(r["replicate"]),
                "count": num(row["x001"], f"bonus/wells.csv {r['well']} x001"),
            }
        )
    return out


def _x_effects(stage: Stage, schema: dict, feats: list[dict]) -> list[dict] | None:
    if not stage.has("x_effects.csv"):
        return None
    rows = _table(stage, "x_effects.csv", schema)
    keyed = _unique(rows, _keys("x_effects"), "bonus/x_effects.csv")
    if set(keyed) != {(ec, f["feature_id"]) for ec in BONUS_ECS for f in feats}:
        raise BuildError("bonus/x_effects.csv must have 19 features x 3 EC = 57 rows")
    out = []
    for r in rows:
        w = f"bonus/x_effects.csv {r['ec']} {r['feature_id']}"
        item = {"ec": r["ec"], "feature_id": r["feature_id"]}
        for k in (
            "median_pct", "min_pct", "max_pct", "mean_pct", "z", "same_column_pct",
            "paired_row_pct", "loo_min_pct", "loo_max_pct",
        ):  # fmt: skip
            item[k] = num(r[k], w)
        for k in ("n_above_max", "n_below_min"):
            item[k] = _int(r[k], w)
            if item[k] is None or not 0 <= item[k] <= 3:
                raise BuildError(f"replicate count out of range in {w}")
        out.append(item)
    return out


def _derived(stage: Stage, schema: dict, status: str) -> dict:
    """Everything that carries a verdict. Raises when any piece cannot be trusted."""
    if not stage.info.get("synthetic"):
        from ..bonus import verify_comparison

        verify_comparison(stage.dir)
    out: dict = {
        "evidence": [], "decision": [], "moa": None, "assessment": None,
        "joint": None, "extended_v4": None, "sources": [], "state": "legacy",
    }  # fmt: skip
    out["evidence"] = (
        _table(stage, "evidence.csv", schema) if stage.has("evidence.csv") else []
    )
    decision = (
        _table(stage, "decision.csv", schema) if stage.has("decision.csv") else []
    )
    _unique(decision, ("class_id",), "bonus/decision.csv")
    if decision and len(decision) != 5:
        raise BuildError("bonus/decision.csv must have exactly 5 classes")
    verdicts = [r["verdict"] for r in decision]
    if any(v not in VERDICTS for v in verdicts) or verdicts.count("selected") > 1:
        raise BuildError(
            "bonus/decision.csv verdicts invalid or more than one selected"
        )
    if status == "complete" and (
        verdicts.count("selected"),
        verdicts.count("rejected"),
    ) != (1, 4):
        raise BuildError(
            "bonus marked complete needs one selected and four rejected classes"
        )
    if not {r["class_id"] for r in decision} <= {
        r["class_id"] for r in out["evidence"]
    }:
        raise BuildError("every class in bonus/decision.csv needs evidence rows")
    out["decision"] = decision
    if decision and stage.has("moa.md"):
        out["moa"] = stage.file("moa.md").read_text(encoding="utf-8")
    if decision and stage.has("extended_v4.json"):
        raw_v4 = json.loads(stage.file("extended_v4.json").read_text(encoding="utf-8"))
        if (
            not isinstance(raw_v4, dict)
            or "version" not in raw_v4
            or not isinstance(raw_v4.get("slices"), list)
        ):
            raise BuildError("bonus/extended_v4.json has invalid structure")
        out["extended_v4"] = raw_v4
    out["sources"] = _reference_sources(stage, schema)

    present = [n for n in JOINT_FILES if stage.has(n)]
    has_assessment = stage.has("assessment.json")
    if present and len(present) != len(JOINT_FILES):
        raise BuildError("incomplete set of joint tables")
    if not has_assessment:
        if present or stage.has("joint_decision.csv"):
            raise BuildError("joint tables without bonus/assessment.json")
        return out  # a v1 run: the page keeps its previous behaviour
    assessment = _assessment(stage, decision)
    if (assessment["joint_analysis"] == "complete") != bool(present):
        raise BuildError(
            "assessment and joint tables disagree about the joint analysis"
        )
    joint_rows: list[dict] = []
    if present:
        _table(stage, "joint_observations.csv", schema)  # hash, header, shape
        summary = _joint_summary(stage, schema)
        compounds = _joint_compounds(stage, schema)
        sensitivity = _joint_sensitivity(stage, schema)
        ranking = _joint_ranking(stage, schema)
        discrimination = _joint_discrimination(stage, schema)
        _check_discrimination(assessment, discrimination)
        _check_joint_consistency(summary, compounds, sensitivity, ranking)
        if stage.has("joint_decision.csv"):
            joint_rows = _joint_decision(stage, schema, summary)
        out["joint"] = {
            "summary": summary,
            "compounds": compounds,
            "sensitivity": sensitivity,
            "ranking": ranking,
            "magnitude": _joint_magnitude(stage, schema),
            "discrimination": discrimination,
            "decision": joint_rows,
        }
    elif stage.has("joint_decision.csv"):
        raise BuildError("joint decision without joint tables")
    _check_assessment(assessment, status, decision, joint_rows)
    out["assessment"] = assessment
    out["state"] = "ok"
    return out


def _load_bonus(stage: Stage | None, schema: dict) -> dict:
    if stage is None:
        return {"status": "absent", "integrity": {"state": "absent", "message": ""}}
    status = stage.info.get("status")
    if status not in ("complete", "incomplete"):
        raise BuildError(
            f"bonus/manifest.json status must be complete/incomplete, got {status!r}"
        )
    feats = list(
        csv.DictReader((CONTRACTS / "bonus_features.csv").open(encoding="utf-8"))
    )
    prof = _table(stage, "x_profiles.csv", schema)
    keyed = _unique(prof, ("ec", "feature_id"), "bonus/x_profiles.csv")
    expected = {(ec, f["feature_id"]) for ec in BONUS_ECS for f in feats}
    if set(keyed) != expected:
        raise BuildError("bonus/x_profiles.csv must have 19 features x 3 EC = 57 rows")
    profiles = []
    for r in prof:
        w = f"bonus/x_profiles.csv {r['ec']} {r['feature_id']}"
        profiles.append(
            {
                "ec": r["ec"],
                "feature_id": r["feature_id"],
                "raw": [num(r[f"raw_{i}"], w) for i in (1, 2, 3)],
                **{
                    k: num(r[k], w)
                    for k in ("ctrl_mean", "ctrl_sd", "median_raw", "delta", "median_z")
                },
                "direction": r["direction"],
                "n_same": _int(r["n_same"], w),
                "reason": r["reason"],
            }
        )
    counts = _table(stage, "x_counts.csv", schema)
    _unique(counts, ("condition_id",), "bonus/x_counts.csv")
    if {r["condition_id"] for r in counts} != {"dmso", "x_ec20", "x_ec50", "x_ec80"}:
        raise BuildError("bonus/x_counts.csv must have dmso and three X conditions")
    counts_out = [
        {
            "condition_id": r["condition_id"],
            "n_wells": _int(r["n_wells"]),
            **{
                k: num(r[k], f"bonus/x_counts.csv {r['condition_id']}")
                for k in (
                    "nuclei_mean",
                    "nuclei_pct_dmso",
                    "cells_mean",
                    "cells_pct_dmso",
                )
            },
            "comment": r["comment"],
        }
        for r in counts
    ]
    figure = None
    if stage.has("figures/x.png"):
        figure = base64.b64encode(stage.file("figures/x.png").read_bytes()).decode()
    out = {
        "status": status,
        "reason": "; ".join(stage.info.get("warnings", [])),
        "features": [
            {k: f[k] for k in ("feature_id", "source_label", "object", "channel")}
            for f in feats
        ],
        "x_profiles": profiles,
        "x_counts": counts_out,
        "x_effects": _x_effects(stage, schema, feats),
        "well_map": _bonus_map(stage, schema),
        "figure": figure,
        "integrity": {"state": "legacy", "message": ""},
    }
    try:
        derived = _derived(stage, schema, status)
    except DERIVED_ERRORS as exc:
        # Never show a hypothesis that failed verification, and never an old one.
        out.update(
            evidence=[], decision=[], moa=None, assessment=None, joint=None,
            extended_v4=None, sources=[],
            integrity={"state": "failed", "message": str(exc)[:500]},
        )  # fmt: skip
    else:
        state = derived.pop("state")
        out.update(derived)
        out["integrity"] = {"state": state, "message": ""}
    return out


# ------------------------------------------------------------------- public
def _corr(xs: list[float], ys: list[float], kind: str) -> float | None:
    """Pearson or Spearman r; None when it is undefined (n < 3 or a constant side)."""
    if len(xs) < 3 or len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    fn = stats.pearsonr if kind == "pearson" else stats.spearmanr
    value = float(fn(xs, ys)[0])
    return value if math.isfinite(value) else None


def _edge_check(wells: list[dict]) -> dict:
    """Nuclei count in column 2 against the median of columns 3-5, per condition."""
    by: dict[str, dict[int, float]] = {}
    for w in wells:
        if w["count"] is not None:
            by.setdefault(w["condition_id"], {})[w["col"]] = w["count"]
    rows = []
    for cid, cols in by.items():
        if not all(c in cols for c in (2, 3, 4, 5)):
            continue
        others = [cols[3], cols[4], cols[5]]
        med = statistics.median(others)
        if med <= 0:
            continue
        rows.append(
            {
                "condition_id": cid,
                "col2": cols[2],
                "median_others": med,
                "ratio": cols[2] / med,
                "lowest": cols[2] < min(others),
            }
        )
    ratios = [r["ratio"] for r in rows]
    return {
        "rows": rows,
        "n_conditions": len(rows),
        "n_lower": sum(1 for x in ratios if x < 1),
        "n_lowest": sum(1 for r in rows if r["lowest"]),
        "median_ratio": statistics.median(ratios) if ratios else None,
        "source": "main/wells.csv",
    }


def _treated(conditions: list[dict]) -> list[dict]:
    """Treated conditions ordered by compound, then EC20, EC50, EC90."""
    rank = {c: i for i, c in enumerate(COMPOUNDS)}
    ec = {e: i for i, e in enumerate(ECS)}
    out = [c for c in conditions if c["compound_id"] in rank and c["ec"] in ec]
    return sorted(out, key=lambda c: (rank[c["compound_id"]], ec[c["ec"]]))


def _count_rms(conditions: list[dict]) -> dict:
    """Correlation of profile RMS with nuclei count (% of DMSO) over treated conditions."""
    pts = [
        (c["rms"], c["count_pct_dmso"])
        for c in _treated(conditions)
        if c["rms"] is not None and c["count_pct_dmso"] is not None
    ]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {
        "n": len(pts),
        "pearson": _corr(xs, ys, "pearson"),
        "spearman": _corr(xs, ys, "spearman"),
        "source": "main/warmup.csv",
    }


# descriptive mark for "similar profiles"; the same value as the reproducibility threshold of the method
HIGH_R = 0.8


def _profile_corr(profiles: dict, conditions: list[dict]) -> dict:
    """Pearson r between the median profiles of the treated conditions."""
    order = [
        c["condition_id"] for c in _treated(conditions) if c["condition_id"] in profiles
    ]
    matrix = []
    for a in order:
        line = []
        for b in order:
            both = [
                (x, y)
                for x, y in zip(profiles[a], profiles[b])
                if x is not None and y is not None
            ]
            line.append(_corr([p[0] for p in both], [p[1] for p in both], "pearson"))
        matrix.append(line)
    pairs = [
        (matrix[i][j], order[i], order[j])
        for i in range(len(order))
        for j in range(i + 1, len(order))
        if matrix[i][j] is not None
    ]
    compound = {c["condition_id"]: c["compound_id"] for c in conditions}
    high = [p for p in pairs if p[0] >= HIGH_R]
    top = max(pairs, default=None)
    low = min(pairs, default=None)
    return {
        "order": order,
        "r": matrix,
        "min": low[0] if low else None,
        "top": {"a": top[1], "b": top[2], "r": top[0]} if top else None,
        "low": {"a": low[1], "b": low[2], "r": low[0]} if low else None,
        "n_pairs": len(pairs),
        "n_high": len(high),
        "n_high_cross": sum(1 for p in high if compound[p[1]] != compound[p[2]]),
        "high_r": HIGH_R,
        "source": "main/profiles.csv",
    }


def _sens_shift(rows: list[dict], conditions: list[dict]) -> dict:
    """How far RMS moves when one DMSO well is left out: recomputed / original."""
    base = {c["condition_id"]: c["rms"] for c in conditions}
    ratios: dict[str, list[tuple[float, str]]] = {}
    top: dict[str, tuple[float, str]] = {}
    for r in rows:
        orig = base.get(r["condition_id"])
        if not r["valid"] or r["rms"] is None or not orig:
            continue
        ratio = r["rms"] / orig
        ratios.setdefault(r["omitted_well"], []).append((ratio, r["condition_id"]))
        shift = abs(math.log(ratio)) if ratio > 0 else math.inf
        if r["condition_id"] not in top or shift > top[r["condition_id"]][0]:
            top[r["condition_id"]] = (shift, r["omitted_well"])
    wins: dict[str, int] = {}
    for _, well in top.values():
        wins[well] = wins.get(well, 0) + 1
    everything = [
        (ratio, well, cid) for well, xs in ratios.items() for ratio, cid in xs
    ]
    best = max(everything, default=None)
    largest = max(sorted(wins), key=lambda w: wins[w], default=None)
    return {
        "per_well": {
            well: {
                "median_ratio": statistics.median(x[0] for x in xs),
                "max_ratio": max(x[0] for x in xs),
                "n_valid": len(xs),
                "n_largest": wins.get(well, 0),
            }
            for well, xs in sorted(ratios.items())
        },
        "max_ratio": best[0] if best else None,
        "max_well": best[1] if best else None,
        "max_condition": best[2] if best else None,
        "min_ratio": min(everything)[0] if everything else None,
        "largest_well": largest,
        "largest_n": wins.get(largest, 0) if largest else 0,
        "n_conditions": len(top),
        "source": "analysis/sensitivity.csv, main/warmup.csv",
    }


def _shared_features(overlap: list[dict], k: int = 5, top: int = 3) -> dict | None:
    """Features most often shared between two compounds at K, and the pairs holding all."""
    rows = [r for r in overlap if r["k"] == k]
    if not rows:
        return None
    freq: dict[str, int] = {}
    for r in rows:
        for f in r["common_ids"]:
            freq[f] = freq.get(f, 0) + 1
    feats = sorted(freq, key=lambda f: (-freq[f], f))[:top]
    if len(feats) < top:
        return None
    hit = [r for r in rows if all(f in r["common_ids"] for f in feats)]
    return {
        "k": k,
        "features": feats,
        "n_pairs": len(hit),
        "of": len(rows),
        "by_ec": {
            e: [
                sum(1 for r in hit if r["ec"] == e),
                sum(1 for r in rows if r["ec"] == e),
            ]
            for e in ECS
        },
        "source": "analysis/overlap.csv",
    }


def _method_counts(challenge: dict | None) -> dict | None:
    """Correct answers per method: totals only, the cases stay hidden until reveal."""
    if not challenge:
        return None
    blob = json.loads(base64.b64decode(challenge["reveal"]))
    return {
        "methods": {
            m: {"correct": t["correct"], "total": t["total"]}
            for m, t in blob["tally"]["methods"].items()
        },
        "source": "analysis/validation.csv",
    }


def _density(stage: Stage | None) -> dict | None:
    """How many selected features correlate with the nuclei count (counts of the table rows)."""
    name = "density_correlations.csv"
    if stage is None or not stage.has(name):
        return None
    with stage.file(name).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return None

    def flag(row: dict, key: str) -> bool:
        return str(row.get(key, "")).strip().lower() == "true"

    return {
        "n": len(rows),
        "gt_05": sum(1 for r in rows if flag(r, "abs_r_gt_0_5")),
        "gt_07": sum(1 for r in rows if flag(r, "abs_r_gt_0_7")),
        "n_wells": int(rows[0]["n_wells"]) if rows[0].get("n_wells") else None,
        "source": "analysis/" + name,
    }


def _derived_main(data: dict) -> dict:
    """Descriptive values computed at build time from tables of this run."""
    sens = data.get("sensitivity")
    return {
        "shared": _shared_features(data.get("overlap") or []),
        "methods": _method_counts(data.get("challenge")),
        "edge": _edge_check(data["plate"]["wells"]),
        "count_rms": _count_rms(data["conditions"]),
        "profile_corr": _profile_corr(data["profiles"], data["conditions"]),
        "sens_shift": _sens_shift(sens["rows"], data["conditions"]) if sens else None,
    }


def load_run(run_dir: Path) -> dict:
    """Validate one run and return the payload embedded in the page."""
    run_dir = Path(run_dir)
    schema = _schema()
    stages = _stages(run_dir)
    mode = "synthetic" if stages["main"].info["synthetic"] else "real"
    data = {"meta": {"run_id": run_dir.name, "mode": mode, "schema_version": "1.0"}}
    data.update(_load_main(stages["main"], schema, mode))
    data["compounds"] = [
        {"id": c, "label": label}
        for c, label in zip(COMPOUNDS, ["Piperine", "Cmpd 1", "Cmpd 2", "Cmpd 3"])
    ]
    if "analysis" in stages:
        data.update(
            _load_analysis(stages["analysis"], schema, data["conditions"], data["F"])
        )
        data["analysis_status"] = stages["analysis"].info.get("status", "complete")
    else:
        data["analysis_status"] = "absent"
    data["derived"] = _derived_main(data)
    data["derived"]["density"] = _density(stages.get("analysis"))
    data["bonus"] = _load_bonus(stages.get("bonus"), schema)
    if INTERPRETATION.is_file():
        data["interpretation"] = {
            "source": INTERPRETATION.relative_to(ROOT).as_posix(),
            "sha256": _sha256(INTERPRETATION),
            "text": INTERPRETATION.read_text(encoding="utf-8"),
        }
    else:
        data["interpretation"] = None
    data["meta"]["stages"] = {
        name: {
            "status": s.info.get("status"),
            "warnings": s.info.get("warnings", []),
            "manifest_sha256": s.manifest_sha256,
            "used": s.used,
        }
        for name, s in stages.items()
    }
    return data


_EXTERNAL = re.compile(
    r"(?:src|href)\s*=\s*[\"']?(?:https?:)?//|@import|url\(\s*[\"']?(?:https?:)?//"
    r"|\bfetch\s*\(|XMLHttpRequest|navigator\.sendBeacon|new\s+WebSocket",
    re.IGNORECASE,
)


def embed_json(data: dict) -> str:
    """JSON safe inside <script type=application/json>."""
    text = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return (
        text.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def font_faces() -> str:
    """@font-face rules with the font files inlined: the page stays one offline file."""
    rules = []
    for family, weight, name in FONTS:
        path = TEMPLATE / "fonts" / name
        if not path.is_file():
            raise BuildError(f"missing font file: frontend/src/fonts/{name}")
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        rules.append(
            f'@font-face {{ font-family: "{family}"; font-style: normal; '
            f"font-weight: {weight}; font-display: swap; "
            f'src: url(data:font/woff2;base64,{b64}) format("woff2"); }}'
        )
    return "\n".join(rules)


def render(data: dict) -> str:
    html = (TEMPLATE / "index.html").read_text(encoding="utf-8")
    css = (TEMPLATE / "app.css").read_text(encoding="utf-8")
    js = (TEMPLATE / "app.js").read_text(encoding="utf-8")
    for name, part in (("app.css", css), ("app.js", js)):
        if re.search(r"</(?:script|style)", part, re.IGNORECASE):
            raise BuildError(f"{name} must not contain a closing script/style tag")
        if _EXTERNAL.search(part):
            raise BuildError(f"{name} references a network resource")
    if _EXTERNAL.search(html):
        raise BuildError("index.html references a network resource")
    for marker in ("<!--STYLE-->", "<!--DATA-->", "<!--SCRIPT-->", "<!--MODE-->"):
        if html.count(marker) != 1:
            raise BuildError(f"template marker {marker} must appear once")
    mode = data["meta"]["mode"]
    return (
        html.replace("<!--MODE-->", mode)
        .replace("<!--STYLE-->", f"<style>\n{font_faces()}\n{css}\n</style>")
        .replace(
            "<!--DATA-->",
            f'<script id="enamine-data" type="application/json">{embed_json(data)}</script>',
        )
        .replace("<!--SCRIPT-->", f"<script>\n{js}\n</script>")
    )


def _write_manifest(out: Path, data: dict, status: str, warnings: list[str]) -> Path:
    """Write demo/manifest.json with the shared P1 writer, so verify_stage accepts it."""
    stages = data["meta"]["stages"]
    return write_manifest(
        out,
        {
            "stage": "demo",
            "run_id": data["meta"]["run_id"],
            "synthetic": data["meta"]["mode"] == "synthetic",
            "upstream_sha256": {k: v["manifest_sha256"] for k, v in stages.items()},
            "status": status,
            "warnings": warnings,
            "sections": {
                "overview": "complete",
                "explorer": "complete" if "drivers" in data else "partial",
                "compare": "complete" if "overlap" in data else "absent",
                "challenge": "complete" if "challenge" in data else "absent",
                "validation": "complete" if "sensitivity" in data else "absent",
                "bonus": data["bonus"]["status"],
            },
            "consumed": {k: v["used"] for k, v in stages.items()},
        },
    )


def build_demo(run_dir: Path, out: Path) -> Path:
    """Read a single run and return the path to its standalone index.html."""
    run_dir, out = Path(run_dir), Path(out)
    if (out / "manifest.json").exists() or (out.exists() and any(out.iterdir())):
        raise BuildError(f"refusing to overwrite existing demo: {out}")
    data = load_run(run_dir)
    page = render(data)
    warnings = []
    if data["meta"]["mode"] == "synthetic":
        warnings.append("synthetic run: not for defense or delivery")
    if data["analysis_status"] == "absent":
        warnings.append(
            "analysis/ absent: explorer drivers, compare, challenge, validation hidden"
        )
    if data["bonus"]["status"] != "complete":
        warnings.append(f"bonus status: {data['bonus']['status']}")
    integrity = data["bonus"].get("integrity", {})
    if integrity.get("state") == "failed":
        warnings.append(
            "bonus: verification failed, hypothesis withheld: "
            + integrity.get("message", "")
        )
    if data["interpretation"] is None:
        warnings.append(
            "P3 interpretation of 4T1 (docs/biology/biological_interpretation.md) absent"
        )
    status = "complete" if data["analysis_status"] != "absent" else "partial"
    out.mkdir(parents=True, exist_ok=True)
    html = out / "index.html"
    html.write_text(page, encoding="utf-8")
    _write_manifest(out, data, status, warnings)
    return html
