"""Validate stage identity, table contracts and repeatability before release."""

import json
import tomllib
from itertools import combinations, product
from pathlib import Path

import numpy as np
import pandas as pd

from .manifest import code_hash, read_manifest, sha256

BASE = Path("configs/base.toml")
FIGURES = ("dose", "profiles", "overlap", "validation")
KEYS = {
    "wells": "well",
    "selection": "feature_id",
    "profiles": "condition_id",
    "warmup": "condition_id",
    "z_wells": "well",
    "pairs": "condition_id well_a well_b",
    "dose": "compound",
    "findings": "compound",
    "drivers": "condition_id feature_id",
    "channels": "condition_id channel",
    "overlap": "ec compound_a compound_b k",
    "validation": "method condition_id",
    "sensitivity": "condition_id omitted_well",
    "x_profiles": "ec feature_id",
    "x_counts": "condition_id",
    "reference_plan": "ref_id",
    "reference_signs": "ref_id plate_id",
    "evidence": "class_id ec feature_id",
    "decision": "class_id",
    "x_effects": "ec feature_id",
    "joint_observations": "dataset slice plate_id well",
    "joint_compounds": "edge_rule cutoff pattern dataset class_id ref_compound",
    "joint_summary": "edge_rule scope class_id subgroup dataset pattern unit cutoff",
    "joint_sensitivity": "scenario dataset class_id pattern unit",
    "joint_ranking": "class_id",
    "joint_magnitude": "scenario scale class_id",
    "joint_discrimination": "unit dataset ref_compound",
    "joint_decision": "class_id",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def table(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def keys(frame, fields, expected, name):
    actual = list(frame[fields.split()].itertuples(index=False, name=None))
    require(
        len(set(actual)) == len(actual) and set(actual) == set(expected),
        f"Wrong keys: {name}",
    )


def check_main(t, info, plate):
    selected = t["selection"]
    require(selected.decision.isin(["keep", "drop"]).all(), "Invalid decision")
    ids = selected.loc[selected.decision == "keep", "feature_id"].tolist()
    steps = [
        len(selected),
        int((selected.reason != "constant").sum()),
        int((~selected.reason.isin(["constant", "low_cv"])).sum()),
        len(ids),
    ]
    require(
        info["selection_steps"] == steps
        and info["n_features"] == len(ids) > 0
        and info["ddof"] == 1,
        "Selection audit",
    )
    require(
        selected.feature_id.tolist() == [f"f{i:03}" for i in range(1, 239)],
        "Selection IDs",
    )
    for name in ("wells", "z_wells", "warmup", "profiles"):
        fields = [c for c in plate.columns if c in t[name].columns]
        keys(
            t[name],
            " ".join(fields),
            plate[fields].drop_duplicates().itertuples(index=False, name=None),
            name,
        )
    expected = [
        (c, a, b)
        for c, g in plate.groupby("condition_id")
        for a, b in combinations(sorted(g.well), 2)
    ]
    keys(t["pairs"], KEYS["pairs"], expected, "pairs")
    for name, start in (("wells", 5), ("z_wells", 2), ("profiles", 1)):
        require(np.isfinite(t[name].iloc[:, start:].to_numpy(dtype=float)).all(), name)
    warm = t["warmup"]
    require(
        warm.n_wells.eq("4").all() and warm.n_features.eq(str(len(ids))).all(),
        "Warm-up dimensions",
    )
    numeric = warm[["count_mean", "count_pct_dmso", "rms"]].astype(float)
    require(
        np.isfinite(numeric).all().all() and (numeric >= 0).all().all(),
        "Invalid count or RMS",
    )
    for row in warm.itertuples():
        if float(row.count_mean):
            require(
                np.isfinite(float(row.count_cv)) and float(row.count_cv) >= 0,
                "Count CV",
            )
        else:
            require(not row.count_cv and row.reason, "Missing count CV reason")
        pairs = t["pairs"].loc[t["pairs"].condition_id == row.condition_id]
        valid = pairs.r.ne("")
        require(
            valid.sum() == int(row.valid_pairs) and pairs.reason[~valid].ne("").all(),
            "Invalid pairs",
        )
        require(pairs.r[valid].astype(float).between(-1, 1).all(), "Pearson range")
        if valid.all():
            r = np.median(pairs.r.astype(float))
            require(
                np.isclose(float(row.median_r), r, atol=1e-10, rtol=1e-8)
                and row.signal == ("signal" if r >= 0.8 else "weak"),
                "Signal",
            )
        else:
            require(
                row.signal == "unknown" and not row.median_r and row.reason,
                "Undefined signal",
            )
    return ids


def check_analysis(t, plate, upstream, folder):
    treated = plate[plate.condition_id != "dmso"]
    cond = treated.condition_id.unique()
    compounds = sorted(treated.compound.unique())
    features = list(table(upstream / "main/profiles.csv"))[1:]
    for name in ("dose", "findings"):
        keys(t[name], "compound", product(compounds), name)
    for name, values in (
        ("drivers", features),
        ("channels", [f"wv{i}" for i in range(1, 6)]),
        ("sensitivity", ["B02", "B03", "B04", "B05"]),
    ):
        keys(t[name], KEYS[name], product(cond, values), name)
    val = t["validation"]
    keys(
        val,
        KEYS["validation"],
        product(["count", "full", "no_counts"], cond),
        "validation",
    )
    require(val.status.isin(["correct", "wrong", "abstain"]).all(), "validation status")
    truth = treated.drop_duplicates("condition_id").set_index("condition_id")
    require(
        val.truth.eq(val.condition_id.map(truth.compound)).all()
        and val.heldout_ec.eq(val.condition_id.map(truth.ec)).all(),
        "Validation truth or EC mismatch",
    )
    abstain = val.status == "abstain"
    require(
        val.predicted[~abstain].isin(compounds).all()
        and val.status[~abstain]
        .eq(
            np.where(
                val.truth[~abstain].eq(val.predicted[~abstain]), "correct", "wrong"
            )
        )
        .all(),
        "Validation verdict mismatch",
    )
    require(
        (val.predicted.eq("") == abstain).all() and val.reason[abstain].ne("").all(),
        "abstention",
    )
    overlap = t["overlap"].copy()
    overlap[["compound_a", "compound_b"]] = np.sort(
        overlap[["compound_a", "compound_b"]].to_numpy(), axis=1
    )
    keys(
        overlap,
        KEYS["overlap"],
        (
            (ec, a, b, k)
            for ec in treated.ec.unique()
            for a, b in combinations(compounds, 2)
            for k in ("5", "10")
        ),
        "overlap",
    )
    summary = json.loads((folder / "sensitivity_summary.json").read_text())
    require(
        len(summary) == 4
        and {r["compound"] for r in summary} == set(compounds)
        and all(
            sum(r[k] for k in ("changed", "unchanged", "unknown")) == 4 for r in summary
        ),
        "Sensitivity summary",
    )
    folds = json.loads((folder / "folds.json").read_text())
    if isinstance(folds, dict):
        folds = folds["folds"]
    require({f["heldout_ec"] for f in folds} == set(treated.ec), "Missing folds")
    for fold in folds:
        held = plate.ec == fold["heldout_ec"]
        for field, mask in (("train_wells", ~held), ("test_wells", held)):
            require(sorted(fold[field]) == sorted(plate.well[mask]), field)
    for name in FIGURES:
        path = folder / "figures" / f"{name}.png"
        require(path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), str(path))


def check_bonus(t, plate, info, folder):
    from ..bonus import verify_comparison, verify_profile_tables

    keys(
        t["wells"],
        "well condition_id",
        zip(plate.well, plate.condition_id),
        "bonus wells",
    )
    keys(t["x_counts"], "condition_id", product(plate.condition_id.unique()), "counts")
    keys(
        t["x_profiles"],
        KEYS["x_profiles"],
        product(["EC20", "EC50", "EC80"], [f"x{i:03}" for i in range(1, 20)]),
        "X",
    )
    if info["synthetic"]:
        verify_profile_tables(folder)
    else:
        verify_comparison(folder)
    if info["status"] == "complete":
        decisions = t["decision"]
        keys(decisions, "class_id", product("ABCDE"), "decision")
        require(
            decisions.verdict.value_counts().to_dict()
            == {"selected": 1, "rejected": 4},
            "Incomplete exclusions",
        )
        require(set(t["evidence"].class_id) == set("ABCDE"), "Incomplete evidence")
        require(
            {"LINCS", "JUMP"} <= set(t["reference_plan"].dataset), "Missing references"
        )
        require(
            (folder / "moa.md").read_text().strip()
            and (folder / "figures/x.png").is_file(),
            "Missing bonus materials",
        )


def verify_stage(folder, *, upstream=None, config=BASE):
    stage = folder.name
    root = upstream or folder.parent
    cfg = tomllib.loads(config.read_text())
    contracts = Path(cfg["contracts"])
    io = json.loads((contracts / "io.json").read_text())
    info = read_manifest(folder / "manifest.json")
    synthetic = cfg.get("synthetic", False)
    settings = {
        "main": config,
        "analysis": Path("configs/analysis.toml"),
        "bonus": Path("configs/bonus.toml"),
        "demo": Path("configs/frontend.toml"),
    }
    for key, value in {
        "stage": stage,
        "run_id": root.name,
        "schema_version": io["version"],
        "lock_sha256": sha256(Path("uv.lock")),
        "code_sha256": code_hash(),
        "config_sha256": sha256(settings[stage]),
    }.items():
        require(info[key] == value, f"{stage}: {key} mismatch")
    require(info.get("synthetic") is synthetic, f"{stage}: synthetic mismatch")
    require(
        info["status"] == "complete"
        or (stage == "bonus" and info["status"] == "incomplete"),
        f"{stage}: status",
    )
    if stage in ("main", "bonus"):
        snap = json.loads((contracts / "snapshot.json").read_text())[stage]
        digest = (
            sha256(Path("tests/fixtures/synthetic") / stage / "input.csv")
            if synthetic
            else snap["sha256"]
        )
        require(info["input_sha256"] == digest, f"{stage}: input mismatch")
    else:
        parents = (
            ["main"]
            if stage == "analysis"
            else [n for n in ("main", "analysis", "bonus") if (root / n).exists()]
        )
        require(
            set(info["upstream_sha256"]) == set(parents),
            f"{stage}: upstream set mismatch",
        )
        for parent in parents:
            require(
                info["upstream_sha256"].get(parent)
                == sha256(root / parent / "manifest.json"),
                f"{stage}: stale {parent}",
            )
    if stage == "demo":
        from ..frontend.build import load_run, render

        page = folder / "index.html"
        require(page.is_file(), "Missing HTML")
        require(
            page.read_text(encoding="utf-8") == render(load_run(root)),
            "Demo differs from verified run",
        )
        return info
    tables = {}
    for name, fields in io["csv"].items():
        if not name.startswith(stage + "/"):
            continue
        path = folder / Path(name).name
        if (
            stage == "bonus"
            and info["status"] == "incomplete"
            and path.stem not in ("wells", "x_profiles", "x_counts", "x_effects")
            and not path.exists()
        ):
            continue
        df = table(path)
        if synthetic and stage == "main" and path.stem in ("z_wells", "profiles"):
            selected = tables["selection"]
            fields = (
                fields[: fields.index("f001")]
                + selected.loc[selected.decision == "keep", "feature_id"].tolist()
            )
        require(list(df) == fields, f"{name}: wrong schema")
        fields = KEYS[path.stem].split()
        require(not df.duplicated(fields).any(), f"{name}: duplicate key")
        tables[path.stem] = df
    plate = table(contracts / ("bonus_map.csv" if stage == "bonus" else "main_map.csv"))
    if stage == "main":
        ids = check_main(tables, info, plate)
        require(
            list(tables["profiles"])[1:] == ids and list(tables["z_wells"])[2:] == ids,
            "Mask mismatch",
        )
    elif stage == "analysis":
        check_analysis(tables, plate, root, folder)
    else:
        check_bonus(tables, plate, info, folder)
    return info


def verify_delivery(folder):
    """Check the portable inventory and released subset against stage provenance."""
    info = read_manifest(folder / "manifest.json")
    require(
        info.get("stage") == "delivery" and info.get("synthetic") is False,
        "Invalid delivery identity",
    )
    require(info["core_status"] == "complete", "Main delivery incomplete")
    paths = {entry["path"] for entry in info["artifacts"]}
    require(
        info["code_sha256"] == code_hash(folder / "src/enamine")
        and info["lock_sha256"] == sha256(folder / "uv.lock")
        and info["config_sha256"] == sha256(folder / "configs/base.toml"),
        "Delivery code/lock/config mismatch",
    )
    forbidden = {".git", ".venv", "cache", "node_modules", "__pycache__", "raw"}
    require(
        not any(
            forbidden.intersection(Path(path).parts)
            or Path(path).name == "wells.csv"
            or Path(path).name.startswith(".env")
            for path in paths
        ),
        "Forbidden delivery artifact",
    )
    require(
        {"main", "analysis"} <= set(info["upstream_sha256"]), "Missing core provenance"
    )
    require(
        set(info["upstream_sha256"]) <= {"main", "analysis", "bonus", "demo"},
        "Unknown provenance stage",
    )
    require(info["bonus_status"] in {"complete", "incomplete"}, "Invalid bonus status")
    complete_demo = info["demo_status"] == "complete"
    require(
        info["demo_status"] in {"complete", "static"}
        and ("demo/index.html" in paths) == complete_demo
        and ("demo/static.html" in paths) != complete_demo,
        "Demo status/files mismatch",
    )
    require(
        ("demo" in info["upstream_sha256"]) == complete_demo, "Demo provenance mismatch"
    )
    for stage, digest in info["upstream_sha256"].items():
        path = folder / "provenance" / f"{stage}.json"
        require(sha256(path) == digest, f"Wrong provenance: {stage}")
        parent = json.loads(path.read_text())
        require(
            parent["run_id"] == info["run_id"]
            and parent["stage"] == stage
            and parent["synthetic"] is False
            and parent["code_sha256"] == info["code_sha256"]
            and parent["lock_sha256"] == info["lock_sha256"],
            f"Wrong provenance identity: {stage}",
        )
        expected = {entry["path"]: entry for entry in parent["artifacts"]}
        expected_paths = {f"{stage}/{name}" for name in expected if name != "wells.csv"}
        actual_paths = {name for name in paths if name.startswith(stage + "/")}
        require(
            expected_paths == actual_paths, f"Missing or unexpected {stage} materials"
        )
        for name in actual_paths:
            if name.startswith(stage + "/"):
                short = name.removeprefix(stage + "/")
                entry = expected.get(short)
                require(
                    entry is not None and sha256(folder / name) == entry["sha256"],
                    f"Wrong upstream artifact: {name}",
                )
        if stage == "bonus":
            require(parent["status"] == info["bonus_status"], "Bonus status mismatch")
    require(
        ("bonus" in info["upstream_sha256"]) or info["bonus_status"] == "incomplete",
        "Bonus status without stage",
    )
    require(
        ("bonus" in info["upstream_sha256"])
        == any(p.startswith("bonus/") for p in paths),
        "Bonus files/provenance mismatch",
    )
    if info["bonus_status"] == "complete":
        require(
            "bonus/decision.csv" in paths and "bonus/moa.md" in paths,
            "Missing complete bonus",
        )
    if "bonus" in info["upstream_sha256"]:
        require("bonus/assessment.json" in paths, "Missing bonus assessment")
        upstream = json.loads((folder / "provenance/bonus.json").read_text())
        reference_inputs = upstream.get("reference_inputs", {})
        if "coverage.json" in reference_inputs:
            from ..bonus.assessment import _reference_state

            baseline = "references/coverage.json"
            require(
                baseline in paths
                and sha256(folder / baseline) == reference_inputs["coverage.json"],
                "Reference coverage baseline differs from provenance",
            )
            assessment = json.loads((folder / "bonus/assessment.json").read_text())
            have = {p.removeprefix("bonus/") for p in paths if p.startswith("bonus/")}
            coverage = _reference_state(
                folder / "bonus",
                folder / "references",
                have,
                reference_inputs=reference_inputs,
            )
            comparison = (
                "done"
                if "evidence.csv" in have and coverage["computed_signs"] > 0
                else "absent"
            )
            require(
                assessment["references"] == coverage
                and assessment["comparison"] == comparison,
                "Bonus assessment disagrees with archived reference coverage",
            )
            require(
                coverage["status"] == "complete"
                or (
                    assessment["expert_review"]["status"] != "verified"
                    and assessment["leading_hypothesis"] is None
                    and "decision.csv" not in have
                ),
                "Expert assessment requires complete reference coverage",
            )
        expert = {"bonus/decision.csv", "bonus/joint_decision.csv", "bonus/moa.md"}
        require(
            len(expert & paths) in (0, len(expert)),
            "Expert bonus files must travel together",
        )
        if expert <= paths:
            require(
                {
                    "references/reviewed.json",
                    "references/decision.csv",
                    "references/joint_review.csv",
                    "docs/biology/moa.md",
                    "docs/biology/bonus_methodology.md",
                }
                <= paths,
                "Missing reviewed sources of the expert decision",
            )
    require(
        {
            "slides/enamine.pdf",
            "slides/enamine.pptx",
            "slide_sources.csv",
            "slides/slide_sources.csv",
            "slides/slide_claims.csv",
            "slides/slide_manifest.json",
        }
        <= paths,
        "Missing slide materials",
    )
    require(
        sha256(folder / "slide_sources.csv")
        == sha256(folder / "slides/slide_sources.csv"),
        "Slide sources differ",
    )
    slide_info = json.loads((folder / "slides/slide_manifest.json").read_text())
    require(slide_info["run_id"] == info["run_id"], "Slide run mismatch")
    for name in (
        "enamine.pptx",
        "enamine.pdf",
        "slide_sources.csv",
        "slide_claims.csv",
    ):
        require(
            slide_info["artifacts"][name] == sha256(folder / "slides" / name),
            f"Slide artifact mismatch: {name}",
        )
    require(
        {
            "README.md",
            ".python-version",
            "data/README.md",
            "frontend/src/app.js",
            "frontend/src/app.css",
            "frontend/src/index.html",
            "frontend/package-lock.json",
            "docs/biology/biological_interpretation.md",
            "docs/biology/scientific_sources.md",
        }
        <= paths,
        "Missing portable sources or documentation",
    )
    return info


def compare_stage(left, right, a, b):
    for key in (
        "input_sha256",
        "config_sha256",
        "code_sha256",
        "lock_sha256",
        "status",
        "warnings",
        "synthetic",
        "selection_steps",
        "reference_inputs",
    ):
        require(a.get(key) == b.get(key), f"Repeat mismatch: {key}")
    paths = [item["path"] for item in a["artifacts"]]
    require(paths == [item["path"] for item in b["artifacts"]], "Different artifacts")
    for name in paths:
        x, y = left / name, right / name
        if x.suffix == ".csv":
            fields = KEYS.get(x.stem, "").split()
            one, two = table(x), table(y)
            if fields:
                one, two = (
                    df.sort_values(fields).reset_index(drop=True) for df in (one, two)
                )
            require(one.shape == two.shape and list(one) == list(two), name)
            for col in one:
                if one[col].equals(two[col]):
                    continue
                require(
                    col not in fields and (one[col].eq("") == two[col].eq("")).all(),
                    f"{name}: {col}",
                )
                values = [
                    df[col].replace("", np.nan).astype(float) for df in (one, two)
                ]
                require(
                    np.allclose(*values, atol=1e-10, rtol=1e-8, equal_nan=True),
                    f"{name}: {col}",
                )
        elif x.suffix == ".json":
            require(json.loads(x.read_text()) == json.loads(y.read_text()), name)
        elif x.suffix != ".png":
            require(sha256(x) == sha256(y), name)


def verify(run, other=None, stage=None, config=BASE):
    stages = [stage] if stage else ["main", "analysis"]
    if not stage and (
        (run / "bonus").exists() or (other and (other / "bonus").exists())
    ):
        stages.append("bonus")
    report = {"run_id": run.name, "compare": other.name if other else None}
    for name in stages:
        a = verify_stage(run / name, config=config)
        if other:
            require(other.resolve() != run.resolve(), "Cannot compare run with itself")
            b = verify_stage(other / name, config=config)
            compare_stage(run / name, other / name, a, b)
        report[name] = a["status"]
    if not stage and "bonus" not in report:
        report["bonus"] = "incomplete"
    return report
