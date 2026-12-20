"""Slide data for the five-slide defence deck (Plan D3).

The module reads one run directory, verifies its manifests and picks values that
P1/P2/P3 already computed. It never derives new statistics: the only operations
are lookup by key, rounding for display and counting rows that match a key
(for example ``status=correct`` in ``analysis/validation.csv``).

``slide_data(None)`` returns a template: task facts stay, every run value is a
placeholder. Output feeds ``frontend/scripts/slides.mjs`` (PPTX) and
``slides/slide_sources.csv``.

CLI::

    python -m enamine.frontend.slides --out OUTDIR [--run-dir outputs/final01]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from collections.abc import Callable
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from ..pack.build import matches

PLACEHOLDER = "— (очікує final01)"
PENDING = {"main": "очікує P1", "analysis": "очікує P2", "bonus": "очікує P3"}
STAGES = ("main", "analysis", "bonus")
SOURCES_HEADER = [
    "slide",
    "claim_id",
    "run_id",
    "artifact",
    "row_key",
    "field",
    "display_value",
    "source_url",
]
SYNTHETIC_LABEL = "СИНТЕТИКА — не для захисту"
TEMPLATE_LABEL = "ШАБЛОН — даних ще немає"
TEMPLATE_FRAME = "Дані з'являться після запуску final01"

COMPOUNDS = ["piperine", "cmpd1", "cmpd2", "cmpd3"]
COMPOUND_UK = {
    "piperine": "Піперин",
    "cmpd1": "Cmpd 1",
    "cmpd2": "Cmpd 2",
    "cmpd3": "Cmpd 3",
    "dmso": "DMSO",
}
ECS = ["EC20", "EC50", "EC90"]
FOCUS_EC = (
    "EC90"  # slide 3 shows the strongest designed level; full tables live in the demo
)
CHANNELS = [
    ("wv1", "DNA"),
    ("wv2", "ER"),
    ("wv3", "RNA"),
    ("wv4", "AGP"),
    ("wv5", "Mito"),
]
METHODS = [("count", "count"), ("full", "full"), ("no_counts", "no_counts")]
X_GROUPS = [
    ("dmso", "DMSO"),
    ("x_ec20", "X EC20"),
    ("x_ec50", "X EC50"),
    ("x_ec80", "X EC80"),
]
CLASSES = {
    "A": "A · антимітотичні (мікротрубочки)",
    "B": "B · епігенетичні (HDAC)",
    "C": "C · пошкодження ДНК, топоізомерази",
    "D": "D · мітотичні кінази Aurora/PLK",
    "E": "E · синтез білка та mTOR",
}
TREND_UK = {
    "nondecreasing": "неспадний",
    "nonincreasing": "незростаючий",
    "peak": "пік",
    "trough": "провал",
    "flat": "плоский",
}
SIGNAL_UK = {
    "signal": "signal (відтворюваний)",
    "weak": "weak (слабка відтворюваність)",
    "unknown": "unknown (не визначено)",
}
STATUS_UK = {"correct": "вірно", "wrong": "помилка", "abstain": "відмова"}
VERDICT_UK = {
    "selected": "провідна гіпотеза",
    "rejected": "відхилено",
    "unresolved": "не вирішено",
}
CONFIDENCE_UK = {
    "low": "низька",
    "medium": "середня",
    "moderate": "помірна",
    "high": "висока",
}
STANCE_UK = {
    "leading": "провідна",
    "main_alternative": "головна альтернатива",
    "disfavoured": "менш підтримується",
    "unresolved": "не вирішено",
}
JOINT_ARTIFACTS = (
    "bonus/decision.csv",
    "bonus/evidence.csv",
    "bonus/joint_decision.csv",
    "bonus/joint_sensitivity.csv",
    "bonus/joint_magnitude.csv",
    "bonus/joint_compounds.csv",
    "bonus/x_effects.csv",
    "bonus/assessment.json",
)
BONUS_STATUS_UK = {"complete": "повний", "incomplete": "неповний"}
SELECTION_LABELS = ["виміряно", "без констант", "CV DMSO ≥ 0,001", "|r| ≤ 0,95"]
ROOT = Path(__file__).resolve().parents[3]
# Tables name compounds by slug (piperine) or by plate-map label (Piperine, Cmpd 1).
COMPOUND_COLUMNS = ("compound", "compound_a", "compound_b", "truth", "predicted")


def _slug(value: str) -> str:
    return value.lower().replace(" ", "")


# ---------------------------------------------------------------- formatting
def fmt_num(value: float, digits: int = 2, signed: bool = False) -> str:
    """Ukrainian number: decimal comma, NBSP thousands, true minus sign."""
    text = f"{abs(value):,.{digits}f}".replace(",", "\u00a0").replace(".", ",")
    if value < 0 and text.strip("0,\u00a0"):
        return "−" + text
    return ("+" + text) if signed and value > 0 else text


def fmt_pct(value: float, digits: int = 1, signed: bool = False) -> str:
    return fmt_num(value, digits, signed) + "\u00a0%"


def _float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"non-finite value {text!r}")
    return value


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _feature_labels() -> dict[str, str]:
    path = ROOT / "contracts" / "main_features.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as stream:
        return {r["feature_id"]: r["source_label"] for r in csv.DictReader(stream)}


# ---------------------------------------------------------------- run access
class _Run:
    """Read-only view of one run directory with manifest checks."""

    def __init__(self, run_dir: Path):
        self.dir = Path(run_dir)
        if not self.dir.is_dir():
            raise ValueError(f"run directory not found: {self.dir}")
        self.manifests: dict[str, dict] = {}
        for stage in STAGES:
            stage_dir = self.dir / stage
            path = stage_dir / "manifest.json"
            if path.exists():
                self.manifests[stage] = json.loads(path.read_text(encoding="utf-8"))
            elif stage_dir.is_dir() and any(stage_dir.iterdir()):
                raise ValueError(f"{stage}/ has files but no manifest.json")
        if not self.manifests:
            raise ValueError(f"no stage manifests in {self.dir}")
        ids = {m.get("run_id") for m in self.manifests.values()}
        if ids != {self.dir.name}:
            raise ValueError(
                f"run_id mismatch: manifests {sorted(map(str, ids))}, "
                f"directory {self.dir.name}"
            )
        flags = {bool(m.get("synthetic", False)) for m in self.manifests.values()}
        if len(flags) > 1:
            raise ValueError("mixed synthetic and real stages in one run")
        self.run_id = self.dir.name
        self.mode = "synthetic" if flags == {True} else "real"
        self._cache: dict[str, Any] = {}

    def has(self, artifact: str) -> bool:
        stage = artifact.split("/", 1)[0]
        return stage in self.manifests and (self.dir / artifact).exists()

    def _verify(self, artifact: str) -> Path:
        stage, rel = artifact.split("/", 1)
        path = self.dir / artifact
        if rel == "manifest.json":
            return path
        listed = {
            a.get("path"): a.get("sha256")
            for a in self.manifests[stage].get("artifacts", [])
        }
        sha = listed.get(rel, listed.get(artifact))
        if sha is None:
            raise ValueError(f"{artifact} is not listed in {stage}/manifest.json")
        if sha != _sha(path):
            raise ValueError(f"sha256 mismatch for {artifact}")
        return path

    def load(self, artifact: str) -> Any:
        if artifact not in self._cache:
            path = self._verify(artifact)
            if artifact.endswith(".csv"):
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    reader = csv.DictReader(stream)
                    self._cache[artifact] = (reader.fieldnames or [], list(reader))
            elif artifact.endswith("manifest.json"):
                self._cache[artifact] = self.manifests[artifact.split("/", 1)[0]]
            else:
                self._cache[artifact] = json.loads(path.read_text(encoding="utf-8"))
        return self._cache[artifact]

    def rows(self, artifact: str, row_key: str) -> list[dict]:
        data = self.load(artifact)
        rows = data[1] if artifact.endswith(".csv") else data
        if isinstance(rows, dict):
            rows = [rows]
        if not isinstance(rows, list):
            raise TypeError(f"{artifact} is not a table")
        if row_key == "*":
            return list(rows)
        keys = dict(part.split("=", 1) for part in row_key.split(";"))

        def same(column: str, cell: object, wanted: str) -> bool:
            if column in COMPOUND_COLUMNS:
                return _slug(str(cell)) == _slug(wanted)
            return str(cell) == wanted

        def matches_row(r: dict) -> bool:
            single = {
                k: v for k, v in keys.items() if k not in ("compound_a", "compound_b")
            }
            if not all(same(k, r.get(k, ""), v) for k, v in single.items()):
                return False
            if "compound_a" not in keys:
                return True
            # P2 stores each pair once, in alphabetical order of the labels: either order.
            want = sorted(_slug(keys[k]) for k in ("compound_a", "compound_b"))
            return (
                sorted(_slug(str(r.get(k, ""))) for k in ("compound_a", "compound_b"))
                == want
            )

        return [r for r in rows if matches_row(r)]


# ---------------------------------------------------------------- deck builder
class _Deck:
    def __init__(self, run: _Run | None):
        self.run = run
        self.mode = run.mode if run else "template"
        self.run_id = run.run_id if run else "pending"
        self.slides: list[dict] = []
        self.sources: list[dict] = []
        self.release: list[dict] = []
        self.claims: dict[str, dict] = {}
        self.warnings: list[str] = []

    # one claim = one displayed value with its source
    def claim(
        self,
        slide: dict,
        claim_id: str,
        text: str,
        artifact: str | None,
        row_key: str = "",
        field: str = "",
        pick: Callable[[list[dict]], tuple[str, float | None]] | None = None,
        task: str | None = None,
        group: str = "list",
        meta: dict | None = None,
        note: Callable[[str], str] | None = None,
    ) -> dict:
        item: dict[str, Any] = {
            "claim_id": claim_id,
            "text": text,
            "group": group,
            "meta": meta or {},
            "raw": None,
            "tone": "neutral",
            "source": None,
            "aggregate": getattr(pick, "aggregate", None),
            "algorithm": getattr(
                pick, "__qualname__", "task constant" if artifact is None else "lookup"
            ),
        }
        if artifact is None:  # constant from the official task, no run source
            item.update(value=task or "", status="task", kind="const")
        else:
            item["source"] = {"artifact": artifact, "row_key": row_key, "field": field}
            item["kind"] = "task" if task is not None else "run"
            stage = artifact.split("/", 1)[0]
            if self.run is None:
                item.update(
                    value=task if task is not None else PLACEHOLDER,
                    status="task" if task is not None else "template",
                )
            elif not self.run.has(artifact):
                item.update(value=PENDING[stage], status="pending")
            else:
                rows = self.run.rows(artifact, row_key)
                try:
                    value, raw = pick(rows) if pick else _one(rows, field)
                except ValueError as exc:
                    raise ValueError(f"{artifact} [{row_key}] {field}: {exc}") from exc
                item.update(
                    value=value,
                    raw=raw,
                    status="na" if value.startswith("NA") else "ok",
                )
        if self.run is None and item["status"] != "task":
            item["tone"] = "template"
        if item["source"]:
            shown = (
                note(item["value"])
                if (note and item["status"] == "ok")
                else item["value"]
            )
            self.sources.append(
                {
                    "slide": slide["n"],
                    "claim_id": claim_id,
                    "run_id": self.run_id,
                    **item["source"],
                    "display_value": shown,
                    "source_url": meta.get("url", "") if meta else "",
                }
            )
        self._release_row(slide["n"], claim_id, item)
        if claim_id in self.claims:
            raise ValueError(f"duplicate claim_id {claim_id}")
        self.claims[claim_id] = item
        slide["claims"].append(item)
        return item

    def _release_row(self, n: int, claim_id: str, item: dict) -> None:
        """Row for slide_sources.csv: one value, one cell of a delivered CSV.

        Aggregates (row counts, lists), manifests and wells.csv have no single
        cell in a delivered table, so they stay in ``sources`` only.
        """
        source = item["source"]
        if (
            self.run is None
            or source is None
            or item["status"] != "ok"
            or item["aggregate"]
        ):
            return
        artifact, row_key, field = (
            source["artifact"],
            source["row_key"],
            source["field"],
        )
        if (
            not artifact.endswith(".csv")
            or artifact.endswith("/wells.csv")
            or "*" in row_key
            or not row_key
        ):
            return
        rows = self.run.rows(artifact, row_key)
        if len(rows) != 1:
            return
        row_key = ";".join(
            f"{part.split('=', 1)[0]}={rows[0][part.split('=', 1)[0]]}"
            for part in row_key.split(";")
        )
        fields = field.split(";")
        for name in fields:
            cell = str(rows[0].get(name, ""))
            if not cell:
                continue
            shown = str(item["value"]).replace("\u00a0", "")
            direct = len(fields) == 1 and matches(cell, shown, name)
            # Transformed claims retain an explicit raw-source ID. Their actual
            # display and computation are recorded under claim_id in slide_claims.csv.
            display = shown if direct else cell
            source_id = claim_id if direct else f"{claim_id}.source.{name}"
            self.release.append(
                {
                    "slide": n,
                    "claim_id": source_id,
                    "run_id": self.run_id,
                    "artifact": artifact,
                    "row_key": row_key,
                    "field": name,
                    "display_value": display,
                    "source_url": "",
                }
            )

    def annotation(self, n: int, claim_id: str, text: str, url: str) -> None:
        """External annotation: no artifact, only a statement and its public URL."""
        if self.run is not None:
            self.release.append(
                {
                    "slide": n,
                    "claim_id": claim_id,
                    "run_id": self.run_id,
                    "artifact": "",
                    "row_key": "",
                    "field": "",
                    "display_value": text,
                    "source_url": url,
                }
            )

    def slide(self, n: int, title: str, owner: str) -> dict:
        slide = {
            "n": n,
            "title": title,
            "owner": owner,
            "claims": [],
            "visual": {},
            "conclusion": "",
            "limitation": "",
            "notes": "",
        }
        self.slides.append(slide)
        return slide

    def v(self, claim_id: str) -> str:
        """Value for conclusions and speaker notes; missing values read as a bracket."""
        item = self.claims[claim_id]
        if item["status"] == "template":
            return "[значення з final01]"
        if item["status"] == "pending":
            return f"[{item['value']}]"
        return item["value"]

    def ok(self, *claim_ids: str) -> bool:
        return all(self.claims[c]["status"] == "ok" for c in claim_ids)

    def ready(self, claim_ids: list[str]) -> bool:
        return all(self.claims[c]["status"] in ("ok", "na") for c in claim_ids)


# value pickers ------------------------------------------------------------------
def _one(rows: list[dict], field: str) -> tuple[str, float | None]:
    row = _single(rows)
    text = str(row.get(field, ""))
    return (text, None) if text else ("NA", None)


def _single(rows: list[dict]) -> dict:
    if len(rows) != 1:
        raise ValueError(f"matched {len(rows)} rows, expected 1")
    return rows[0]


def num(
    field: str,
    digits: int = 2,
    signed: bool = False,
    pct: bool = False,
    scale: float = 1.0,
    reason_field: str = "reason",
):
    def pick(rows: list[dict]) -> tuple[str, float | None]:
        row = _single(rows)
        text = row.get(field)
        if text in ("", None):
            why = row.get(reason_field) or ""
            return ("NA (" + why + ")" if why else "NA"), None
        raw = _float(str(text)) * scale
        shown = fmt_pct(raw, digits, signed) if pct else fmt_num(raw, digits, signed)
        return shown, raw

    return pick


def word(field: str, mapping: dict[str, str]):
    def pick(rows: list[dict]) -> tuple[str, float | None]:
        text = str(_single(rows).get(field, ""))
        return (mapping.get(text, text), None) if text else ("NA", None)

    return pick


def count(total: int | None = None, of: str = "/"):
    """Count rows matching the key (zero rows is a valid answer)."""

    def pick(rows: list[dict]) -> tuple[str, float | None]:
        n = len(rows)
        if total is None:
            return str(n), float(n)
        return f"{n}{of}{total}", float(n)

    pick.aggregate = "count"
    return pick


def listing(field: str):
    def pick(rows: list[dict]) -> tuple[str, float | None]:
        values = sorted(str(r.get(field, "")) for r in rows)
        return (
            (f"{len(values)}: " + ", ".join(values), float(len(values)))
            if values
            else ("NA", None)
        )

    pick.aggregate = "list"
    return pick


# ---------------------------------------------------------------- slides
def _total(deck: _Deck, artifact: str, row_key: str) -> int | None:
    if deck.run is None or not deck.run.has(artifact):
        return None
    return len(deck.run.rows(artifact, row_key))


def _slide1(deck: _Deck) -> None:
    s = deck.slide(1, "Метод і допуск: усі 52 лунки, 13 умов", "P1")
    w, wu, man = "main/wells.csv", "main/warmup.csv", "main/manifest.json"
    deck.claim(
        s,
        "s1.wells",
        "Лунок в аналізі (планшет 16×24)",
        w,
        "*",
        "well",
        count(),
        task="52",
        group="facts",
    )
    deck.claim(
        s,
        "s1.controls",
        "Контролі DMSO",
        w,
        "condition_id=dmso",
        "well",
        listing("well"),
        task="4: B02, B03, B04, B05",
        group="facts",
    )
    deck.claim(
        s,
        "s1.orow",
        "Cmpd 2 EC20 стоїть у ряду O (K відсутній)",
        w,
        "condition_id=cmpd2_ec20",
        "well",
        listing("well"),
        task="4: O02, O03, O04, O05",
        group="facts",
    )
    deck.claim(
        s,
        "s1.conditions",
        "Умов по 4 лунки",
        wu,
        "*",
        "condition_id",
        count(),
        task="13",
        group="facts",
    )
    steps = []
    raw_steps = None
    if deck.run is not None and deck.run.has(man):
        raw_steps = deck.run.load(man).get("selection_steps")
    n_steps = len(raw_steps) if isinstance(raw_steps, list) else 4
    for i in range(n_steps):
        label = SELECTION_LABELS[i] if n_steps == 4 else f"крок {i + 1}"

        def pick(_rows, i=i):
            value = raw_steps[i] if raw_steps else None
            return (
                (str(int(value)), float(value)) if value is not None else ("NA", None)
            )

        task = "238" if i == 0 else None
        cid = f"s1.step{i + 1}"
        deck.claim(
            s,
            cid,
            label,
            man,
            "stage=main",
            f"selection_steps[{i}]",
            pick if deck.run is not None else None,
            task=task,
            group="flow",
        )
        steps.append(cid)
    deck.claim(
        s,
        "s1.signal",
        "Умов зі статусом signal (median_r ≥ 0,8)",
        wu,
        "signal=signal",
        "signal",
        count(_total(deck, wu, "*"), " з "),
        group="callout",
    )
    o = "condition_id=cmpd2_ec20"
    deck.claim(s, "s1.o_rms", "RMS", wu, o, "rms", num("rms", 2), group="o")
    deck.claim(
        s, "s1.o_r", "median_r", wu, o, "median_r", num("median_r", 2), group="o"
    )
    deck.claim(
        s,
        "s1.o_signal",
        "Статус",
        wu,
        o,
        "signal",
        word("signal", SIGNAL_UK),
        group="o",
    )
    deck.claim(
        s,
        "s1.o_pct",
        "Клітин від DMSO",
        wu,
        o,
        "count_pct_dmso",
        num("count_pct_dmso", 1, pct=True),
        group="o",
    )
    deck.claim(
        s,
        "s1.o_cv",
        "CV числа ядер",
        wu,
        o,
        "count_cv",
        num("count_cv", 1, pct=True, scale=100.0),
        group="o",
        note=lambda shown: _cv_note(deck, shown, o),
    )
    deck.claim(
        s,
        "s1.dmso_rms",
        "RMS DMSO (базовий рівень)",
        wu,
        "condition_id=dmso",
        "rms",
        num("rms", 2),
        group="o",
    )
    s["visual"] = {
        "steps": steps,
        "plate_rows": list("BCDEFGHIJKLMNO"),
        "plate_cols": [2, 3, 4, 5],
    }
    if deck.mode == "template":
        s["conclusion"] = (
            "Висновок з'явиться після запуску final01: F ознак після відбору, "
            "кількість умов зі статусом signal і приклад ряду O."
        )
    else:
        s["conclusion"] = (
            f"Збережено всі лунки ({deck.v('s1.wells')}), ознак після відбору — "
            f"{deck.v(steps[-1])}. Сильний ефект ≠ відтворюваність: у ряду O "
            f"RMS {deck.v('s1.o_rms')} при median_r {deck.v('s1.o_r')}."
        )
    s["limitation"] = (
        "Один планшет, 4 технічні повтори на умову, median_r з 6 пар лунок. "
        "z центровано за середнім DMSO, тому RMS DMSO не дорівнює нулю."
    )
    s["notes"] = (
        "Почнемо з допуску. Ми зберегли всі лунки — "
        f"{deck.v('s1.wells')}, жодну слабку не видалили. Cmpd 2 EC20 стоїть у ряду O, "
        "ряду K на планшеті немає — це перевірено за картою. Контроль — чотири лунки DMSO "
        "B02–B05, саме вони задають центр і SD для z. Журнал відбору: "
        + " → ".join(deck.v(c) for c in steps)
        + " ознак; пороги CV 0,001 і |r| 0,95 включно. Для кожної з 13 умов рахуємо медіанний "
        "профіль, RMS і median_r з шести пар лунок. Приклад ряду O: RMS "
        f"{deck.v('s1.o_rms')}, median_r {deck.v('s1.o_r')}, статус {deck.v('s1.o_signal')}. "
        "Тобто великий ефект ще не означає відтворюваність. Обмеження: один планшет і "
        "технічні повтори."
    )


def _cv_note(deck: _Deck, shown: str, row_key: str) -> str:
    raw = deck.run.rows("main/warmup.csv", row_key)[0]["count_cv"] if deck.run else ""
    return f"{shown} (count_cv={_float(raw):.4f}×100)" if raw else shown


def _slide2(deck: _Deck) -> None:
    s = deck.slide(2, "Дози: RMS і число клітин за EC20 / EC50 / EC90", "P2")
    dose, wu = "analysis/dose.csv", "main/warmup.csv"
    rms_ids, pct_ids, rows = [], [], []
    for c in COMPOUNDS:
        for ec in ECS:
            cid = f"s2.rms.{c}.{ec.lower()}"
            field = "rms" + ec[2:]
            deck.claim(
                s,
                cid,
                f"RMS {COMPOUND_UK[c]} {ec}",
                dose,
                f"compound={c}",
                field,
                num(field, 2),
                group="chart:rms",
                meta={"series": ec, "category": c},
            )
            rms_ids.append(cid)
            pid = f"s2.pct.{c}.{ec.lower()}"
            deck.claim(
                s,
                pid,
                f"Клітин від DMSO {COMPOUND_UK[c]} {ec}",
                wu,
                f"condition_id={c}_{ec.lower()}",
                "count_pct_dmso",
                num("count_pct_dmso", 0, pct=True),
                group="chart:pct",
                meta={"series": ec, "category": c},
            )
            pct_ids.append(pid)
        key = f"compound={c}"
        d1 = deck.claim(
            s,
            f"s2.d1.{c}",
            f"d20_50 {COMPOUND_UK[c]}",
            dose,
            key,
            "d20_50",
            num("d20_50", 2, signed=True),
            group="table",
        )
        d2 = deck.claim(
            s,
            f"s2.d2.{c}",
            f"d50_90 {COMPOUND_UK[c]}",
            dose,
            key,
            "d50_90",
            num("d50_90", 2, signed=True),
            group="table",
        )
        tr = deck.claim(
            s,
            f"s2.trend.{c}",
            f"Тренд {COMPOUND_UK[c]}",
            dose,
            key,
            "trend",
            word("trend", TREND_UK),
            group="table",
        )
        fs = deck.claim(
            s,
            f"s2.first.{c}",
            f"Перший signal {COMPOUND_UK[c]}",
            dose,
            key,
            "first_signal_ec",
            word("first_signal_ec", {"none": "немає"}),
            group="table",
        )
        rows.append(
            [
                {"text": COMPOUND_UK[c]},
                {"claim": d1["claim_id"]},
                {"claim": d2["claim_id"]},
                {"claim": tr["claim_id"]},
                {"claim": fs["claim_id"]},
            ]
        )
    s["visual"] = {
        "charts": [
            {
                "id": "rms",
                "title": "RMS профілю (одиниці SD DMSO)",
                "claims": rms_ids,
                "categories": [COMPOUND_UK[c] for c in COMPOUNDS],
                "series": ECS,
                "ready": deck.mode != "template" and deck.ready(rms_ids),
                "pending": _pending_text(deck, rms_ids),
            },
            {
                "id": "pct",
                "title": "Клітин від DMSO, %",
                "claims": pct_ids,
                "categories": [COMPOUND_UK[c] for c in COMPOUNDS],
                "series": ECS,
                "ready": deck.mode != "template" and deck.ready(pct_ids),
                "pending": _pending_text(deck, pct_ids),
            },
        ],
        "table": {
            "header": [
                "Речовина",
                "d20_50 (EC50 − EC20)",
                "d50_90 (EC90 − EC50)",
                "Тренд",
                "Перший signal",
            ],
            "rows": rows,
        },
    }
    if deck.mode == "template":
        s["conclusion"] = (
            "Висновок з'явиться після final01: тренд RMS і перший відтворюваний "
            "рівень для кожної речовини."
        )
    else:
        s["conclusion"] = (
            "Тренд RMS: "
            + "; ".join(
                f"{COMPOUND_UK[c]} — {deck.v(f's2.trend.{c}')}" for c in COMPOUNDS
            )
            + "."
        )
    s["limitation"] = (
        "Три рівні EC не відновлюють неперервну криву; EC — з окремого тесту "
        "життєздатності. RMS може залежати від однієї ознаки з малою SD DMSO."
    )
    s["notes"] = (
        "Другий слайд — залежність від дози. Ліворуч RMS для EC20, EC50 і EC90, у таблиці "
        "дві різниці: d20_50 і d50_90. За їхніми знаками P2 визначив тренд: "
        + "; ".join(
            f"{COMPOUND_UK[c]} — {deck.v(f's2.trend.{c}')}, перший signal "
            f"{deck.v(f's2.first.{c}')}"
            for c in COMPOUNDS
        )
        + ". На графіку праворуч — відсоток клітин від DMSO, бо падіння числа клітин може "
        "пояснювати частину морфологічного ефекту. Важливо: EC20–EC90 — це рівні "
        "життєздатності, а не рівні кроки концентрації, тож форму кривої між ними ми не "
        "стверджуємо." + _findings_note(deck)
    )


def _findings_note(deck: _Deck) -> str:
    art = "analysis/findings.csv"
    if deck.run is None or not deck.run.has(art):
        return ""
    parts = [
        f"{COMPOUND_UK.get(r['compound'], r['compound'])}: {r['observation']}"
        for r in deck.run.rows(art, "*")
    ]
    return " Висновки P2 (findings.csv): " + " | ".join(parts) if parts else ""


def _pending_text(deck: _Deck, claim_ids: list[str]) -> str:
    if deck.mode == "template":
        return TEMPLATE_FRAME
    states = {
        deck.claims[c]["value"]
        for c in claim_ids
        if deck.claims[c]["status"] == "pending"
    }
    return ", ".join(sorted(states))


def _slide3(deck: _Deck) -> None:
    ec = FOCUS_EC
    s = deck.slide(3, f"Структури: які ознаки та канали змінилися ({ec})", "P2")
    ch_art, dr_art, ov_art = (
        "analysis/channels.csv",
        "analysis/drivers.csv",
        "analysis/overlap.csv",
    )
    share_ids = []
    for c in COMPOUNDS:
        cond = f"{c}_{ec.lower()}"
        for ch, name in CHANNELS:
            cid = f"s3.share.{c}.{ch}"
            deck.claim(
                s,
                cid,
                f"Частка {ch} · {name} {COMPOUND_UK[c]}",
                ch_art,
                f"condition_id={cond};channel={ch}",
                "share",
                num("share", 0, pct=True, scale=100.0),
                group="chart:channels",
                meta={"series": f"{ch} · {name}", "category": c},
            )
            share_ids.append(cid)
    labels = _feature_labels()
    drivers = []
    for c in COMPOUNDS:
        key = f"condition_id={c}_{ec.lower()};rank=1"

        def feat(rows, c=c):
            row = _single(rows)
            fid = row.get("feature_id", "")
            return (
                (f"{fid} · {labels.get(fid, row.get('object', ''))}", None)
                if fid
                else ("NA", None)
            )

        deck.claim(
            s,
            f"s3.top.{c}",
            f"Провідна ознака {COMPOUND_UK[c]}",
            dr_art,
            key,
            "feature_id",
            feat,
            group="drivers",
        )
        deck.claim(
            s,
            f"s3.topz.{c}",
            f"median_z {COMPOUND_UK[c]}",
            dr_art,
            key,
            "median_z",
            num("median_z", 1, signed=True),
            group="drivers",
        )
        deck.claim(
            s,
            f"s3.topshare.{c}",
            f"Внесок у RMS² {COMPOUND_UK[c]}",
            dr_art,
            key,
            "share",
            num("share", 0, pct=True, scale=100.0),
            group="drivers",
        )
        drivers.append(
            [
                {"text": COMPOUND_UK[c]},
                {"claim": f"s3.top.{c}"},
                {"claim": f"s3.topz.{c}"},
                {"claim": f"s3.topshare.{c}"},
            ]
        )
    pairs = []
    for i in range(4):
        for k in range(i + 1, 4):
            a, b = COMPOUNDS[i], COMPOUNDS[k]
            row = []
            for kk in (5, 10):
                key = f"ec={ec};compound_a={a};compound_b={b};k={kk}"
                deck.claim(
                    s,
                    f"s3.j{kk}.{a}.{b}",
                    f"Jaccard K={kk} {a}–{b}",
                    ov_art,
                    key,
                    "jaccard",
                    num("jaccard", 2),
                    group="overlap",
                )
                row.append({"claim": f"s3.j{kk}.{a}.{b}"})
            key10 = f"ec={ec};compound_a={a};compound_b={b};k=10"
            deck.claim(
                s,
                f"s3.sign.{a}.{b}",
                f"Однакові знаки K=10 {a}–{b}",
                ov_art,
                key10,
                "sign_agreement",
                num("sign_agreement", 0, pct=True, scale=100.0),
                group="overlap",
            )
            pairs.append(
                [
                    {"text": f"{COMPOUND_UK[a]} – {COMPOUND_UK[b]}"},
                    *row,
                    {"claim": f"s3.sign.{a}.{b}"},
                ]
            )
    na_channels = sorted(
        {
            deck.claims[c]["meta"]["series"]
            for c in share_ids
            if deck.claims[c]["status"] == "na"
        }
    )
    s["visual"] = {
        "charts": [
            {
                "id": "channels",
                "title": f"Частка Σp² за каналами, {ec}",
                "claims": share_ids,
                "categories": [COMPOUND_UK[c] for c in COMPOUNDS],
                "series": [f"{ch} · {n}" for ch, n in CHANNELS],
                "ready": deck.mode != "template" and deck.ready(share_ids),
                "pending": _pending_text(deck, share_ids),
                "na_note": ("NA (немає ознак після відбору): " + ", ".join(na_channels))
                if na_channels
                else "",
            }
        ],
        "drivers": {
            "header": ["Речовина", "Провідна ознака", "z", "Внесок"],
            "rows": drivers,
        },
        "overlap": {"header": ["Пара", "J K=5", "J K=10", "Знаки K=10"], "rows": pairs},
    }
    if deck.mode == "template":
        s["conclusion"] = (
            "Висновок з'явиться після final01: провідні ознаки, канали та "
            "перетини топ-K між речовинами."
        )
    else:
        tops = "; ".join(
            f"{COMPOUND_UK[c]} — {deck.v(f's3.top.{c}')}" for c in COMPOUNDS
        )
        s["conclusion"] = f"Провідні ознаки при {ec}: {tops}."
    s["limitation"] = (
        "Частка пояснює розмір ефекту, а не причинність. Зміни можуть "
        "відображати відбір вцілілих клітин і щільність; ранги залежать від K."
    )
    s["notes"] = (
        f"Третій слайд — які структури змінилися. Ліворуч частка суми квадратів профілю за "
        f"п'ятьма каналами при {ec}; NA означає, що в каналі не лишилося ознак, а не відсутність "
        "змін. Праворуч — провідна ознака кожної речовини зі знаком z і внеском, а нижче — "
        "перетини топ-5 і топ-10 ознак між парами: Jaccard і частка однакових знаків. "
        "Однакові ознаки можуть змінюватися в протилежних напрямках, тому знаки показуємо "
        "окремо. Падіння числа клітин означає, що ми описуємо фенотип вцілілих клітин, без "
        "заяви про доведену токсичність. Повна теплова карта є в демо і в profiles.png."
    )


def _slide4(deck: _Deck) -> None:
    s = deck.slide(4, "Розрізненність: 12 випадків × 3 методи", "P2")
    va, ss, se = (
        "analysis/validation.csv",
        "analysis/sensitivity_summary.json",
        "analysis/sensitivity.csv",
    )
    grid = []
    tone = {"correct": "good", "wrong": "bad", "abstain": "abstain"}
    for c in COMPOUNDS:
        for ec in ECS:
            cond = f"{c}_{ec.lower()}"
            row = [{"text": f"{COMPOUND_UK[c]} {ec}"}]
            for m, _ in METHODS:
                key = f"method={m};condition_id={cond}"

                def cell(rows, key=key):
                    r = _single(rows)
                    st = r.get("status", "")
                    if st == "wrong" and r.get("predicted"):
                        return (
                            f"помилка → {COMPOUND_UK.get(_slug(r['predicted']), r['predicted'])}",
                            None,
                        )
                    return STATUS_UK.get(st, st or "NA"), None

                item = deck.claim(
                    s,
                    f"s4.cell.{m}.{cond}",
                    f"{m} {cond}",
                    va,
                    key,
                    "status;predicted",
                    cell,
                    group="grid",
                )
                if item["status"] == "ok":
                    status = deck.run.rows(va, key)[0]["status"] if deck.run else ""
                    item["tone"] = tone.get(status, "neutral")
                row.append({"claim": item["claim_id"]})
            grid.append(row)
    for m, _ in METHODS:
        total = _total(deck, va, f"method={m}")
        for st in ("correct", "wrong", "abstain"):
            deck.claim(
                s,
                f"s4.{st}.{m}",
                f"{STATUS_UK[st]} · {m}",
                va,
                f"method={m};status={st}",
                "status",
                count(total),
                group="summary",
            )
    deck.claim(
        s, "s4.chance", "Рівноймовірний вибір", None, task="≈ 3/12", group="summary"
    )
    sens = []
    for c in COMPOUNDS:
        row = [{"text": COMPOUND_UK[c]}]
        for f in ("unchanged", "changed", "unknown"):

            def pick(rows, f=f):
                r = _single(rows)
                return (
                    (str(r[f]), float(r[f])) if r.get(f) is not None else ("NA", None)
                )

            deck.claim(
                s,
                f"s4.sens.{c}.{f}",
                f"{f} {COMPOUND_UK[c]}",
                ss,
                f"compound={c}",
                f,
                pick,
                group="sensitivity",
            )
            row.append({"claim": f"s4.sens.{c}.{f}"})
        sens.append(row)
    deck.claim(
        s,
        "s4.sens_na",
        "Перерахунків RMS з NA",
        se,
        "valid=0",
        "valid",
        count(_total(deck, se, "*"), " з "),
        group="sensitivity",
    )
    s["visual"] = {
        "grid": {"header": ["Випадок"] + [label for _, label in METHODS], "rows": grid},
        "sensitivity": {
            "header": ["Речовина", "незмінний", "змінився", "невизн."],
            "rows": sens,
        },
    }
    if deck.mode == "template":
        s["conclusion"] = (
            "Висновок з'явиться після final01: скільки з 12 випадків кожен метод "
            "розпізнав, де помилки й відмови."
        )
    else:
        s["conclusion"] = (
            "Вірних із 12: "
            + ", ".join(
                f"{m} — {deck.v(f's4.correct.{m}').split('/')[0]}" for m, _ in METHODS
            )
            + "; рівноймовірний вибір дає ≈ 3."
        )
    s["limitation"] = (
        "Перенос між EC одного планшета; 48 лунок — технічні повтори, тест "
        "значущості не будуємо. Одна відповідь = 8,33 п. п."
    )
    s["notes"] = (
        "Четвертий слайд — чи можна розрізнити чотири сполуки. Для кожного з трьох "
        "розбиттів ми відкладали один EC усіх речовин і заново робили відбір і нормалізацію "
        "на решті. Три методи: count — лише число клітин, full — усі ознаки, no_counts — без "
        "двох лічильників. У сітці всі 12 випадків: вірно, помилка з передбаченою речовиною "
        "або відмова при нічиїй чи невизначеній оцінці. Результат: "
        + ", ".join(
            f"{m} — {deck.v(f's4.correct.{m}')} вірно, {deck.v(f's4.abstain.{m}')} "
            "відмов"
            for m, _ in METHODS
        )
        + ". Орієнтир випадкового вибору — 3 з 12. Праворуч стійкість: виключаючи по одній "
        "контрольній лунці DMSO, перевіряємо, чи зберігається порядок доз; це чутливість до "
        "контролю, а не довірчий інтервал."
    )


def _stance_word(rows: list[dict]) -> tuple[str, float | None]:
    text = str(_single(rows).get("stance", ""))
    return (STANCE_UK.get(text, text), None) if text else ("NA", None)


def _share_pick(rows: list[dict]) -> tuple[str, float | None]:
    """``passed/total`` exactly as written in the table; the bar uses the ratio."""
    row = _single(rows)
    passed, total = row.get("passed", ""), row.get("total", "")
    if passed == "" or total == "":
        return "NA", None
    return f"{int(passed)}/{int(total)}", (
        int(passed) / int(total) if int(total) else None
    )


_share_pick.aggregate = None


def _json_path(path: str, render: Callable[[Any], str]):
    """Pick a nested value of a JSON artifact (an object, not a table row)."""

    def pick(rows: list[dict]) -> tuple[str, float | None]:
        value: Any = _single(rows)
        for part in path.split("."):
            if not isinstance(value, dict) or part not in value:
                return "NA", None
            value = value[part]
        return (render(value), None) if value is not None else ("NA", None)

    pick.aggregate = "json"
    return pick


def _range_text(value: Any) -> str:
    low, high = value
    return f"{fmt_num(low, 1)}–{fmt_num(high, 1)}\u00a0%"


def _pct_text(value: Any) -> str:
    return fmt_pct(float(value), 1)


def _slide5(deck: _Deck) -> None:
    s = deck.slide(5, "Бонус X (MDA-MB-231): провідна гіпотеза і її межі", "P3")
    man, xc, xe, dec, ref = (
        "bonus/manifest.json",
        "bonus/x_counts.csv",
        "bonus/x_effects.csv",
        "bonus/decision.csv",
        "bonus/reference_plan.csv",
    )
    sens, jdec, jmag, jcomp, asm = (
        "bonus/joint_sensitivity.csv",
        "bonus/joint_decision.csv",
        "bonus/joint_magnitude.csv",
        "bonus/joint_compounds.csv",
        "bonus/assessment.json",
    )

    lead, alt, nearest = "C", "", "E"  # template placeholders only
    if deck.run is not None and deck.run.has(jdec) and deck.run.has(jmag):
        named = {
            r["stance"]: r["class_id"]
            for r in deck.run.rows(jdec, "*")
            if r["stance"] in ("leading", "main_alternative")
        }
        lead, alt = named.get("leading", ""), named.get("main_alternative", "")
        near = [
            r
            for r in deck.run.rows(jmag, "scenario=all;scale=10")
            if r.get("min_distance")
        ]
        nearest = (
            min(near, key=lambda r: float(r["min_distance"]))["class_id"]
            if near
            else ""
        )
    if not lead:
        raise ValueError("bonus/joint_decision.csv names no leading class")

    def status_pick(_rows):
        st = deck.run.manifests["bonus"].get("status", "") if deck.run else ""
        return (BONUS_STATUS_UK.get(st, st) if st else "NA"), None

    deck.claim(
        s,
        "s5.status",
        "Статус бонусу",
        man,
        "stage=bonus",
        "status",
        status_pick if deck.run is not None else None,
        group="status",
    )
    deck.claim(
        s,
        "s5.features",
        "Ознак X (окремий словник)",
        "bonus/x_profiles.csv",
        "ec=EC50",
        "feature_id",
        count(),
        task="19",
        group="facts",
    )
    # ---- cell count: the nuclei counter only (x001 and x005 are one counter)
    count_ids = []
    for g, label in X_GROUPS:
        cid = f"s5.nuclei.{g}"
        deck.claim(
            s,
            cid,
            f"Ядра (x001) {label}, % DMSO",
            xc,
            f"condition_id={g}",
            "nuclei_pct_dmso",
            num("nuclei_pct_dmso", 0, pct=True),
            group="chart:xcounts",
            meta={"series": "Ядра, % від DMSO", "category": g},
        )
        count_ids.append(cid)
    deck.claim(
        s,
        "s5.nuclei80",
        "Ядра при EC80, % DMSO",
        xc,
        "condition_id=x_ec80",
        "nuclei_pct_dmso",
        num("nuclei_pct_dmso", 1, pct=True),
        group="facts",
    )
    # ---- key morphology at EC80 (x_effects.csv)
    effects = []
    for fid, label, out_field in (
        ("x002", "Площа ядра", "n_above_max"),
        ("x003", "Середня інтенсивність ДНК", "n_below_min"),
        ("x006", "Площа клітини", "n_above_max"),
    ):
        deck.claim(
            s,
            f"s5.eff.{fid}",
            f"{label} ({fid}), зміна при EC80",
            xe,
            f"ec=EC80;feature_id={fid}",
            "median_pct",
            num("median_pct", 1, signed=True, pct=True),
            group="effects",
        )
        deck.claim(
            s,
            f"s5.out.{fid}",
            f"{label}: повторів поза діапазоном DMSO",
            xe,
            f"ec=EC80;feature_id={fid}",
            out_field,
            count_field(out_field),
            group="effects",
        )
        effects.append(
            {"label": label, "claim": f"s5.eff.{fid}", "outside": f"s5.out.{fid}"}
        )
    # ---- five classes, sources separate (joint_sensitivity baseline = primary pattern)
    rows = []
    for cls, label in CLASSES.items():
        entry = {"class": cls, "label": label, "well": {}, "comp": {}}
        for source in ("LINCS", "JUMP"):
            for unit, key in (("well", "well"), ("compound", "comp")):
                cid = f"s5.{key}.{cls}.{source.lower()}"
                deck.claim(
                    s,
                    cid,
                    f"{label}: {source}, {'лунки' if unit == 'well' else 'сполуки (правило 2/3)'}",
                    sens,
                    f"scenario=baseline;dataset={source};class_id={cls};"
                    f"pattern=triplet;unit={unit}",
                    "passed;total",
                    _share_pick,
                    group="classes",
                )
                entry[key][source] = cid
        deck.claim(
            s,
            f"s5.stance.{cls}",
            f"Позиція експерта: клас {cls}",
            jdec,
            f"class_id={cls}",
            "stance",
            _stance_word,
            group="classes",
        )
        entry["stance"] = f"s5.stance.{cls}"
        rows.append(entry)

    def leading(rows_):
        if len(rows_) != 1:
            return f"NA (leading: {len(rows_)})", None
        cls = rows_[0].get("class_id", "")
        return CLASSES.get(cls, cls or "NA"), None

    leading.aggregate = "filter"
    deck.claim(
        s,
        "s5.hypothesis",
        "Провідна гіпотеза",
        jdec,
        "stance=leading",
        "class_id",
        leading,
        group="hypothesis",
    )
    deck.claim(
        s,
        "s5.confidence",
        "Впевненість у провідній гіпотезі",
        jdec,
        "stance=leading",
        "confidence",
        word("confidence", CONFIDENCE_UK),
        group="hypothesis",
    )

    def alternative(rows_):
        if len(rows_) != 1:
            return "NA", None
        cls = rows_[0].get("class_id", "")
        return CLASSES.get(cls, cls or "NA"), None

    alternative.aggregate = "filter"
    deck.claim(
        s,
        "s5.alternative",
        "Головна альтернатива",
        jdec,
        "stance=main_alternative",
        "class_id",
        alternative,
        group="hypothesis",
    )
    deck.claim(
        s,
        "s5.rejected",
        "Відхилено альтернатив формально",
        dec,
        "verdict=rejected",
        "verdict",
        count(4, " з "),
        group="hypothesis",
    )
    # ---- size check: which references are nearest in magnitude
    for cls in CLASSES:
        key = f"scenario=all;scale=10;class_id={cls}"
        deck.claim(
            s,
            f"s5.mag.{cls}",
            f"Мінімальна відстань за розміром змін, клас {cls}",
            jmag,
            key,
            "min_distance",
            num("min_distance", 2),
            group="magnitude",
        )
        deck.claim(
            s,
            f"s5.magref.{cls}",
            f"Найближча референсна сполука, клас {cls}",
            jmag,
            key,
            "nearest_compound",
            word("nearest_compound", {}),
            group="magnitude",
        )
    # ---- three reference compounds of the leading class (dependent wells)
    deck.claim(
        s,
        "s5.lead_compounds",
        f"Референсні сполуки класу {lead} (правило краю застосовано)",
        jcomp,
        f"edge_rule=applied;cutoff=2/3;class_id={lead};pattern=triplet",
        "ref_compound",
        listing("ref_compound"),
        group="facts",
    )
    # ---- the limit: cell number regime, and what the signs cannot do
    for source in ("LINCS", "JUMP"):
        deck.claim(
            s,
            f"s5.regime.lead.{source.lower()}",
            f"Клітин у референсах класу {lead}, {source}, % DMSO (мін–макс)",
            asm,
            "*",
            "count_regime",
            _json_path(
                f"count_regime.references_retained_pct.{lead}.{source}", _range_text
            ),
            group="regime",
        )
    deck.claim(
        s,
        "s5.regime.x",
        "Ядра X при EC80, % DMSO",
        asm,
        "*",
        "count_regime",
        _json_path("count_regime.x_nuclei_pct_dmso_ec80", _pct_text),
        group="regime",
    )
    deck.claim(
        s,
        "s5.disc.correct",
        "Відомі сполуки, розпізнані за знаками",
        asm,
        "*",
        "discrimination",
        _json_path("discrimination", lambda d: f"{d['correct']} з {d['of']}"),
        group="regime",
    )
    deck.claim(
        s,
        "s5.disc.base",
        "Базова лінія: частка найбільшого класу",
        asm,
        "*",
        "discrimination",
        _json_path(
            "discrimination.majority_class_share",
            lambda v: fmt_pct(float(v) * 100, 0),
        ),
        group="regime",
    )
    # ---- reference sources (public annotation links)
    signs = "bonus/reference_signs.csv"
    for key, label, tokens in (
        ("lincs", "LINCS (cpg0004, A549)", ("lincs", "cpg0004")),
        ("jump", "JUMP (cpg0016, U2OS)", ("jump", "cpg0016")),
    ):

        def refs(rows_, key=key):
            hits = [
                r
                for r in rows_
                if r["ref_id"].startswith(key + ".")
                and r["review_status"] == "computed"
            ]
            return f"{len(hits)} знаків", float(len(hits))

        refs.aggregate = "count"
        item = deck.claim(
            s,
            f"s5.{key}",
            label,
            signs,
            "*",
            "ref_id;review_status",
            refs,
            group="refs",
        )
        if item["status"] == "ok" and deck.run is not None and deck.run.has(ref):
            urls = sorted(
                {
                    str(r.get("url", ""))
                    for r in deck.run.rows(ref, "*")
                    if any(t in str(r.get("dataset", "")).lower() for t in tokens)
                }
                - {""}
            )
            deck.sources[-1]["source_url"] = " | ".join(urls)
            for i, url in enumerate(urls, 1):
                deck.annotation(
                    5,
                    f"s5.{key}.url{i}",
                    f"{label}: {url.rstrip('/').rsplit('/', 1)[-1]}",
                    url,
                )
    has_v4 = deck.run is not None and deck.run.has("bonus/extended_v4.json")
    v4_visual = None
    if has_v4:
        ext_art = "bonus/extended_v4.json"
        v4_keys = (
            ("c_window", "Закрита прогалина 60–110 % для C"),
            ("fer_guard", "Аудит хибних виключень (FER)"),
            ("convergent_excl", "Конвергентно суперечать X"),
            ("unresolved_subs", "Невиключені підгрупи"),
            ("organelles", "Незіставлені органели X і проксі ДНК"),
            ("dna_caveat", "Напруження за істинною IntegratedIntensity_DNA"),
            ("density_caveat", "Поправка на густину DMSO у LINCS"),
        )
        v4_visual = {}
        for key, label in v4_keys:
            cid = f"s5.v4.{key}"
            deck.claim(
                s,
                cid,
                label,
                ext_art,
                "*",
                "slide_claims",
                _json_path(f"slide_claims.{key}", str),
                group="v4",
            )
            v4_visual[key] = cid
    s["visual"] = {
        "charts": [
            {
                "id": "xcounts",
                "title": "Ядра (x001), % від DMSO",
                "claims": count_ids,
                "categories": [lab for _, lab in X_GROUPS],
                "series": ["Ядра, % від DMSO"],
                "ready": deck.mode != "template" and deck.ready(count_ids),
                "pending": _pending_text(deck, count_ids),
            }
        ],
        "effects": effects,
        "classes": {
            "header": ["Клас", "LINCS · лунки", "JUMP · лунки", "Сполуки 2/3 · L · J"],
            "rows": rows,
        },
        "limits": {
            "regime": [
                "s5.regime.lead.lincs",
                "s5.regime.lead.jump",
                "s5.regime.x",
            ],
            "disc": ["s5.disc.correct", "s5.disc.base"],
        },
        "lead": lead,
        "lead_shown": deck.run is not None,
        "alternative": {"class": alt, "claim": "s5.alternative"},
        "nearest": nearest,
        "compounds": "s5.lead_compounds",
        "v4": v4_visual,
    }
    status = deck.claims["s5.status"]
    complete = (
        status["status"] == "ok" and status["value"] == BONUS_STATUS_UK["complete"]
    )
    s["visual"]["complete"] = complete
    if deck.mode == "template":
        s["conclusion"] = (
            "Висновок з'явиться після P3: провідна гіпотеза, її впевненість і "
            "окремі результати LINCS і JUMP."
        )
    elif status["status"] == "pending":
        s["conclusion"] = "Бонус ще не передано (очікує P3); слайд не містить висновку."
    else:
        prefix = "" if complete else "Статус неповний. "
        s["conclusion"] = (
            f"{prefix}Провідна гіпотеза — {deck.v('s5.hypothesis')}, впевненість "
            f"{deck.v('s5.confidence')}: потрійний патерн X є в "
            f"{deck.v(f's5.well.{lead}.lincs')} лунок LINCS і "
            f"{deck.v(f's5.well.{lead}.jump')} лунок JUMP референсів {lead}. "
            f"Формально відхилено {deck.v('s5.rejected')} альтернатив."
        )
        if has_v4:
            s["conclusion"] += (
                f" {deck.v('s5.v4.c_window')}; "
                "конвергентно суперечать A, PLK1, трансляція та АТФ-mTOR."
            )
        if any(
            deck.claims[f"s5.{k}"]["status"] == "pending" for k in ("lincs", "jump")
        ):
            s["conclusion"] += " Обчислені знаки LINCS/JUMP ще не передано."
    if has_v4:
        s["limitation"] = (
            f"{deck.v('s5.v4.dna_caveat')}. {deck.v('s5.v4.density_caveat')}. "
            f"{deck.v('s5.v4.fer_guard')}."
        )
    else:
        s["limitation"] = (
            f"Режим клітин: референси {lead if deck.run else 'провідного класу'} зберігають "
            f"{deck.v('s5.regime.lead.lincs')} (LINCS) і "
            f"{deck.v('s5.regime.lead.jump')} (JUMP) клітин проти "
            f"{deck.v('s5.regime.x')} ядер у X. Це {deck.v('s5.lead_compounds').split(':')[0]} "
            "сполуки із залежними лунками й дозами; частка лунок — не ймовірність класу."
        )
    others = "; ".join(
        f"{c}: лунки LINCS {deck.v(f's5.well.{c}.lincs')}, JUMP "
        f"{deck.v(f's5.well.{c}.jump')}, сполуки 2/3 — LINCS "
        f"{deck.v(f's5.comp.{c}.lincs')}, JUMP {deck.v(f's5.comp.{c}.jump')} "
        f"({deck.v(f's5.stance.{c}')})"
        for c in CLASSES
        if c != lead
    )
    separation = ""
    if (lead, alt) == ("C", "D"):
        separation = (
            " Підгрупи Aurora і PLK розходяться між собою; жоден із 19 вимірів не "
            "відокремлює C від D (потрібен вміст ДНК на клітину або маркер мітозу чи "
            "пошкодження ДНК)."
        )
    s["notes"] = (
        "ЩО ЦЕ. Бонус X — окремий експеримент на клітинах MDA-MB-231: 20 лунок H14–L17, "
        "з них 9 лунок X (три повтори на EC20, EC50, EC80) і 11 лунок DMSO, власний словник "
        "з 19 вимірів. Правила 4T1 (відбір ознак, RMS, поріг 0,8) тут не застосовуємо.\n"
        "ЩО ЗМІНИЛОСЯ. При EC80 площа ядра "
        f"{deck.v('s5.eff.x002')}, середня інтенсивність ДНК {deck.v('s5.eff.x003')}, "
        f"площа клітини {deck.v('s5.eff.x006')}. Повторів поза діапазоном 11 контролів "
        f"DMSO: {deck.v('s5.out.x002')}, {deck.v('s5.out.x003')}, {deck.v('s5.out.x006')}. "
        f"Число ядер при EC80 — {deck.v('s5.nuclei80')} від DMSO; x001 і x005 — один "
        "лічильник, тож окремого числа клітин немає.\n"
        "ЯК ПОРІВНЯЛИ. Питання: чи показує одна оброблена лунка референсу (проти DMSO "
        "свого планшета) одразу три зміни X: ядро більше, середня інтенсивність ДНК нижча, "
        "клітина більша. Лунки різних сполук і доз не змішуємо. Таблиця на слайді — "
        "частки лунок «пройшло/усього» окремо для LINCS (клітини A549) і JUMP (U2OS) і "
        "кількість сполук, що проходять правило 2/3 (доза проходить, якщо ≥ 2/3 її лунок "
        "мають патерн; сполука — якщо ≥ 2/3 її доз проходять).\n"
        f"ГІПОТЕЗА. {deck.v('s5.hypothesis')}, впевненість {deck.v('s5.confidence')}. "
        f"Для {lead}: LINCS {deck.v(f's5.well.{lead}.lincs')}, JUMP "
        f"{deck.v(f's5.well.{lead}.jump')} лунок; сполуки, що проходять 2/3: LINCS "
        f"{deck.v(f's5.comp.{lead}.lincs')}, JUMP {deck.v(f's5.comp.{lead}.jump')}. Це "
        f"референсні сполуки ({deck.v('s5.lead_compounds')}); лунки й дози залежні, тому "
        "частка лунок — збіг у цих сполуках, а не ймовірність класу.\n"
        "МЕТОД ВИКЛЮЧЕННЯ. Для кожної альтернативи дивимося, чи її підтримують обидва "
        f"джерела і чи проходять сполуки. {others}. «Менш підтримується» — не «відхилено»: "
        f"формально відхилено {deck.v('s5.rejected')}.\n"
        f"ГОЛОВНА АЛЬТЕРНАТИВА. {deck.v('s5.alternative')}.{separation} За розміром змін "
        f"найближчі лунки класу {nearest} ({deck.v(f's5.magref.{nearest}')}, відстань "
        f"{deck.v(f's5.mag.{nearest}')} проти {deck.v(f's5.mag.{lead}')} у {lead}); "
        "це пошукове порівняння, яке не входить у ранжування класів.\n"
        f"МЕЖІ. Головне обмеження — режим клітин: референси {lead} зберігають "
        f"{deck.v('s5.regime.lead.lincs')} (LINCS) і {deck.v('s5.regime.lead.jump')} (JUMP) "
        f"клітин проти {deck.v('s5.regime.x')} ядер у X. Крім того, знаки не розрізняють "
        f"класи сполук: правильно {deck.v('s5.disc.correct')} прогнозів для пар "
        "«сполука × джерело» при базовій лінії "
        f"{deck.v('s5.disc.base')}. Статус етапу: {deck.v('s5.status')}.\n"
        "ЙМОВІРНІ ПИТАННЯ. «Чому не 100 % для провідного класу?» — частка лунок "
        "описує збіг у кількох залежних сполуках, а не ймовірність класу. «Чому не "
        "альтернатива?» — вона не виключена; її підтримка слабша за правилом сполук. "
        "«Чому довіряти іншій клітинній лінії?» — не довіряємо як доказу механізму: це "
        "збіг напрямків. «Чи можна розрізнити два головні класи?» — за 19 вимірами ні."
    )
    if has_v4:
        s["notes"] += (
            "\nОНОВЛЕННЯ v4 (160 планшетів LINCS, 92 JUMP_RICH, 7 зрізів): "
            f"{deck.v('s5.v4.c_window')}; у MCF7 24 год 10 із 11 лунок вікна — інтеркалятори "
            "(ризик конкуренції з барвником ДНК), і лише 1 — camptothecin. "
            "Єдиний формальний конфлікт v3 B+EC80+x003 (вориностат) не узагальнюється на інші "
            "HDACi (entinostat займає 8 із 15 найближчих 6-ознакових лунок). "
            "Фенотип everolimus (E) відтворено на temsirolimus (14 із 25 із x004 вниз, "
            f"int_DNA +2,3 %). {deck.v('s5.v4.density_caveat')}. "
            f"{deck.v('s5.v4.fer_guard')}. {deck.v('s5.v4.convergent_excl')}. "
            f"{deck.v('s5.v4.unresolved_subs')}. {deck.v('s5.v4.dna_caveat')}. "
            "Дві відкликані (retracted) статті 2015 року (PMC4365748, PMID: 25733818) виключено."
        )


def count_field(field: str):
    """A count the table already stores (for example replicates outside the range)."""

    def pick(rows: list[dict]) -> tuple[str, float | None]:
        text = str(_single(rows).get(field, ""))
        return (f"{int(text)}/3", float(text)) if text != "" else ("NA", None)

    return pick


# ---------------------------------------------------------------- public API
def slide_data(run_dir: Path | None) -> dict:
    """Collect the five slides from one run directory (or a template for ``None``)."""
    run = _Run(Path(run_dir)) if run_dir is not None else None
    deck = _Deck(run)
    if run is not None and run.mode == "real" and "bonus" in run.manifests:
        from ..bonus import verify_comparison

        verify_comparison(run.dir / "bonus")
    for build in (_slide1, _slide2, _slide3, _slide4):
        build(deck)
    if run is None or all(run.has(name) for name in JOINT_ARTIFACTS):
        _slide5(deck)
    elif "bonus" in run.manifests and run.has("bonus/decision.csv"):
        deck.warnings.append(
            "bonus/: немає таблиць спільного патерну або assessment.json — "
            "слайд 5 не побудовано (чотирислайдова версія)"
        )
    for slide in deck.slides:
        waiting = sorted(
            {
                c["value"]
                for c in slide["claims"]
                if c["status"] == "pending" and c["group"] != "refs"
            }
        )
        if waiting:
            slide["conclusion"] = (
                f"Частину даних ще не передано ({', '.join(waiting)}); "
                "висновок з'явиться після оновлення запуску."
            )
    for stage in STAGES:
        if run is not None and stage not in run.manifests:
            deck.warnings.append(f"{stage}/ відсутній: {PENDING[stage]}")
        elif run is not None and run.manifests[stage].get("status") not in (
            "complete",
            None,
        ):
            deck.warnings.append(
                f"{stage}/manifest.json status={run.manifests[stage].get('status')}"
            )
    label = {"template": TEMPLATE_LABEL, "synthetic": SYNTHETIC_LABEL, "real": ""}[
        deck.mode
    ]
    mode_uk = {"template": "шаблон", "synthetic": "синтетика", "real": "реальні дані"}[
        deck.mode
    ]
    return {
        "mode": deck.mode,
        "run_id": deck.run_id,
        "label": label,
        "footer": f"Enamine · Cell Painting · run_id: {deck.run_id} · режим: {mode_uk}",
        "template_frame": TEMPLATE_FRAME,
        "warnings": deck.warnings,
        "slides": deck.slides,
        "sources": deck.sources,
        "release_sources": deck.release,
    }


def _csv_text(fields: list[str], rows: list[dict]) -> str:
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def _claims_text(data: dict) -> str:
    fields = [
        "slide",
        "claim_id",
        "run_id",
        "text",
        "display_value",
        "status",
        "artifact",
        "row_key",
        "field",
        "algorithm",
        "task_section",
    ]
    rows = []
    for slide in data["slides"]:
        for item in slide["claims"]:
            source = item["source"] or {}
            rows.append(
                {
                    "slide": slide["n"],
                    "claim_id": item["claim_id"],
                    "run_id": data["run_id"],
                    "text": item["text"],
                    "display_value": item["value"],
                    "status": item["status"],
                    "artifact": source.get("artifact", ""),
                    "row_key": source.get("row_key", ""),
                    "field": source.get("field", ""),
                    "algorithm": item["aggregate"] or item["algorithm"],
                    "task_section": (
                        "Main task Q4: 12 cases / 4 classes"
                        if item["claim_id"] == "s4.chance"
                        else ""
                    ),
                }
            )
    return _csv_text(fields, rows)


def slide_manifest(run_dir: Path, out: Path) -> dict:
    data = slide_data(run_dir)
    filenames = ("slide_sources.csv", "slide_claims.csv", "enamine.pptx", "enamine.pdf")
    return {
        "run_id": data["run_id"],
        "mode": data["mode"],
        "slides": len(data["slides"]),
        "slide_data_sha256": hashlib.sha256(
            json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest(),
        "upstream": {
            stage: _sha(run_dir / stage / "manifest.json")
            for stage in STAGES
            if (run_dir / stage / "manifest.json").is_file()
        },
        "artifacts": {name: _sha(out / name) for name in filenames},
    }


def _zip_content(buffer: bytes) -> dict[str, bytes | dict]:
    """Compare the full presentation, including chart data, apart from generated metadata."""
    result = {}
    with zipfile.ZipFile(BytesIO(buffer)) as archive:
        for name in archive.namelist():
            content = archive.read(name)
            if name.endswith(".xlsx"):
                result[name] = _zip_content(content)
            elif name == "docProps/core.xml":
                result[name] = re.sub(
                    rb"(<dcterms:(?:created|modified)[^>]*>)[^<]+", rb"\1", content
                )
            elif name == "ppt/presentation.xml":
                result[name] = re.sub(
                    rb'(<p14:section name="[^"]*" id=")[^"]+', rb"\1", content
                )
            else:
                result[name] = content
    return result


def _verify_deck_content(data: dict, pptx: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "slide_data.json"
        expected = Path(tmp) / "enamine.pptx"
        source.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        try:
            subprocess.run(
                [
                    "node",
                    "frontend/scripts/slides.mjs",
                    "--data",
                    str(source),
                    "--out",
                    str(expected),
                ],
                check=True,
                capture_output=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise ValueError("Cannot regenerate PPTX; run npm ci in frontend/") from exc
        if _zip_content(pptx.read_bytes()) != _zip_content(expected.read_bytes()):
            raise ValueError(
                "PPTX content differs from current run; rebuild slides/build.sh RUN_DIR OUTDIR"
            )


def _verify_pdf_text(pdf: Path, pptx: Path, count: int) -> None:
    """Check that every drawn PowerPoint text run is present on its PDF page."""
    try:
        if sys.platform == "darwin" and shutil.which("swift"):
            cache = Path(tempfile.gettempdir()) / "enamine-pdf-text-module-cache"
            result = subprocess.run(
                [
                    "swift",
                    "-module-cache-path",
                    str(cache),
                    "frontend/scripts/pdf_text.swift",
                    str(pdf),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            pages = json.loads(result.stdout)
        elif shutil.which("pdftotext"):
            result = subprocess.run(
                ["pdftotext", str(pdf), "-"], check=True, capture_output=True, text=True
            )
            pages = result.stdout.rstrip("\f").split("\f")
        else:
            raise ValueError(
                "PDF text verification requires macOS Swift/PDFKit or pdftotext"
            )
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        raise ValueError("Cannot extract PDF pages for content verification") from exc
    if len(pages) != count:
        raise ValueError("PDF page count differs from PPTX")

    def normalized(text: str) -> str:
        return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()

    with zipfile.ZipFile(pptx) as deck:
        for index, page in enumerate(pages, 1):
            xml = ElementTree.fromstring(deck.read(f"ppt/slides/slide{index}.xml"))
            for node in xml.iter(
                "{http://schemas.openxmlformats.org/drawingml/2006/main}t"
            ):
                if node.text and normalized(node.text) not in normalized(page):
                    raise ValueError(
                        f"PDF page {index} missing expected slide text: {node.text}"
                    )


def verify_slide_bundle(run_dir: Path, out: Path) -> int:
    data = slide_data(run_dir)
    if data["mode"] != "real":
        raise ValueError("Synthetic slides prohibited")
    try:
        for name, expected in (
            ("slide_sources.csv", _csv_text(SOURCES_HEADER, data["release_sources"])),
            ("slide_claims.csv", _claims_text(data)),
        ):
            if (out / name).read_text(encoding="utf-8") != expected:
                raise ValueError(
                    f"Stale or changed {name}; rebuild slides/build.sh RUN_DIR OUTDIR"
                )
        actual = json.loads((out / "slide_manifest.json").read_text())
        if actual != slide_manifest(run_dir, out):
            raise ValueError(
                "Stale slide manifest; rebuild slides/build.sh RUN_DIR OUTDIR"
            )
        with zipfile.ZipFile(out / "enamine.pptx") as deck:
            count = sum(
                bool(re.fullmatch(r"ppt/slides/slide\d+\.xml", n))
                for n in deck.namelist()
            )
            if deck.testzip() is not None or count != len(data["slides"]):
                raise ValueError("Wrong number of slides in PPTX")
        _verify_deck_content(data, out / "enamine.pptx")
        pdf = (out / "enamine.pdf").read_bytes()
        if not pdf.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF")
        _verify_pdf_text(out / "enamine.pdf", out / "enamine.pptx", count)
    except (FileNotFoundError, zipfile.BadZipFile) as exc:
        raise ValueError(
            "Missing or invalid slide bundle; rebuild slides/build.sh RUN_DIR OUTDIR"
        ) from exc
    return count


def write_outputs(data: dict, out: Path) -> tuple[Path, Path]:
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "slide_data.json"
    json_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    csv_path = out / "slide_sources.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=SOURCES_HEADER, lineterminator="\n")
        writer.writeheader()
        writer.writerows(
            data["release_sources"] if data["mode"] != "template" else data["sources"]
        )
    (out / "slide_claims.csv").write_text(_claims_text(data), encoding="utf-8")
    return json_path, csv_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--run-dir",
        type=Path,
        default=None,
        help="outputs/<run_id>; omit for the template",
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--seal",
        action="store_true",
        help="Bind the completed PPTX and PDF to this run",
    )
    args = parser.parse_args(argv)
    if args.seal:
        if args.run_dir is None:
            parser.error("--seal requires --run-dir")
        manifest = slide_manifest(args.run_dir, args.out)
        (args.out / "slide_manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n"
        )
        return 0
    data = slide_data(args.run_dir)
    for path in write_outputs(data, args.out):
        print(path)
    for warning in data["warnings"]:
        print("warning:", warning)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
