"""Independent real 4T1 reference and isolation checks for the public P1 APIs."""

import csv
import hashlib
import json
import shutil
import subprocess
import sys
import tomllib
from itertools import combinations
from math import sqrt
from pathlib import Path
from statistics import correlation, mean, median, stdev, variance

import pandas as pd
import pytest

from enamine.ingest.read import read_main
from enamine.warmup.select import fit, transform


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def indexed(rows, field):
    result = {row[field]: row for row in rows}
    assert len(rows) == len(result)
    return result


def close(actual, expected):
    assert float(actual) == pytest.approx(expected, abs=1e-10, rel=1e-8)


def check_selection(selection, raw, snapshot):
    features = sorted(
        read_csv(Path("contracts/main_features.csv")), key=lambda f: int(f["priority"])
    )
    assert list(selection) == [f["feature_id"] for f in features]
    kept = {}
    z = {well: [] for well in raw}
    low_cv = []
    controls = ["B02", "B03", "B04", "B05"]
    for feature in features:
        fid, label = feature["feature_id"], feature["source_label"]
        values = {well: float(row[label]) for well, row in raw.items()}
        vector = list(values.values())
        assert len(set(vector)) > 1
        dmso = [values[well] for well in controls]
        center, sd = mean(dmso), stdev(dmso)
        cv = sd / abs(center)
        record = selection[fid]
        close(record["var_all"], variance(vector))
        close(record["dmso_mean"], center)
        close(record["dmso_sd"], sd)
        close(record["dmso_cv"], cv)
        if cv < 0.001:
            low_cv.append(fid)
            assert record["decision"] == "drop" and record["reason"] == "low_cv"
            continue
        for previous, retained in kept.items():
            r = correlation(vector, retained)
            if abs(r) > 0.95:
                assert record["decision"] == "drop" and record["reason"] == "correlated"
                assert record["conflict_id"] == previous
                close(record["pearson_r"], r)
                break
        else:
            kept[fid] = vector
            assert record["decision"] == "keep"
            for well, value in values.items():
                z[well].append((value - center) / sd)
    assert low_cv == snapshot["cv_dropped"]
    assert list(kept) == snapshot["retained_ids"]
    assert [
        len(features),
        len(selection),
        len(features) - len(low_cv),
        len(kept),
    ] == snapshot["steps"]

    return z


@pytest.fixture(scope="module")
def source_4t1():
    snapshot = json.loads(Path("contracts/snapshot.json").read_text())["main"]
    source = Path("data/raw/main-task") / snapshot["file"]
    if not source.is_file():
        pytest.skip("Local organizer 4T1 CSV unavailable")
    assert hashlib.sha256(source.read_bytes()).hexdigest() == snapshot["sha256"]
    return source


def test_real_warmup_reference(tmp_path, source_4t1):
    snapshot = json.loads(Path("contracts/snapshot.json").read_text())["main"]
    raw = {row["Row"] + row["Column"].zfill(2): row for row in read_csv(source_4t1)}
    mapping = indexed(read_csv(Path("contracts/main_map.csv")), "well")
    assert raw.keys() == mapping.keys() and len(raw) == 52
    for i in range(2, 6):
        assert mapping[f"B0{i}"]["condition_id"] == "dmso"
        assert mapping[f"O0{i}"]["condition_id"] == "cmpd2_ec20"

    config = run_cli(tmp_path, "qa01")
    check_output(tmp_path / "qa01/main", config, snapshot, raw, mapping)


def run_cli(tmp_path, run_id, raw_dir=Path("data/raw")):
    config = tmp_path / "base.toml"
    base = Path("configs/base.toml").read_text()
    base = base.replace('"outputs"', json.dumps(str(tmp_path)))
    base = base.replace('"data/raw"', json.dumps(str(raw_dir)))
    config.write_text(base)
    assert Path(tomllib.loads(base)["outputs"]) == tmp_path
    assert Path(tomllib.loads(base)["raw"]) == raw_dir
    subprocess.run(
        [
            sys.executable,
            "-m",
            "enamine",
            "warmup",
            "--config",
            str(config),
            "--run-id",
            run_id,
        ],
        check=True,
    )
    return config


def test_real_warmup_ignores_bonus(tmp_path, source_4t1):
    raw = tmp_path / "raw"
    (raw / "main-task").mkdir(parents=True)
    shutil.copyfile(source_4t1, raw / "main-task" / source_4t1.name)
    run_cli(tmp_path, "alone", raw)
    bonus = json.loads(Path("contracts/snapshot.json").read_text())["bonus"]
    (raw / "bonus-task").mkdir()
    shutil.copyfile(
        "tests/fixtures/synthetic/bonus/input.csv", raw / "bonus-task" / bonus["file"]
    )
    run_cli(tmp_path, "withbonus", raw)
    files = list((tmp_path / "alone/main").glob("*.csv"))
    assert len(files) == 6
    for file in files:
        other = tmp_path / "withbonus/main" / file.name
        assert (
            hashlib.sha256(file.read_bytes()).digest()
            == hashlib.sha256(other.read_bytes()).digest()
        )


@pytest.mark.parametrize(
    "ec,full_size,no_counts_size",
    [("EC20", 117, 116), ("EC50", 99, 98), ("EC90", 104, 104)],
)
def test_real_fit_isolation(source_4t1, ec, full_size, no_counts_size):
    wells = read_main(source_4t1, Path("contracts"))
    features = pd.read_csv("contracts/main_features.csv")
    held_out = wells.ec.eq(ec)
    train, test = wells[~held_out], wells[held_out]
    assert len(train) == 36 and len(test) == 16
    changed = wells.copy()
    changed.loc[held_out, features.feature_id] += 12345

    def digest(selection):
        return hashlib.sha256(selection.to_csv(index=False).encode()).digest()

    for excluded, size in [((), full_size), (("f001", "f088"), no_counts_size)]:
        selection = fit(train, features, excluded)
        before = digest(selection)
        selected = selection.loc[selection.decision == "keep", "feature_id"].tolist()
        assert len(selected) == size and set(selected).isdisjoint(excluded)
        original = transform(test, selection)
        altered = transform(changed[held_out], selection)
        assert original.shape == altered.shape == (16, size + 2)
        assert list(original) == list(altered) == ["well", "condition_id", *selected]
        assert (altered[selected] > original[selected]).all().all()
        assert digest(selection) == before
        assert digest(fit(changed[~held_out], features, excluded)) == before


def check_output(out, config, snapshot, raw, mapping):
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["run_id"] == "qa01"
    assert manifest["input_sha256"] == snapshot["sha256"]
    assert manifest["config_sha256"] == hashlib.sha256(config.read_bytes()).hexdigest()
    assert manifest["synthetic"] is False
    assert manifest["ddof"] == 1 and manifest["n_features"] == 108
    assert manifest["selection_steps"] == snapshot["steps"]
    schema = json.loads(Path("contracts/io.json").read_text())["csv"]
    tables = {}
    for filename, fields in schema.items():
        if filename.startswith("main/"):
            rows = read_csv(out.parent / filename)
            assert list(rows[0]) == fields
            tables[Path(filename).stem] = rows

    wells = indexed(tables["wells"], "well")
    z_wells = indexed(tables["z_wells"], "well")
    assert wells.keys() == z_wells.keys() == raw.keys()
    z = check_selection(indexed(tables["selection"], "feature_id"), raw, snapshot)
    features = read_csv(Path("contracts/main_features.csv"))
    for well, metadata in mapping.items():
        for field in ("condition_id", "compound", "ec", "replicate"):
            assert wells[well][field] == metadata[field]
        for feature in features:
            close(
                wells[well][feature["feature_id"]],
                float(raw[well][feature["source_label"]]),
            )
        assert z_wells[well]["condition_id"] == metadata["condition_id"]
        for fid, value in zip(snapshot["retained_ids"], z[well], strict=True):
            close(z_wells[well][fid], value)

    summary = indexed(tables["warmup"], "condition_id")
    profiles = indexed(tables["profiles"], "condition_id")
    assert summary.keys() == profiles.keys() == snapshot["conditions"].keys()
    pairs = {(p["condition_id"], p["well_a"], p["well_b"]): p for p in tables["pairs"]}
    assert len(pairs) == len(tables["pairs"]) == 78
    counts = {well: float(row["Nuclei Nuclei Count wv1"]) for well, row in raw.items()}
    control = mean(counts[f"B0{i}"] for i in range(2, 6))
    for condition, row in summary.items():
        group = sorted(w for w, m in mapping.items() if m["condition_id"] == condition)
        assert len(group) == int(row["n_wells"]) == 4
        assert all(
            row["compound"] == mapping[w]["compound"] and row["ec"] == mapping[w]["ec"]
            for w in group
        )
        assert int(row["n_features"]) == 108
        values = [counts[w] for w in group]
        close(row["count_mean"], mean(values))
        close(row["count_cv"], stdev(values) / abs(mean(values)))
        close(row["count_pct_dmso"], 100 * mean(values) / control)
        profile = [
            median(column) for column in zip(*(z[w] for w in group), strict=True)
        ]
        for fid, value in zip(snapshot["retained_ids"], profile, strict=True):
            close(profiles[condition][fid], value)
        close(row["rms"], sqrt(mean(value**2 for value in profile)))
        correlations = []
        for a, b in combinations(group, 2):
            r = correlation(z[a], z[b])
            close(pairs[condition, a, b]["r"], r)
            correlations.append(r)
        assert int(row["valid_pairs"]) == 6
        close(row["median_r"], median(correlations))
        assert row["signal"] == ("signal" if median(correlations) >= 0.8 else "weak")
