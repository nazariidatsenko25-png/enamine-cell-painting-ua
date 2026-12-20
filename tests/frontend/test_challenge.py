"""Challenge «Вгадайте сполуку»: 12 x 3, no answer before reveal."""

import base64
import csv
import json

import pytest
from frontend_synthetic_run import remanifest

from enamine.frontend.build import COMPOUNDS, BuildError, load_run

FORBIDDEN_KEYS = {
    "truth",
    "condition_id",
    "status",
    "reason",
    "well",
    "compound",
    "drivers",
}


def _edit_validation(run, fn):
    path = run / "analysis" / "validation.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    header = list(rows[0])
    rows = fn(rows)
    with path.open("w", encoding="utf-8", newline="") as stream:
        w = csv.DictWriter(stream, header, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    remanifest(run / "analysis", run.name)


def _keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _keys(v)


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def test_twelve_cards_three_methods(make_run):
    ch = load_run(make_run())["challenge"]
    assert len(ch["cards"]) == 12
    assert [c["n"] for c in ch["cards"]] == list(range(1, 13))
    for card in ch["cards"]:
        assert set(card["methods"]) == {"count", "full", "no_counts"}
        for m in card["methods"].values():
            assert len(m["scores"]) == 4


def test_cards_hide_answer_before_reveal(make_run):
    data = load_run(make_run())
    cards = data["challenge"]["cards"]
    assert not FORBIDDEN_KEYS & set(_keys(cards))
    conditions = {c["condition_id"] for c in data["conditions"]}
    wells = {w["well"] for w in data["plate"]["wells"]}
    for text in _strings(cards):
        assert text not in conditions and text not in wells
    assert "reveal" in data["challenge"]
    # the reveal blob is not plain text: Ctrl+F on the page source finds no answer
    assert "piperine_ec" not in data["challenge"]["reveal"]


def test_reveal_has_all_outcomes(make_run):
    data = load_run(make_run())
    rv = json.loads(base64.b64decode(data["challenge"]["reveal"]))
    assert (
        len(rv["cards"]) == 12 and len({r["condition_id"] for r in rv["cards"]}) == 12
    )
    statuses = [r["methods"][m]["status"] for r in rv["cards"] for m in r["methods"]]
    assert len(statuses) == 36
    assert {"correct", "wrong", "abstain"} <= set(statuses)
    for t in rv["tally"]["methods"].values():
        assert t["correct"] + t["wrong"] + t["abstain"] == 12
        assert t["determined"] == 12 - t["abstain"]
    assert sum(rv["tally"]["count_vs_no_counts"].values()) == 12
    abstain = [
        r
        for r in rv["cards"]
        for m, x in r["methods"].items()
        if x["status"] == "abstain"
    ]
    assert all(r["methods"] for r in abstain)


def test_order_not_by_compound_or_ec(make_run):
    data = load_run(make_run())
    rv = json.loads(base64.b64decode(data["challenge"]["reveal"]))
    order = [r["condition_id"] for r in rv["cards"]]
    assert order != sorted(order)
    truths = [r["truth"] for r in rv["cards"]]
    assert truths != sorted(truths, key=COMPOUNDS.index)
    ecs = [c["heldout_ec"] for c in data["challenge"]["cards"]]
    assert ecs != sorted(ecs)


def test_abstain_and_tie_visible(make_run):
    data = load_run(make_run())
    abst = [
        m
        for c in data["challenge"]["cards"]
        for m in c["methods"].values()
        if m["abstained"]
    ]
    assert len(abst) == 2
    assert all(m["predicted"] is None for m in abst)
    tie = [m for m in abst if m["gap"] == 0.0]
    assert (
        tie and tie[0]["scores"][0] == tie[0]["scores"][1]
    )  # equal scores kept as given
    missing = [m for m in abst if None in m["scores"]]
    assert missing and missing[0]["gap"] is None


def test_duplicate_row_rejected(make_run):
    run = make_run()
    _edit_validation(run, lambda rows: rows + [rows[0]])
    with pytest.raises(BuildError, match="duplicate"):
        load_run(run)


def test_missing_method_rejected(make_run):
    run = make_run()
    _edit_validation(run, lambda rows: [r for r in rows if r["method"] != "no_counts"])
    with pytest.raises(BuildError, match="12 x 3"):
        load_run(run)


def test_lost_case_rejected(make_run):
    run = make_run()
    _edit_validation(run, lambda rows: rows[:-1])
    with pytest.raises(BuildError, match="12 x 3"):
        load_run(run)


def test_abstain_without_reason_rejected(make_run):
    run = make_run()

    def drop(rows):
        for r in rows:
            if r["status"] == "abstain":
                r["reason"] = ""
        return rows

    _edit_validation(run, drop)
    with pytest.raises(BuildError, match="abstain"):
        load_run(run)


def test_status_contradiction_rejected(make_run):
    run = make_run()

    def flip(rows):
        for r in rows:
            if r["status"] == "wrong":
                r["status"] = "correct"
                break
        return rows

    _edit_validation(run, flip)
    with pytest.raises(BuildError, match="contradicts"):
        load_run(run)


def test_unknown_method_rejected(make_run):
    run = make_run()

    def rename(rows):
        rows[0]["method"] = "probability"
        return rows

    _edit_validation(run, rename)
    with pytest.raises(BuildError, match="12 x 3"):
        load_run(run)
