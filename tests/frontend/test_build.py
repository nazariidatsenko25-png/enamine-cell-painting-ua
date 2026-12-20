"""Standalone HTML: offline, inputs untouched, synthetic mode visible."""

import hashlib
import json
import re

import pytest

from enamine.frontend.build import BuildError, build_demo, embed_json, load_run


def _tree_hashes(root):
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _payload(html: str) -> dict:
    m = re.search(
        r'<script id="enamine-data" type="application/json">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert m, "embedded data block missing"
    return json.loads(m.group(1))


@pytest.fixture
def built(make_run):
    run = make_run()
    before = _tree_hashes(run)
    html = build_demo(run, run / "demo")
    return run, before, html


def test_returns_index_and_manifest(built):
    run, _, html = built
    assert html == run / "demo" / "index.html"
    info = json.loads((run / "demo" / "manifest.json").read_text(encoding="utf-8"))
    assert info["stage"] == "demo" and info["run_id"] == "syn-dev01"
    assert info["synthetic"] is True
    assert [a["path"] for a in info["artifacts"]] == ["index.html"]
    sha = hashlib.sha256(html.read_bytes()).hexdigest()
    assert info["artifacts"][0]["sha256"] == sha
    for stage in ("main", "analysis", "bonus"):
        manifest = run / stage / "manifest.json"
        assert (
            info["upstream_sha256"][stage]
            == hashlib.sha256(manifest.read_bytes()).hexdigest()
        )
    assert set(info["sections"]) == {
        "overview",
        "explorer",
        "compare",
        "challenge",
        "validation",
        "bonus",
    }


def test_inputs_unchanged(built):
    run, before, _ = built
    after = {k: v for k, v in _tree_hashes(run).items() if not k.startswith("demo/")}
    assert after == before


def test_no_external_resources(built):
    _, _, html = built
    text = html.read_text(encoding="utf-8")
    assert not re.search(
        r"(?:src|href)\s*=\s*[\"']?(?:https?:)?//", text, re.IGNORECASE
    )
    assert "@import" not in text
    assert not re.search(r"\bfetch\s*\(|XMLHttpRequest|sendBeacon|WebSocket", text)
    assert "connect-src 'none'" in text
    # every <script> is inline: no src attribute anywhere
    assert not re.search(r"<script[^>]*\bsrc=", text, re.IGNORECASE)
    assert not re.search(r"<link[^>]*\bhref=", text, re.IGNORECASE)


def test_synthetic_label_visible(built):
    _, _, html = built
    text = html.read_text(encoding="utf-8")
    assert 'data-mode="synthetic"' in text
    data = _payload(text)
    assert data["meta"]["mode"] == "synthetic"
    js = text[text.index("СИНТЕТИЧНІ ДАНІ") - 200 :]
    assert "не для захисту" in js


def test_payload_escapes_markup():
    tricky = {"t": "</script><script>alert(1)</script> & \u2028"}
    out = embed_json(tricky)
    assert "</script" not in out and "<" not in out and "&" not in out
    assert json.loads(out) == tricky


def test_moa_special_characters_survive(built):
    _, _, html = built
    text = html.read_text(encoding="utf-8")
    assert "<тегів>" not in text  # raw markup never appears in the page source
    data = _payload(text)
    assert "<тегів> & спецсимволів" in data["bonus"]["moa"]


def test_refuses_to_overwrite(built):
    run, _, _ = built
    with pytest.raises(BuildError, match="overwrite"):
        build_demo(run, run / "demo")


def test_real_mode_without_synthetic_banner(make_run, tmp_path):
    from frontend_synthetic_run import rewrite_manifest

    run = make_run()
    for stage in ("main", "analysis", "bonus"):
        rewrite_manifest(run / stage, synthetic=False)
    # synthetic F differs from the contract header: real mode must refuse it
    with pytest.raises(BuildError, match="io.json"):
        load_run(run)


def test_keys_joined_not_positional(make_run):
    """Shuffled row order of upstream tables does not change the payload."""
    import csv

    from frontend_synthetic_run import remanifest

    run = make_run()
    ref = load_run(run)
    for name in (
        "main/warmup.csv",
        "analysis/validation.csv",
        "analysis/sensitivity.csv",
        "analysis/overlap.csv",
        "main/pairs.csv",
    ):
        path = run / name
        with path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.reader(stream))
        body = rows[1:][::-1]
        with path.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream, lineterminator="\n").writerows([rows[0], *body])
    remanifest(run / "main", "syn-dev01", extra={"ddof": 1})
    remanifest(run / "analysis", "syn-dev01")
    again = load_run(run)
    cond = {c["condition_id"]: c for c in again["conditions"]}
    for c in ref["conditions"]:
        assert cond[c["condition_id"]]["rms"] == c["rms"]
    assert again["challenge"]["cards"] == ref["challenge"]["cards"]
    key = lambda r: (r["condition_id"], r["omitted_well"])
    assert sorted(again["sensitivity"]["rows"], key=key) == sorted(
        ref["sensitivity"]["rows"], key=key
    )
