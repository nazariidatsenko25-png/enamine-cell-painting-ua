"""Shared fixtures for Plan B tests. All values here are synthetic."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[2]
SYNTHETIC_MAIN = REPO / "tests" / "fixtures" / "synthetic" / "main"
CONTRACTS = REPO / "contracts"
CONFIG = REPO / "configs" / "analysis.toml"
BASE_CONFIG = REPO / "configs" / "base.toml"


@pytest.fixture(scope="session")
def contracts() -> Path:
    return CONTRACTS


@pytest.fixture(scope="session")
def io_schema() -> dict[str, list[str]]:
    return json.loads((CONTRACTS / "io.json").read_text(encoding="utf-8"))["csv"]


@pytest.fixture(scope="session")
def features() -> pd.DataFrame:
    return pd.read_csv(CONTRACTS / "main_features.csv")


@pytest.fixture(scope="session")
def synthetic_wells() -> pd.DataFrame:
    """52 x 238 synthetic matrix produced by the shared fixture, never real data."""
    return pd.read_csv(SYNTHETIC_MAIN / "wells.csv")


@pytest.fixture
def synthetic_main_dir(tmp_path: Path) -> Path:
    """Copy of the synthetic main stage, writable per test."""
    stage = tmp_path / "main"
    stage.mkdir(parents=True)
    (stage / "wells.csv").write_bytes((SYNTHETIC_MAIN / "wells.csv").read_bytes())
    return stage


@pytest.fixture(scope="session")
def config_path() -> Path:
    return CONFIG


@pytest.fixture(scope="session")
def synthetic_tables(
    synthetic_wells: pd.DataFrame, features: pd.DataFrame
) -> dict[str, pd.DataFrame]:
    """Warm-up chain recomputed locally on synthetic input, never on real data."""
    from enamine.main import selection

    return selection.recompute(synthetic_wells, features)


@pytest.fixture(scope="session")
def synthetic_profiles(synthetic_tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return synthetic_tables["profiles"]


@pytest.fixture(scope="session")
def synthetic_warmup(synthetic_tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return synthetic_tables["warmup"]


@pytest.fixture(scope="session")
def synthetic_selection(synthetic_tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return synthetic_tables["selection"]


def frame(rows: dict[str, list[float]], index: list[str]) -> pd.DataFrame:
    out = pd.DataFrame(rows, index=index)
    out.index.name = "condition_id"
    return out


@pytest.fixture
def tiny_features() -> pd.DataFrame:
    """Five features over three channels, one channel deliberately empty."""
    return pd.DataFrame(
        [
            ("f001", "Nuclei Nuclei Count wv1", "Nuclei", "Nuclei Count", "wv1", 1, 1),
            ("f002", "Nuclei Area wv1", "Nuclei", "Area", "wv1", 2, 0),
            ("f003", "Cells Area wv3", "Cells", "Area", "wv3", 3, 0),
            ("f004", "Cells Intensity wv3", "Cells", "Intensity", "wv3", 4, 0),
            ("f005", "Organelles Count wv4", "Organelles", "Count", "wv4", 5, 0),
        ],
        columns=[
            "feature_id",
            "source_label",
            "object",
            "measurement",
            "channel",
            "priority",
            "is_direct_count",
        ],
    )


@pytest.fixture
def tiny_wells() -> pd.DataFrame:
    """Eight wells with a borderline control CV and an exact 0.95 pair.

    ``f002`` carries a deliberately tiny control CV, ``f004`` is built to
    correlate with ``f003`` at exactly 0.95 over all eight rows.
    """
    import numpy as np

    x = np.arange(8, dtype=float)
    centred = x - x.mean()
    orthogonal = np.array([1.0, -1.0, -1.0, 1.0, 1.0, -1.0, -1.0, 1.0])
    target = 0.95
    f004 = (
        target * centred / np.linalg.norm(centred)
        + np.sqrt(1.0 - target**2) * orthogonal / np.linalg.norm(orthogonal)
    ) * 10.0 + 50.0
    delta = 0.0866025403784439
    return pd.DataFrame(
        {
            "well": ["B02", "B03", "B04", "B05", "C02", "C03", "C04", "C05"],
            "condition_id": ["dmso"] * 4 + ["a_ec20"] * 4,
            "compound": ["DMSO"] * 4 + ["A"] * 4,
            "ec": [""] * 4 + ["EC20"] * 4,
            "replicate": [1, 2, 3, 4, 1, 2, 3, 4],
            "f001": [100.0, 120.0, 80.0, 100.0, 60.0, 70.0, 65.0, 55.0],
            "f002": [
                100.0 - delta,
                100.0 + delta,
                100.0 - delta,
                100.0 + delta,
                101.0,
                99.0,
                102.0,
                98.0,
            ],
            "f003": x + 20.0,
            "f004": f004,
            "f005": [5.0, 7.0, 6.0, 8.0, 20.0, 3.0, 15.0, 9.0],
        }
    )


@pytest.fixture
def tie_profiles() -> pd.DataFrame:
    """abs(p) ties on f002/f003 must resolve by feature_id, not by column order."""
    return frame(
        {
            "f001": [0.5, 0.0],
            "f002": [2.0, 0.0],
            "f003": [-2.0, 0.0],
            "f004": [0.0, 3.0],
            "f005": [0.0, -1.0],
        },
        ["a_ec20", "b_ec20"],
    )


@pytest.fixture
def monotone_warmup() -> pd.DataFrame:
    """Known EC order per compound: rising, falling, flat, peak."""
    rows = []
    shapes = {
        "up": [1.0, 2.0, 3.0],
        "down": [3.0, 2.0, 1.0],
        "flat": [1.0, 1.0, 1.0],
        "peak": [1.0, 3.0, 2.0],
    }
    for compound, values in shapes.items():
        for ec, rms in zip(("EC20", "EC50", "EC90"), values, strict=True):
            rows.append(
                {
                    "condition_id": f"{compound}_{ec.lower()}",
                    "compound": compound,
                    "ec": ec,
                    "n_wells": 4,
                    "count_mean": 100.0,
                    "count_cv": 0.1,
                    "count_pct_dmso": 100.0 - rms,
                    "n_features": 5,
                    "rms": rms,
                    "median_r": 0.9 if compound != "flat" else 0.1,
                    "valid_pairs": 6,
                    "signal": "signal" if compound != "flat" else "weak",
                    "reason": "",
                }
            )
    return pd.DataFrame(rows)
