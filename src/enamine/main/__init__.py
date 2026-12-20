"""Plan B · analysis of the 4T1 plate.

``run`` reads the ``main/`` stage of one run and writes ``analysis/``. When
Person 1 has already published ``selection.csv``, ``profiles.csv`` and
``warmup.csv``, those tables are used as they are. Without them the warm-up is
recomputed locally with the same A2 rules, and the manifest says so: a local
recount is a development aid, never a finished integration.

Submodules are imported inside the call, so importing the package never fails
because a neighbouring stage is still a stub. The manifest is written with the
shared ``pack/manifest.py::write_manifest`` of Person 1 as soon as that module
is available; the local fallback below repeats its field set exactly, so a
stage produced before the branches meet still passes ``pack/verify.py``.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import tomllib
from pathlib import Path

DEFAULT_SCHEMA_VERSION = "1.0"
STAGE = "analysis"
REQUIRED_META = ("well", "condition_id", "compound", "ec", "replicate")
TABLES = (
    "dose.csv",
    "drivers.csv",
    "channels.csv",
    "overlap.csv",
    "validation.csv",
    "sensitivity.csv",
    "findings.csv",
)

__all__ = ["DEFAULT_SCHEMA_VERSION", "STAGE", "run"]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _plain(value):
    """JSON without NaN: a non-finite number is NA, and NA is null per the contract."""
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        return _plain(value.item())
    return value


def _dump_json(path: Path, payload: object) -> None:
    text = json.dumps(_plain(payload), ensure_ascii=False, allow_nan=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8")


def _code_hash() -> str:
    """Digest of every source file of the package, as pack/manifest.py computes it."""
    root = Path(__file__).resolve().parents[1]
    sources = {
        item.relative_to(root).as_posix(): _sha256(item)
        for item in sorted(root.rglob("*.py"))
    }
    return hashlib.sha256(json.dumps(sources, sort_keys=True).encode()).hexdigest()


def _inventory(out: Path) -> list[dict]:
    """Stage inventory in the shared shape: path, sha256, rows, size_bytes."""
    files = []
    for path in sorted(out.rglob("*")):
        if path.is_dir() or path == out / "manifest.json":
            continue
        rows = None
        if path.suffix == ".csv":
            with path.open(encoding="utf-8", newline="") as stream:
                reader = csv.reader(stream, strict=True)
                if not next(reader, None):
                    raise ValueError(f"Missing header: {path}")
                rows = sum(1 for _ in reader)
        files.append(
            {
                "path": path.relative_to(out).as_posix(),
                "sha256": _sha256(path),
                "rows": rows,
                "size_bytes": path.stat().st_size,
            }
        )
    return files


def _write_manifest(out: Path, metadata: dict) -> Path:
    """Prefer the shared writer of Person 1, fall back to the same field set."""
    try:
        from enamine.pack.manifest import write_manifest
    except ImportError:
        write_manifest = None
    if write_manifest is not None:
        return write_manifest(out, metadata)

    lock = Path("uv.lock")
    info = {
        "run_id": out.parent.name,
        "stage": metadata.get("stage", out.name),
        "schema_version": DEFAULT_SCHEMA_VERSION,
        "input_sha256": None,
        "config_sha256": None,
        "code_sha256": _code_hash(),
        "lock_sha256": _sha256(lock) if lock.is_file() else None,
        "upstream_sha256": {},
        "status": "complete",
        "warnings": [],
    }
    info.update(metadata)
    info["artifacts"] = _inventory(out)
    path = out / "manifest.json"
    with path.open("x", encoding="utf-8") as stream:
        stream.write(
            json.dumps(_plain(info), ensure_ascii=False, allow_nan=False, indent=2)
            + "\n"
        )
    return path


def _locate(name: str, start: Path) -> Path | None:
    """Find a shared file next to the working directory or above the config."""
    candidates = [
        Path(name),
        start / name,
        start.parent / name,
        start.parent.parent / name,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _load_config(config: Path) -> dict[str, object]:
    if not config.is_file():
        raise FileNotFoundError(f"config not found: {config}")
    values = tomllib.loads(config.read_text(encoding="utf-8"))
    base = config.parent / "base.toml"
    merged: dict[str, object] = {}
    if base.is_file():
        merged.update(tomllib.loads(base.read_text(encoding="utf-8")))
    merged.update(values)
    return merged


def _schema_version(contracts: Path) -> str:
    """The authoritative version lives in the contract, not in this module."""
    path = contracts / "io.json"
    if not path.is_file():
        return DEFAULT_SCHEMA_VERSION
    return str(
        json.loads(path.read_text(encoding="utf-8")).get(
            "version", DEFAULT_SCHEMA_VERSION
        )
    )


def _check_manifest(
    main_dir: Path, expected: str
) -> tuple[dict[str, object], list[str]]:
    path = main_dir / "manifest.json"
    if not path.is_file():
        return {}, [
            f"upstream manifest absent in {main_dir.name}, stage A not verified"
        ]
    manifest = json.loads(path.read_text(encoding="utf-8"))
    version = str(manifest.get("schema_version", ""))
    if version != expected:
        raise ValueError(
            f"incompatible upstream manifest: schema_version {version!r}, expected {expected!r}"
        )
    stage = str(manifest.get("stage", ""))
    if stage != "main":
        raise ValueError(
            f"incompatible upstream manifest: stage {stage!r}, expected 'main'"
        )
    return manifest, []


def _read_wells(main_dir: Path):
    import pandas as pd

    path = main_dir / "wells.csv"
    if not path.is_file():
        raise FileNotFoundError(f"missing input table: {path}")
    wells = pd.read_csv(path)
    missing = [name for name in REQUIRED_META if name not in wells.columns]
    if missing:
        raise ValueError(
            f"wells.csv is missing required metadata column(s): {', '.join(missing)}"
        )
    if wells["well"].duplicated().any():
        raise ValueError("wells.csv contains duplicate well identifiers")
    numeric = [name for name in wells.columns if name not in REQUIRED_META]
    wells[numeric] = wells[numeric].astype("float64")
    return wells


def _count_feature(config: dict[str, object], features) -> str:
    label = str(config.get("count_column", "Nuclei Nuclei Count wv1"))
    match = features[features["source_label"].astype(str) == label]
    if match.empty:
        raise ValueError(f"count column {label!r} is not listed in main_features.csv")
    return str(match["feature_id"].iloc[0])


def _dataset_of(
    config: dict[str, object],
    manifest: dict[str, object],
    contracts: Path,
    wells_sha: str,
) -> str:
    declared = str(config.get("dataset", "auto")).lower()
    if declared in {"real", "synthetic"}:
        return declared
    snapshot_path = contracts / "snapshot.json"
    if snapshot_path.is_file() and manifest:
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        if str(manifest.get("input_sha256", "")) == snapshot["main"]["sha256"]:
            return "real"
    del wells_sha
    return "synthetic"


def run(main_dir: Path, out: Path, config: Path, *, run_id: str | None = None) -> Path:
    """Produce ``analysis/`` for one run and return the path of its manifest."""
    import pandas as pd

    from . import effects, plots
    from . import overlap as overlap_mod
    from . import selection as sel
    from . import validation as val

    main_dir, out, config = Path(main_dir), Path(out), Path(config)
    settings = _load_config(config)
    contracts = _locate(str(settings.get("contracts", "contracts")), config.parent)
    if contracts is None:
        raise FileNotFoundError("contracts directory not found")
    features = pd.read_csv(contracts / "main_features.csv")

    schema_version = _schema_version(contracts)
    upstream, warnings = _check_manifest(main_dir, schema_version)
    wells = _read_wells(main_dir)
    wells_sha = _sha256(main_dir / "wells.csv")
    dataset = _dataset_of(settings, upstream, contracts, wells_sha)
    if "synthetic" in settings:
        dataset = "synthetic" if bool(settings["synthetic"]) else "real"
    if dataset == "synthetic":
        warnings.append(
            "dataset=synthetic: numbers come from tests/fixtures, control value 108 does not apply"
        )

    rules = sel.Rules.from_config(
        {**settings, "count_feature": _count_feature(settings, features)}
    )
    tie_tolerance = float(settings.get("tie_tolerance", 1e-12))
    top_k = tuple(int(value) for value in settings.get("top_k", (10, 5)))

    published = {
        name: main_dir / f"{name}.csv"
        for name in ("selection", "profiles", "warmup")
        if (main_dir / f"{name}.csv").is_file()
    }
    if len(published) == 3:
        selection = pd.read_csv(published["selection"])
        profiles = pd.read_csv(published["profiles"]).set_index("condition_id")
        warmup = pd.read_csv(published["warmup"])
        source = "upstream"
    else:
        tables = sel.recompute(wells, features, rules=rules)
        selection, profiles, warmup = (
            tables["selection"],
            tables["profiles"],
            tables["warmup"],
        )
        source = "local_recount"
        warnings.append(
            "warm-up recomputed locally with the A2 rules: selection.csv, profiles.csv and "
            "warmup.csv were not published by stage A"
        )

    compounds = val.compound_order(wells, {"compounds": settings.get("compounds")})
    dose = effects.dose_summary(
        warmup, profiles, tie_tolerance=tie_tolerance, compounds=compounds
    )
    drivers = effects.rank_drivers(profiles, features)
    channels = effects.channel_summary(profiles, features)
    overlap = overlap_mod.compare_profiles(profiles, features, top_k, warmup=warmup)
    outcome = val.evaluate(
        wells,
        features,
        {
            **val.default_rules(),
            "tie_tolerance": tie_tolerance,
            "ddof": rules.ddof,
            "cv_min": rules.cv_min,
            "abs_r_max": rules.abs_r_max,
            "count_feature": rules.count_feature,
            "methods": list(settings.get("methods", val.METHODS)),
            "levels": [
                str(level).upper() for level in settings.get("levels", val.LEVELS)
            ],
            "no_counts_excluded": [
                str(name)
                for name in settings.get(
                    "no_counts_excluded", val.default_rules()["no_counts_excluded"]
                )
            ],
            "compounds": compounds,
        },
    )
    from . import sensitivity as sens
    from . import summaries

    sensitivity = sens.evaluate_controls(wells, selection, rules=rules)
    baseline = warmup[["condition_id", "compound", "ec", "rms"]]
    summary = sens.order_summary(sensitivity, baseline, tie_tolerance=tie_tolerance)
    findings = _findings(
        dose, drivers, channels, overlap, outcome, summary, warmup, features, profiles
    )

    out.mkdir(parents=True, exist_ok=True)
    written = {
        "dose.csv": dose,
        "drivers.csv": drivers,
        "channels.csv": channels,
        "overlap.csv": overlap,
        "validation.csv": outcome.validation,
        "sensitivity.csv": sensitivity,
        "findings.csv": findings,
        "rms_ranges.csv": summaries.rms_ranges(warmup, sensitivity),
        "method_summary.csv": summaries.method_summary(outcome.validation),
        "method_agreement.csv": summaries.method_agreement(outcome.validation),
        "density_correlations.csv": summaries.density_correlations(
            wells, selection, rules.count_feature
        ),
        "structures.csv": summaries.feature_groups(drivers, features, "structure"),
        "objects.csv": summaries.feature_groups(drivers, features, "object"),
    }
    for name, table in written.items():
        table.to_csv(out / name, index=False, encoding="utf-8", lineterminator="\n")
    _dump_json(out / "folds.json", {"folds": outcome.folds})
    _dump_json(out / "sensitivity_summary.json", summary)
    plots.build_figures(
        out / "figures",
        dose=dose,
        warmup=warmup,
        sensitivity=sensitivity,
        profiles=profiles,
        features=features,
        overlap=overlap,
        validation=outcome.validation,
    )

    parent_manifest = main_dir / "manifest.json"
    return _write_manifest(
        out,
        {
            "run_id": run_id or out.parent.name,
            "stage": STAGE,
            "schema_version": schema_version,
            "synthetic": dataset == "synthetic",
            "input_sha256": wells_sha,
            "config_sha256": _sha256(config),
            "upstream_sha256": (
                {"main": _sha256(parent_manifest)} if parent_manifest.is_file() else {}
            ),
            "status": "complete",
            "warmup_source": source,
            "ddof": rules.ddof,
            "n_features": int((selection["decision"] == "keep").sum()),
            "warnings": warnings,
        },
    )


def _findings(
    dose, drivers, channels, overlap, outcome, summary, warmup, features, profiles
):
    """Four observations in Ukrainian, each with a source, an alternative and a limit."""
    import numpy as np
    import pandas as pd

    from . import validation as val
    from .overlap import diverging_features

    meta = features.set_index("feature_id")
    counts = warmup.set_index("condition_id")
    stability = {row["compound"]: row for row in summary}
    coverage = {row["method"]: row for row in val.coverage(outcome.validation)}
    alternatives = {
        "Piperine": "Зміни AGP за відносно збереженої чисельності можуть відображати форму клітин, гранулярність або сегментацію; канал не розділяє актин, Гольджі та мембрану.",
        "Cmpd 1": "Спільний профіль з іншими речовинами може відображати загальний стрес або зміну щільності, а зменшення числа ядер — сегментацію чи втрату клітин.",
        "Cmpd 2": "При значному зменшенні числа ядер медіана описує малу підмножину об'єктів; можливі відбір клітин, що залишилися, та зміни сегментації.",
        "Cmpd 3": "Пік EC50 і спад EC90 можуть відображати відбір менш змінених клітин при більшому зменшенні числа ядер або неоднакові умови сегментації.",
    }
    rows = []
    for _, line in dose.iterrows():
        compound = str(line["compound"])
        strongest = ""
        for piece in str(line["interpretation"]).split("|"):
            if piece.startswith("strongest="):
                strongest = piece.split("=", 1)[1]
        block = drivers[drivers["condition_id"] == strongest].dropna(subset=["rank"])
        top = block.sort_values("rank").head(3) if not block.empty else block
        names = []
        for _, item in top.iterrows():
            feature_id = str(item["feature_id"])
            label = (
                meta.at[feature_id, "measurement"]
                if feature_id in meta.index
                else feature_id
            )
            names.append(
                f"{feature_id} ({item['object']}, {item['channel']}, {label}, z={item['median_z']:.2f})"
            )
        channel_block = channels[channels["condition_id"] == strongest].dropna(
            subset=["share"]
        )
        lead_channel = (
            channel_block.sort_values("share", ascending=False)["channel"].iloc[0]
            if not channel_block.empty
            else "na"
        )
        pct = (
            float(counts.at[strongest, "count_pct_dmso"])
            if strongest in counts.index
            else np.nan
        )
        signal = (
            str(counts.at[strongest, "signal"])
            if strongest in counts.index
            else "unknown"
        )
        stable = stability.get(compound, {"unchanged": 0, "changed": 0, "unknown": 0})
        decided = coverage.get("full", {"correct": 0, "attempts": 0})
        comparisons = overlap[
            ((overlap.compound_a == compound) | (overlap.compound_b == compound))
            & (overlap.k == 5)
        ]
        pairs = comparisons[
            comparisons.reason.str.contains("nearest_count_pair", na=False)
        ]
        informative = pairs if not pairs.empty else comparisons
        example = informative.sort_values(
            ["profile_r", "ec"], ascending=[False, True]
        ).head(1)
        comparison = ""
        if not example.empty:
            pair = example.iloc[0]
            comparison = (
                f" Пара {pair.compound_a}/{pair.compound_b} на {pair.ec}: "
                f"спільних ID {pair.n_common}, r={pair.profile_r:.3f}, "
                f"збіг знаків={pair.sign_agreement:.3f} (K=5)."
            )
            a = warmup[
                (warmup.compound == pair.compound_a) & (warmup.ec == pair.ec)
            ].condition_id
            b = warmup[
                (warmup.compound == pair.compound_b) & (warmup.ec == pair.ec)
            ].condition_id
            if len(a) and len(b):
                difference = diverging_features(
                    profiles, a.iloc[0], b.iloc[0], features, limit=1
                )
                if difference:
                    item = difference[0]
                    comparison += (
                        f" Найбільша різниця {item['feature_id']}: "
                        f"z={item['z_a']:.2f}/{item['z_b']:.2f}."
                    )
        rows.append(
            {
                "compound": compound,
                "observation": (
                    f"RMS за рівнями EC20/EC50/EC90: {line['rms20']:.3f}/{line['rms50']:.3f}/"
                    f"{line['rms90']:.3f} SD контролю, форма кривої {line['trend']}, перший "
                    f"відтворюваний рівень {line['first_signal_ec']}. Найсильніша умова "
                    f"{strongest or 'не визначено'}: {pct:.1f}% клітин від DMSO, провідний канал "
                    f"{lead_channel}." + comparison
                ),
                "evidence": (
                    f"dose.csv:compound={compound}|drivers.csv:condition_id={strongest}|"
                    f"channels.csv:condition_id={strongest}|warmup:signal={signal}|overlap.csv:compound={compound}|"
                    f"провідні ознаки: {'; '.join(names) if names else 'немає ненульових координат'}"
                ),
                "alternative": (
                    alternatives[compound]
                    + f" Перевірка переносу full: {decided.get('correct', 0)} з {decided.get('attempts', 0)}."
                ),
                "limitation": (
                    f"Один планшет, чотири технічні повтори, три рівні EC. Порядок ефектів "
                    f"стійкий у {stable['unchanged']} з 4 перерахунків контролю "
                    f"(змінився у {stable['changed']}, невизначений у {stable['unknown']}). "
                    f"Статус відтворюваності {strongest or 'невизначеної умови'} — {signal}. Кореляція не доводить причинність."
                ),
            }
        )
    return pd.DataFrame(
        rows,
        columns=["compound", "observation", "evidence", "alternative", "limitation"],
    )
