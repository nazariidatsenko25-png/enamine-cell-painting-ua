"""P3.5 · the X figure is built from the profile tables and nothing else."""

from pathlib import Path

import pandas as pd
import pytest

from enamine.bonus.plots import plot_x
from enamine.bonus.profile import count_summary, summarize
from enamine.bonus.read import BonusInputError

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def wells() -> pd.DataFrame:
    rows = []
    layout = [("dmso", "", i) for i in range(11)]
    layout += [
        (f"x_{ec.lower()}", ec, r) for ec in ("EC20", "EC50", "EC80") for r in range(3)
    ]
    for index, (condition, ec, replicate) in enumerate(layout):
        shift = {"": 0.0, "EC20": 1.0, "EC50": 4.0, "EC80": 9.0}[ec]
        row = {"well": f"W{index:02d}", "condition_id": condition,
               "compound": "X" if ec else "DMSO", "ec": ec, "replicate": replicate}  # fmt: skip
        row |= {f"x{n:03d}": 100.0 + n + shift * (1 if n % 2 else -1) + 0.3 * (index % 5)
                for n in range(1, 20)}  # fmt: skip
        rows.append(row)
    return pd.DataFrame(rows)


def tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    frame = wells()
    return summarize(frame), count_summary(frame)


def test_figure_is_written_as_png(tmp_path: Path) -> None:
    profiles, counts = tables()
    target = plot_x(profiles, counts, tmp_path / "figures" / "x.png")
    assert target == tmp_path / "figures" / "x.png"
    assert target.read_bytes().startswith(PNG_MAGIC)
    assert target.stat().st_size > 10_000


def test_inputs_are_not_changed(tmp_path: Path) -> None:
    profiles, counts = tables()
    before = (profiles.copy(deep=True), counts.copy(deep=True))
    plot_x(profiles, counts, tmp_path / "x.png", decisive=("x002", "x004"))
    pd.testing.assert_frame_equal(profiles, before[0])
    pd.testing.assert_frame_equal(counts, before[1])


def test_figure_is_reproducible(tmp_path: Path) -> None:
    profiles, counts = tables()
    first = plot_x(profiles, counts, tmp_path / "a.png").read_bytes()
    second = plot_x(profiles, counts, tmp_path / "b.png").read_bytes()
    assert first == second


def test_incomplete_profile_is_refused(tmp_path: Path) -> None:
    profiles, counts = tables()
    with pytest.raises(BonusInputError, match="57"):
        plot_x(profiles.iloc[:-1], counts, tmp_path / "x.png")
    with pytest.raises(BonusInputError, match="x777"):
        plot_x(profiles, counts, tmp_path / "x.png", decisive=("x777",))
