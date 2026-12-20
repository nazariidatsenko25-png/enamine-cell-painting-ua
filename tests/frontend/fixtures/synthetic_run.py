"""Fictional derived results for frontend development.

Every value written here is invented. The generator never reads organizer data:
it reuses the repository's synthetic wells and the public plate map only.
Edge cases are planted on purpose: weak and unknown conditions, a missing pair
correlation, an abstain on tied scores, an abstain on a missing score, a NA
sensitivity row, an empty channel and an empty top-K intersection.

Usage: python tests/frontend/fixtures/synthetic_run.py outputs/syn-dev01 [--bonus complete|incomplete|none]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import shutil
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CONTRACTS = ROOT / "contracts"
SYN = ROOT / "tests" / "fixtures" / "synthetic"
COMPOUNDS = ["piperine", "cmpd1", "cmpd2", "cmpd3"]
ECS = ["EC20", "EC50", "EC90"]
CONTROLS = ["B02", "B03", "B04", "B05"]
NOTE = "СИНТЕТИКА · вигадане значення для перевірки інтерфейсу"


def _read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _schema() -> dict[str, list[str]]:
    return json.loads((CONTRACTS / "io.json").read_text(encoding="utf-8"))["csv"]


def _fmt(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("non-finite value in fixture")
        return repr(round(value, 10))
    return str(value)


def _write(path: Path, header: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(header)
        for row in rows:
            writer.writerow([_fmt(row.get(k)) for k in header])


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_stage_manifest(
    stage_dir: Path,
    run_id: str,
    synthetic: bool | None = True,
    status: str = "complete",
    extra: dict | None = None,
) -> Path:
    """Mirror the shared manifest layout (P1 pack/manifest.py)."""
    artifacts = []
    for path in sorted(stage_dir.rglob("*")):
        if path.is_dir() or path.name == "manifest.json":
            continue
        rows = None
        if path.suffix == ".csv":
            with path.open(encoding="utf-8", newline="") as stream:
                rows = sum(1 for _ in csv.reader(stream)) - 1
        artifacts.append(
            {
                "path": path.relative_to(stage_dir).as_posix(),
                "sha256": _sha(path),
                "rows": rows,
                "size_bytes": path.stat().st_size,
            }
        )
    info = {
        "run_id": run_id,
        "stage": stage_dir.name,
        "schema_version": "1.0",
        "input_sha256": None,
        "config_sha256": None,
        "code_sha256": None,
        "lock_sha256": None,
        "upstream_sha256": {},
        "status": status,
        "warnings": [NOTE],
    }
    if synthetic is not None:
        info["synthetic"] = synthetic
    info.update(extra or {})
    info["artifacts"] = artifacts
    path = stage_dir / "manifest.json"
    path.write_text(
        json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return path


def _pearson(a: list[float], b: list[float]) -> float | None:
    if len(a) < 2 or statistics.pstdev(a) == 0 or statistics.pstdev(b) == 0:
        return None
    return statistics.correlation(a, b)


def make_run(
    root: Path,
    run_id: str = "syn-dev01",
    bonus: str | None = "complete",
    analysis: bool = True,
    seed: int = 7,
    joint: bool | str = True,
) -> Path:
    """Create outputs-like run directory root/run_id with fictional tables."""
    rng = random.Random(seed)
    schema = _schema()
    run = root / run_id
    if run.exists():
        raise FileExistsError(run)
    plate = _read(CONTRACTS / "main_map.csv")
    features = _read(CONTRACTS / "main_features.csv")
    by_cond: dict[str, list[dict]] = {}
    for row in plate:
        by_cond.setdefault(row["condition_id"], []).append(row)

    # ---- main/ ---------------------------------------------------------------
    main = run / "main"
    main.mkdir(parents=True)
    shutil.copyfile(SYN / "main" / "wells.csv", main / "wells.csv")
    wells = {r["well"]: r for r in _read(main / "wells.csv")}
    # fictional selection: 4 per channel except wv2 (empty channel on purpose)
    picked = []
    for ch in ["wv1", "wv3", "wv4", "wv5"]:
        pool = [f for f in features if f["channel"] == ch and f["feature_id"] != "f001"]
        picked += rng.sample(pool, 5)
    picked.append(next(f for f in features if f["feature_id"] == "f001"))
    picked.sort(key=lambda f: int(f["priority"]))
    fids = [f["feature_id"] for f in picked]
    fmeta = {f["feature_id"]: f for f in features}

    effect = {}
    for cid in by_cond:
        if cid == "dmso":
            effect[cid] = [0.0] * len(fids)
            continue
        comp, ec = cid.split("_")
        scale = {"ec20": 1.0, "ec50": 2.2, "ec90": 3.6}[ec] * (
            1 + COMPOUNDS.index(comp) * 0.25
        )
        effect[cid] = [rng.gauss(0, scale) for _ in fids]
    effect["cmpd1_ec20"] = [rng.gauss(0, 0.2) for _ in fids]  # weak by design
    z = {}
    noise = {"cmpd2_ec20": 4.0, "cmpd1_ec20": 1.0}
    for cid, rows in by_cond.items():
        for r in rows:
            sd = noise.get(cid, 0.6)
            z[r["well"]] = [e + rng.gauss(0, sd) for e in effect[cid]]
    order = [r["well"] for r in plate]
    _write(
        main / "z_wells.csv",
        ["well", "condition_id", *fids],
        [
            {
                "well": w,
                "condition_id": wells[w]["condition_id"],
                **dict(zip(fids, z[w])),
            }
            for w in order
        ],
    )
    profiles = {}
    for cid, rows in by_cond.items():
        profiles[cid] = [
            statistics.median(z[r["well"]][j] for r in rows) for j in range(len(fids))
        ]
    _write(
        main / "profiles.csv",
        ["condition_id", *fids],
        [{"condition_id": c, **dict(zip(fids, p))} for c, p in profiles.items()],
    )

    pairs, warm = [], []
    dmso_count = statistics.mean(float(wells[w]["f001"]) for w in CONTROLS)
    for cid, rows in by_cond.items():
        ws = sorted(r["well"] for r in rows)
        rs = []
        for i in range(4):
            for k in range(i + 1, 4):
                r = _pearson(z[ws[i]], z[ws[k]])
                reason = ""
                if cid == "cmpd3_ec20" and (i, k) == (0, 1):
                    r, reason = None, "constant_vector"
                pairs.append(
                    {
                        "condition_id": cid,
                        "well_a": ws[i],
                        "well_b": ws[k],
                        "r": r,
                        "reason": reason,
                    }
                )
                rs.append(r)
        valid = [r for r in rs if r is not None]
        median_r = statistics.median(valid) if len(valid) == 6 else None
        counts = [float(wells[w]["f001"]) for w in ws]
        mean = statistics.mean(counts)
        p = profiles[cid]
        rms = math.sqrt(sum(v * v for v in p) / len(p))
        signal = (
            "unknown" if median_r is None else ("signal" if median_r >= 0.8 else "weak")
        )
        meta = rows[0]
        warm.append(
            {
                "condition_id": cid,
                "compound": meta["compound"],
                "ec": meta["ec"],
                "n_wells": 4,
                "count_mean": mean,
                "count_cv": statistics.stdev(counts) / abs(mean),
                "count_pct_dmso": 100 * mean / dmso_count,
                "n_features": len(fids),
                "rms": rms,
                "median_r": median_r,
                "valid_pairs": len(valid),
                "signal": signal,
                "reason": "5_of_6_pairs" if median_r is None else "",
            }
        )
    _write(main / "pairs.csv", schema["main/pairs.csv"], pairs)
    _write(main / "warmup.csv", schema["main/warmup.csv"], warm)
    sel = []
    for f in features:
        keep = f["feature_id"] in fids
        sel.append(
            {
                "feature_id": f["feature_id"],
                "var_all": rng.random(),
                "dmso_mean": 1.0,
                "dmso_sd": 0.1,
                "dmso_cv": 0.1,
                "decision": "keep" if keep else "drop",
                "reason": "" if keep else "correlated",
                "conflict_id": "",
                "pearson_r": "",
            }
        )
    _write(main / "selection.csv", schema["main/selection.csv"], sel)
    write_stage_manifest(
        main,
        run_id,
        extra={
            "ddof": 1,
            "n_features": len(fids),
            "selection_steps": [238, 237, 230, len(fids)],
        },
    )
    if not analysis:
        return run

    # ---- analysis/ -----------------------------------------------------------
    an = run / "analysis"
    an.mkdir()
    treated = [c for c in by_cond if c != "dmso"]
    wrow = {w["condition_id"]: w for w in warm}
    dose = []
    for comp in COMPOUNDS:
        r20, r50, r90 = (wrow[f"{comp}_{e.lower()}"]["rms"] for e in ECS)
        d1, d2 = r50 - r20, r90 - r50
        trend = (
            "nondecreasing"
            if d1 >= 0 and d2 >= 0
            else "nonincreasing"
            if d1 <= 0 and d2 <= 0
            else "peak"
            if d1 > 0
            else "trough"
        )
        first = next(
            (e for e in ECS if wrow[f"{comp}_{e.lower()}"]["signal"] == "signal"),
            "none",
        )
        dose.append(
            {
                "compound": comp,
                "rms20": r20,
                "rms50": r50,
                "rms90": r90,
                "d20_50": d1,
                "d50_90": d2,
                "trend": trend,
                "first_signal_ec": first,
                "interpretation": f"{NOTE}: тренд {trend}",
            }
        )
    _write(an / "dose.csv", schema["analysis/dose.csv"], dose)

    drivers, channels, tops = [], [], {}
    for cid in treated:
        p = profiles[cid]
        total = sum(v * v for v in p)
        ranked = sorted(range(len(fids)), key=lambda j: (-abs(p[j]), fids[j]))
        tops[cid] = [fids[j] for j in ranked]
        for rank, j in enumerate(ranked, 1):
            drivers.append(
                {
                    "condition_id": cid,
                    "feature_id": fids[j],
                    "rank": rank,
                    "median_z": p[j],
                    "share": p[j] ** 2 / total,
                    "channel": fmeta[fids[j]]["channel"],
                    "object": fmeta[fids[j]]["object"],
                }
            )
        for ch in ["wv1", "wv2", "wv3", "wv4", "wv5"]:
            idx = [j for j, f in enumerate(fids) if fmeta[f]["channel"] == ch]
            s = sum(p[j] ** 2 for j in idx)
            channels.append(
                {
                    "condition_id": cid,
                    "channel": ch,
                    "n_features": len(idx),
                    "mean_z2": s / len(idx) if idx else None,
                    "share": s / total if idx else None,
                }
            )
    _write(an / "drivers.csv", schema["analysis/drivers.csv"], drivers)
    _write(an / "channels.csv", schema["analysis/channels.csv"], channels)

    overlap = []
    for ec in ECS:
        for i in range(4):
            for k in range(i + 1, 4):
                a, b = f"{COMPOUNDS[i]}_{ec.lower()}", f"{COMPOUNDS[k]}_{ec.lower()}"
                for kk in (5, 10):
                    sa, sb = set(tops[a][:kk]), set(tops[b][:kk])
                    if (a, b, kk) == ("piperine_ec20", "cmpd3_ec20", 5):
                        sb = (
                            set(tops[b][kk : 2 * kk]) - sa
                        )  # planted empty intersection
                    common = sorted(sa & sb)
                    pa = dict(zip(fids, profiles[a]))
                    pb = dict(zip(fids, profiles[b]))
                    agree = (
                        sum((pa[f] > 0) == (pb[f] > 0) for f in common) / len(common)
                        if common
                        else None
                    )
                    overlap.append(
                        {
                            "ec": ec,
                            "compound_a": COMPOUNDS[i],
                            "compound_b": COMPOUNDS[k],
                            "k": kk,
                            "common_ids": "|".join(common),
                            "n_common": len(common),
                            "n_union": len(sa | sb),
                            "jaccard": len(common) / len(sa | sb),
                            "sign_agreement": agree,
                            "profile_r": _pearson(profiles[a], profiles[b]),
                            "reason": "" if common else "empty_intersection",
                        }
                    )
    _write(an / "overlap.csv", schema["analysis/overlap.csv"], overlap)

    val = []
    for method in ("count", "full", "no_counts"):
        for cid in treated:
            comp, ec = cid.split("_")
            truth_i = COMPOUNDS.index(comp)
            if method == "count":
                scores = [abs(rng.gauss(0, 20)) for _ in COMPOUNDS]
                scores[truth_i] *= rng.choice([0.2, 0.5, 1.4])
                best = min(range(4), key=lambda j: scores[j])
                srt = sorted(scores)
                gap = srt[1] - srt[0]
            else:
                scores = [rng.uniform(-0.4, 0.6) for _ in COMPOUNDS]
                scores[truth_i] = min(
                    0.98, scores[truth_i] + rng.choice([0.5, 0.3, -0.2])
                )
                best = max(range(4), key=lambda j: scores[j])
                srt = sorted(scores, reverse=True)
                gap = srt[0] - srt[1]
            status, reason, pred = None, "", COMPOUNDS[best]
            if (method, cid) == ("full", "cmpd2_ec50"):
                scores = [0.41, 0.41, 0.12, -0.05]
                gap, status, reason, pred = 0.0, "abstain", "gap_le_1e-12", ""
            if (method, cid) == ("no_counts", "cmpd3_ec90"):
                scores[2] = None
                gap, status, reason, pred = None, "abstain", "undefined_score:cmpd2", ""
            if status is None:
                status = "correct" if pred == comp else "wrong"
            val.append(
                {
                    "method": method,
                    "heldout_ec": ec.upper(),
                    "condition_id": cid,
                    "truth": comp,
                    "predicted": pred,
                    "status": status,
                    "reason": reason,
                    "score_piperine": scores[0],
                    "score_cmpd1": scores[1],
                    "score_cmpd2": scores[2],
                    "score_cmpd3": scores[3],
                    "gap": gap,
                }
            )
    _write(an / "validation.csv", schema["analysis/validation.csv"], val)

    sens = []
    for cid in treated:
        for w in CONTROLS:
            ok = (cid, w) != ("cmpd1_ec50", "B03")
            sens.append(
                {
                    "condition_id": cid,
                    "omitted_well": w,
                    "rms": wrow[cid]["rms"] * rng.uniform(0.9, 1.12) if ok else None,
                    "valid": 1 if ok else 0,
                    "reason": "" if ok else "zero_sd:f017",
                }
            )
    _write(an / "sensitivity.csv", schema["analysis/sensitivity.csv"], sens)
    summary = [
        {"compound": c, "unchanged": u, "changed": ch, "unknown": un}
        for c, u, ch, un in [
            ("piperine", 4, 0, 0),
            ("cmpd1", 2, 1, 1),
            ("cmpd2", 3, 1, 0),
            ("cmpd3", 4, 0, 0),
        ]
    ]
    (an / "sensitivity_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    findings = [
        {
            "compound": c,
            "observation": f"{NOTE}: спостереження для {c}",
            "evidence": f"analysis/dose.csv compound={c}",
            "alternative": "СИНТЕТИКА · альтернативне пояснення",
            "limitation": "СИНТЕТИКА · один планшет",
        }
        for c in COMPOUNDS
    ]
    _write(an / "findings.csv", schema["analysis/findings.csv"], findings)
    figs = an / "figures"
    figs.mkdir()
    # 1x1 transparent PNG placeholders stand in for P2 figures in synthetic mode
    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
    )
    for name in ("dose", "profiles", "overlap", "validation"):
        (figs / f"{name}.png").write_bytes(png)
    write_stage_manifest(an, run_id)

    if bonus:
        _make_bonus(run, run_id, bonus, rng, schema, joint)
    return run


def _make_bonus(
    run: Path, run_id: str, status: str, rng: random.Random, schema, joint=True
) -> None:
    bo = run / "bonus"
    bo.mkdir()
    shutil.copyfile(SYN / "bonus" / "wells.csv", bo / "wells.csv")
    feats = _read(CONTRACTS / "bonus_features.csv")
    prof = []
    for ec in ("EC20", "EC50", "EC80"):
        for f in feats:
            raw = [rng.uniform(80, 140) for _ in range(3)]
            mean, sd = 100.0, (0.0 if f["feature_id"] == "x012" else 8.0)
            med = statistics.median(raw)
            delta = med - 100.0
            prof.append(
                {
                    "ec": ec,
                    "feature_id": f["feature_id"],
                    "raw_1": raw[0],
                    "raw_2": raw[1],
                    "raw_3": raw[2],
                    "ctrl_mean": mean,
                    "ctrl_sd": sd,
                    "median_raw": med,
                    "delta": delta,
                    "median_z": (med - mean) / sd if sd else None,
                    "direction": "up" if delta > 0 else "down",
                    "n_same": sum((r > 100) == (delta > 0) for r in raw),
                    "reason": "" if sd else "zero_ctrl_sd",
                }
            )
    _write(bo / "x_profiles.csv", schema["bonus/x_profiles.csv"], prof)
    counts = [
        {
            "condition_id": c,
            "n_wells": n,
            "nuclei_mean": m,
            "nuclei_pct_dmso": 100 * m / 100,
            "cells_mean": m * 0.97,
            "cells_pct_dmso": 97 * m / 100,
            "comment": NOTE,
        }
        for c, n, m in [
            ("dmso", 11, 100.0),
            ("x_ec20", 3, 92.0),
            ("x_ec50", 3, 71.0),
            ("x_ec80", 3, 44.0),
        ]
    ]
    _write(bo / "x_counts.csv", schema["bonus/x_counts.csv"], counts)
    classes = ["A", "B", "C", "D", "E"]
    ev = [
        {
            "class_id": c,
            "ec": "EC50",
            "feature_id": "x002",
            "x_delta": 12.5,
            "x_sign": "+",
            "ref_ids": f"syn_ref_{c}",
            "ref_sign": "+" if c == "A" else "-",
            "relation": "support"
            if c == "A"
            else ("unmapped" if c == "E" else "conflict"),
            "contradiction": "" if c == "A" else "СИНТЕТИКА · протилежний знак",
            "count_context": "СИНТЕТИКА",
            "alternative": "СИНТЕТИКА",
            "limitation": "СИНТЕТИКА",
        }
        for c in classes
    ]
    _write(bo / "evidence.csv", schema["bonus/evidence.csv"], ev)
    verdicts = {
        "A": "selected",
        "B": "rejected",
        "C": "rejected",
        "D": "rejected",
        "E": "rejected" if status == "complete" else "unresolved",
    }
    dec = [
        {
            "class_id": c,
            "verdict": verdicts[c],
            "evidence_keys": f"{c}+EC50+x002",
            "reason": f"{NOTE}",
            "confidence": "low",
        }
        for c in classes
    ]
    withheld = joint in ("no-review", "partial")
    if not withheld:
        _write(bo / "decision.csv", schema["bonus/decision.csv"], dec)
        (bo / "moa.md").write_text(
            "# СИНТЕТИКА · вигаданий розбір X\n\nЦей текст не є біологічним висновком. "
            "Він перевіряє відображення статусу та <тегів> & спецсимволів.\n",
            encoding="utf-8",
        )
    if joint == "partial":
        _make_partial_assessment(bo, schema)
    elif joint:
        _make_joint(bo, schema, dec, withheld, rng)
    write_stage_manifest(bo, run_id, status=status)


def _make_partial_assessment(bo: Path, schema) -> None:
    """References unavailable: profile and effects exist, no joint tables."""
    feats = _read(CONTRACTS / "bonus_features.csv")
    eff = [
        {"ec": ec, "feature_id": f["feature_id"], "median_pct": 1.0, "min_pct": 0.5,
         "max_pct": 1.5, "mean_pct": 1.0, "z": 0.5, "n_above_max": 0,
         "n_below_min": 0, "same_column_pct": 1.0, "paired_row_pct": 1.0,
         "loo_min_pct": 0.9, "loo_max_pct": 1.1}
        for ec in ("EC20", "EC50", "EC80") for f in feats
    ]  # fmt: skip
    _write(bo / "x_effects.csv", schema["bonus/x_effects.csv"], eff)
    assessment = {
        "method_version": "joint-syn", "profile": {"status": "complete"},
        "references": {"status": "absent", "computed_signs": 0, "compounds": 0,
                       "observations": 0, "sources": [], "edge_excluded_compounds": []},
        "comparison": "absent", "joint_analysis": "absent",
        "expert_review": {"status": "absent"}, "leading_hypothesis": None,
        "confidence": None, "main_alternative": None, "formally_rejected": 0, "of": 4,
        "disfavoured": [], "limitations": ["references_incomplete",
                                           "alternatives_not_formally_rejected"],
    }  # fmt: skip
    (bo / "assessment.json").write_text(
        json.dumps(assessment, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


# ---- joint (same-well) analysis ---------------------------------------------
CLASSES = ["A", "B", "C", "D", "E"]
SOURCES = ["LINCS", "JUMP"]
SUBGROUPS = {
    "A": ["stabilizer", "destabilizer"],
    "B": ["HDAC", "HDAC"],
    "C": ["topoisomerase", "topoisomerase"],
    "D": ["Aurora", "PLK"],
    "E": ["mTOR", "translation"],
}
CORE = ["triplet", "with_max", "outside_pair", "outside_triplet"]
SYN_PATTERNS = [
    *CORE, "pair_sd_1", "pair_sd_2", "pair_sd_3", "count_70_100", "count_60_110",
    "dna_up",
]  # fmt: skip
CUTOFFS = [(1, 2), (2, 3), (3, 4)]
#: chance that a well shows the primary pattern, per class and source
SYN_SHARE = {"A": (0.9, 0.8), "B": (0.1, 0.0), "C": (0.5, 0.6), "D": (0.6, 0.2),
             "E": (0.3, 0.1)}  # fmt: skip


def _meets(passed: int, total: int, cutoff: tuple[int, int]) -> bool:
    return total > 0 and passed * cutoff[1] >= total * cutoff[0]


def _clopper(passed: int, total: int) -> tuple[float | None, float | None]:
    from scipy import stats

    if total <= 0:
        return None, None
    low = 0.0 if passed == 0 else stats.beta.ppf(0.025, passed, total - passed + 1)
    high = 1.0 if passed == total else stats.beta.ppf(0.975, passed + 1, total - passed)
    return float(low), float(high)


def _synthetic_wells(rng: random.Random) -> list[dict]:
    """Invented reference wells: 2 compounds x 3 doses x 4 wells per class/source."""
    wells = []
    for c in CLASSES:
        for s, source in enumerate(SOURCES):
            for k in range(2):
                compound = f"syn_{c.lower()}{s}{k}"
                for dose in ("0.1", "1", "10"):
                    for w in range(4):
                        p = SYN_SHARE[c][s]
                        trip = int(rng.random() < p)
                        wells.append(
                            {
                                "dataset": source,
                                "class_id": c,
                                "subgroup": SUBGROUPS[c][k],
                                "ref_compound": compound,
                                "dose": dose,
                                "plate": f"{c}_{w}",
                                "edge_ok": 0 if compound == "syn_e10" else 1,
                                "triplet": trip,
                                "with_max": int(trip and rng.random() < 0.6),
                                "outside_pair": int(trip and rng.random() < 0.5),
                                "outside_triplet": int(trip and rng.random() < 0.3),
                                "pair_sd_1": int(trip or rng.random() < 0.2),
                                "pair_sd_2": int(trip and rng.random() < 0.5),
                                "pair_sd_3": int(trip and rng.random() < 0.2),
                                "count_70_100": int(rng.random() < 0.3),
                                "count_60_110": int(rng.random() < 0.4),
                                "dna_up": int(rng.random() < 0.2),
                            }
                        )
    return wells


def _calls(wells: list[dict], pattern: str, cutoff: tuple[int, int]) -> list[dict]:
    """Equal weight of doses, then of compounds (fixture copy of the rule)."""
    groups: dict[tuple, dict] = {}
    for w in wells:
        key = (w["dataset"], w["class_id"], w["subgroup"], w["ref_compound"])
        groups.setdefault(key, {}).setdefault(w["dose"], []).append(w)
    out = []
    for key, doses in sorted(groups.items()):
        dose_pass = [
            _meets(sum(x[pattern] for x in ws), len(ws), cutoff)
            for ws in doses.values()
        ]
        n_obs = sum(len(ws) for ws in doses.values())
        out.append(
            {
                "dataset": key[0], "class_id": key[1], "subgroup": key[2],
                "ref_compound": key[3], "n_obs": n_obs,
                "n_obs_passed": sum(x[pattern] for ws in doses.values() for x in ws),
                "n_plates": len({x["plate"] for ws in doses.values() for x in ws}),
                "n_doses": len(dose_pass), "n_doses_passed": sum(dose_pass),
                "passed": int(_meets(sum(dose_pass), len(dose_pass), cutoff)),
            }
        )  # fmt: skip
    return out


def _make_joint(bo: Path, schema, dec: list[dict], withheld: bool, rng) -> None:
    wells = _synthetic_wells(rng)
    obs_rows = [
        {
            "dataset": w["dataset"], "slice": "syn", "plate_id": w["plate"],
            "well": f"{w['dose']}-{i}", "class_id": w["class_id"],
            "subgroup": w["subgroup"], "ref_compound": w["ref_compound"],
            "dose": w["dose"], "edge_ok": w["edge_ok"], "n_control": 8,
            **{n: w[n] for n in SYN_PATTERNS},
        }
        for i, w in enumerate(wells)
    ]  # fmt: skip
    _write(bo / "joint_observations.csv", schema["bonus/joint_observations.csv"],
           obs_rows)  # fmt: skip
    comp_rows, sum_rows = [], []
    for edge in ("applied", "not_applied"):
        scope = [w for w in wells if edge == "not_applied" or w["edge_ok"]]
        for pattern in SYN_PATTERNS:
            plate_counts = {}
            for source in ("ALL", *SOURCES):
                part = [w for w in scope if source in ("ALL", w["dataset"])]
                for fields, name in ((["class_id"], "class"),
                                     (["class_id", "subgroup"], "subgroup")):  # fmt: skip
                    if name == "subgroup" and pattern not in CORE:
                        continue
                    groups: dict[tuple, list] = {}
                    for w in part:
                        groups.setdefault(tuple(w[f] for f in fields), []).append(w)
                    for key, ws in sorted(groups.items()):
                        passed = sum(x[pattern] for x in ws)
                        low, high = _clopper(passed, len(ws))
                        # This fixture uses a single slice per source.
                        n_plates = len({(x["dataset"], x["plate"]) for x in ws})
                        plate_counts[source, name, key] = n_plates
                        sum_rows.append(
                            {
                                "edge_rule": edge, "scope": name, "class_id": key[0],
                                "subgroup": key[1] if name == "subgroup" else "",
                                "dataset": source, "pattern": pattern, "unit": "well",
                                "cutoff": "", "passed": passed, "total": len(ws),
                                "n_compounds": len({x["ref_compound"] for x in ws}),
                                "n_plates": n_plates,
                                "ci_low": low, "ci_high": high,
                            }
                        )  # fmt: skip
            for cut in CUTOFFS:
                label = f"{cut[0]}/{cut[1]}"
                calls = _calls(scope, pattern, cut)
                for c in calls:
                    comp_rows.append(
                        {"edge_rule": edge, "cutoff": label, "pattern": pattern, **c}
                    )
                for source in SOURCES:
                    for name, fields in (("class", ["class_id"]),
                                         ("subgroup", ["class_id", "subgroup"])):  # fmt: skip
                        if name == "subgroup" and pattern not in CORE:
                            continue
                        groups = {}
                        for c in calls:
                            if c["dataset"] == source:
                                groups.setdefault(
                                    tuple(c[f] for f in fields), []
                                ).append(c)
                        for key, cs in sorted(groups.items()):
                            passed = sum(c["passed"] for c in cs)
                            low, high = _clopper(passed, len(cs))
                            sum_rows.append(
                                {
                                    "edge_rule": edge, "scope": name,
                                    "class_id": key[0],
                                    "subgroup": key[1] if name == "subgroup" else "",
                                    "dataset": source, "pattern": pattern,
                                    "unit": "compound", "cutoff": label,
                                    "passed": passed, "total": len(cs),
                                    "n_compounds": len(cs),
                                    "n_plates": plate_counts[source, name, key],
                                    "ci_low": low, "ci_high": high,
                                }
                            )  # fmt: skip
    _write(bo / "joint_compounds.csv", schema["bonus/joint_compounds.csv"], comp_rows)
    _write(bo / "joint_summary.csv", schema["bonus/joint_summary.csv"], sum_rows)

    base = [w for w in wells if w["edge_ok"]]
    sens = []

    def scenario(name: str, scope: list[dict]) -> None:
        calls = _calls(scope, "triplet", (2, 3))
        for source in SOURCES:
            for c in CLASSES:
                ws = [w for w in scope if w["dataset"] == source and w["class_id"] == c]
                cs = [x for x in calls if x["dataset"] == source and x["class_id"] == c]
                for unit, passed, total in (
                    ("well", sum(w["triplet"] for w in ws), len(ws)),
                    ("compound", sum(x["passed"] for x in cs), len(cs)),
                ):
                    sens.append(
                        {"scenario": name, "dataset": source, "class_id": c,
                         "pattern": "triplet", "unit": unit, "passed": passed,
                         "total": total}
                    )  # fmt: skip

    scenario("baseline", base)
    for source, compound in sorted({(w["dataset"], w["ref_compound"]) for w in base}):
        scenario(
            f"leave_out:{source}:{compound}",
            [
                w
                for w in base
                if (w["dataset"], w["ref_compound"]) != (source, compound)
            ],
        )
    scenario("count_60_110", [w for w in base if w["count_60_110"]])
    _write(bo / "joint_sensitivity.csv", schema["bonus/joint_sensitivity.csv"], sens)

    index = {
        (r["class_id"], r["dataset"]): (r["passed"], r["total"])
        for r in sum_rows
        if (r["edge_rule"], r["scope"], r["pattern"], r["unit"], r["cutoff"])
        == ("applied", "class", "triplet", "well", "")
    }
    ranking = []
    for c in CLASSES:
        passed, total = index[(c, "ALL")]
        ranking.append(
            {"class_id": c, "sources_with_data": 2,
             "sources_with_compound_pass": sum(
                 any(x["passed"] for x in _calls(base, "triplet", (2, 3))
                     if x["class_id"] == c and x["dataset"] == s) for s in SOURCES),
             "sources_with_dose_pass": 2, "worst_source_share": 0.0,
             "well_share": passed / total, "wells_passed": passed,
             "wells_total": total}
        )  # fmt: skip
    ranking.sort(key=lambda r: (-r["sources_with_compound_pass"], -r["well_share"]))
    for i, r in enumerate(ranking, 1):
        r["rank"] = i
    _write(bo / "joint_ranking.csv", schema["bonus/joint_ranking.csv"], ranking)

    mag = []
    for scen in ("all", "count_60_110"):
        for scale in (10, 25):
            for n, c in enumerate(CLASSES):
                have = scen == "all" or c != "C"
                mag.append(
                    {"scenario": scen, "scale": scale, "class_id": c,
                     "n_candidates": 24 if have else 0,
                     "min_distance": 0.5 + 0.3 * n if have else None,
                     "nearest_dataset": "LINCS" if have else "",
                     "nearest_compound": f"syn_{c.lower()}00" if have else "",
                     "nearest_dose": "1" if have else "",
                     "nearest_count_pct": 55.0 + 5 * n if have else None,
                     "in_top": 3 if have and c == "E" else 0}
                )  # fmt: skip
    _write(bo / "joint_magnitude.csv", schema["bonus/joint_magnitude.csv"], mag)

    known = sorted({(w["dataset"], w["ref_compound"], w["class_id"]) for w in base})
    disc = [
        {"unit": "compound", "dataset": d, "ref_compound": cmp, "class_id": c,
         "predicted": c if i % 3 == 0 else CLASSES[(CLASSES.index(c) + 1) % 5],
         "correct": int(i % 3 == 0), "n_training_compounds": len(known) - 2}
        for i, (d, cmp, c) in enumerate(known)
    ]  # fmt: skip
    disc.append(
        {"unit": "x_ec80", "dataset": "", "ref_compound": "X", "class_id": "",
         "predicted": "A", "correct": "", "n_training_compounds": len(known)}
    )  # fmt: skip
    _write(bo / "joint_discrimination.csv",
           schema["bonus/joint_discrimination.csv"], disc)  # fmt: skip
    feats = _read(CONTRACTS / "bonus_features.csv")
    eff = []
    for ec in ("EC20", "EC50", "EC80"):
        for f in feats:
            median = rng.uniform(-20, 20)
            eff.append(
                {"ec": ec, "feature_id": f["feature_id"], "median_pct": median,
                 "min_pct": median - 4, "max_pct": median + 4, "mean_pct": median,
                 "z": None if f["feature_id"] == "x012" else median / 5,
                 "n_above_max": 3 if median > 10 else 0,
                 "n_below_min": 3 if median < -10 else 0,
                 "same_column_pct": median, "paired_row_pct": median,
                 "loo_min_pct": median - 1, "loo_max_pct": median + 1}
            )  # fmt: skip
    _write(bo / "x_effects.csv", schema["bonus/x_effects.csv"], eff)

    stances = {"A": "leading", "B": "main_alternative", "C": "disfavoured",
               "D": "disfavoured", "E": "unresolved"}  # fmt: skip
    review = [
        {"class_id": c, "stance": stances[c],
         "joint_keys": "" if stances[c] == "unresolved"
         else f"{c}:LINCS:triplet:well|{c}:JUMP:triplet:well",
         "reason": f"{NOTE}: позиція {stances[c]} для класу {c}.",
         "confidence": "low"}
        for c in CLASSES
    ]  # fmt: skip
    if not withheld:
        _write(bo / "joint_decision.csv", schema["bonus/joint_decision.csv"], review)
    rejected = sum(r["verdict"] == "rejected" for r in dec) if not withheld else 0
    assessment = {
        "method_version": "joint-syn",
        "profile": {"status": "complete"},
        "references": {
            "status": "complete", "computed_signs": 0,
            "compounds": len({w["ref_compound"] for w in base}),
            "observations": len(base), "sources": sorted(SOURCES),
            "edge_excluded_compounds": ["syn_e10"],
        },
        "comparison": "done",
        "joint_analysis": "complete",
        "expert_review": {"status": "withheld" if withheld else "verified"},
        "leading_hypothesis": None if withheld else "A",
        "confidence": None if withheld else "low",
        "main_alternative": None if withheld else "B",
        "formally_rejected": rejected,
        "of": 4,
        "disfavoured": [] if withheld else ["C", "D"],
        "limitations": ["cell_count_regime", "alternatives_not_formally_rejected",
                        "signs_do_not_identify_classes", "few_reference_compounds",
                        "dependent_observations",
                        "cell_line_and_segmentation_differ"],
        "discrimination": {
            "correct": sum(r["correct"] for r in disc[:-1]),
            "of": len(disc) - 1,
            "majority_class_share": 0.2,
            "x_nearest_centroid": "A",
        },
        "count_regime": {
            "references_retained_pct": {
                c: {s: [10.0 + i, 20.0 + i] for s in SOURCES}
                for i, c in enumerate(CLASSES)
            },
            "x_nuclei_pct_dmso_ec80": 44.0,
        },
    }  # fmt: skip
    (bo / "assessment.json").write_text(
        json.dumps(assessment, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    ap.add_argument(
        "--bonus", default="complete", choices=["complete", "incomplete", "none"]
    )
    args = ap.parse_args()
    out = make_run(
        args.run_dir.parent,
        args.run_dir.name,
        None if args.bonus == "none" else args.bonus,
    )
    print(out)
