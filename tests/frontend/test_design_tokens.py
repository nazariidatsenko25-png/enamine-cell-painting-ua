"""Visual tokens of the dashboard: blue for what acts, graphite for the selected
state, ink, grey steps, paper background.

The page shares its look with the accepted deck. These checks keep stray hues,
gradients and web fonts out of the template sources.
"""

import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"
CSS = (SRC / "app.css").read_text(encoding="utf-8")
JS = (SRC / "app.js").read_text(encoding="utf-8")
HTML = (SRC / "index.html").read_text(encoding="utf-8")

TOKENS = {
    "--bg": "#F7F9FB",
    "--surface": "#FFFFFF",
    "--note": "#EEF2F5",
    "--line": "#DDE3E8",
    "--line-strong": "#D3DAE0",
    "--ink": "#0B2233",
    "--ink-2": "#0B2233",
    "--muted": "#5A6B7A",
    "--accent": "#00857C",
    "--up": "#C8452B",
    "--down": "#1F6FB2",
    "--sel": "#00857C",
    "--sel-soft": "#EEF2F5",
    "--sel-on": "#FFFFFF",
    "--grey-1": "#D3DAE0",
    "--grey-2": "#9FACB7",
    "--grey-3": "#647585",
}
# the only colour outside the system: the label of a synthetic (non-defence) run
SYNTHETIC_LABEL = "#FFD97A"
ALLOWED = {value.upper() for value in TOKENS.values()} | {SYNTHETIC_LABEL}
# the two signed tones of the heat cells (--up, --down), as RGB triples in app.js
ALLOWED_RGB = {(200, 69, 43), (31, 111, 178), (11, 34, 51), (255, 255, 255)}
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def _root_block() -> str:
    match = re.search(r":root\s*\{(.*?)\}", CSS, re.DOTALL)
    assert match, "app.css must declare :root tokens"
    return match.group(1)


@pytest.mark.parametrize("name", sorted(TOKENS))
def test_root_token_value(name):
    match = re.search(
        rf"{re.escape(name)}\s*:\s*(#[0-9a-fA-F]{{6}})\s*;", _root_block()
    )
    assert match, f"token {name} is missing"
    assert match.group(1).upper() == TOKENS[name].upper()


@pytest.mark.parametrize(
    "name,text", [("app.css", CSS), ("app.js", JS), ("index.html", HTML)]
)
def test_only_palette_colours(name, text):
    found = {value.upper() for value in HEX.findall(text)}
    assert all(len(value) == 7 for value in found), f"{name}: write colours as #RRGGBB"
    assert found <= ALLOWED, (
        f"{name}: colours outside the palette: {sorted(found - ALLOWED)}"
    )


def test_rgb_literals_belong_to_palette():
    for text in (CSS, JS):
        for r, g, b in re.findall(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", text):
            assert (int(r), int(g), int(b)) in ALLOWED_RGB
    triples = re.findall(r"_RGB = \[(\d{1,3}), (\d{1,3}), (\d{1,3})\]", JS)
    assert len(triples) == 3, (
        "heat cells take sign tones and the ink ramp from named RGB triples"
    )
    assert {tuple(map(int, t)) for t in triples} <= ALLOWED_RGB


def test_sign_pair_and_muted_contrast_tokens():
    root = _root_block()
    assert re.search(r"--up:\s*#C8452B\s*;", root, re.IGNORECASE)
    assert re.search(r"--down:\s*#1F6FB2\s*;", root, re.IGNORECASE)
    assert re.search(r"--muted:\s*#5A6B7A\s*;", root, re.IGNORECASE)
    assert re.search(r"\.scale \.swatch\.pos\s*\{[^}]*var\(--up\)", CSS)
    assert re.search(r"\.scale \.swatch\.neg\s*\{[^}]*var\(--down\)", CSS)
    assert re.search(r"\.heat text\.dimt\s*\{[^}]*var\(--muted\)", CSS)


def test_synthetic_label_used_only_for_the_banner():
    assert CSS.upper().count(SYNTHETIC_LABEL) == 1
    assert re.search(r"\.mode-banner\s*\{[^}]*var\(--synthetic\)", CSS)
    assert SYNTHETIC_LABEL not in JS.upper()


@pytest.mark.parametrize("word", ["gradient", "hsl(", "@font-face", "@import"])
def test_no_gradients_or_remote_assets(word):
    assert word not in CSS.lower()
    assert word not in JS.lower()


def test_css_loads_no_files():
    assert "url(" not in CSS.lower()


@pytest.mark.parametrize(
    "legacy",
    [
        "--teal",
        "--blue",
        "--warn",
        "--bad",
        "--good",
        "--pos",
        "--neg",
        "--c-piperine",
        "--c-cmpd",
    ],
)
def test_legacy_hue_tokens_removed(legacy):
    assert legacy not in CSS
    assert legacy not in JS


def test_css_variables_are_declared():
    declared = set(re.findall(r"(--[a-z0-9-]+)\s*:", CSS))
    used = set(re.findall(r"var\((--[a-z0-9-]+)\)", CSS + JS))
    assert used <= declared, f"undeclared variables: {sorted(used - declared)}"


def test_numbers_are_tabular_and_fonts_are_local():
    assert "font-variant-numeric: tabular-nums" in CSS
    # fonts are inlined as data: URLs at build time; nothing is fetched
    assert "font-src data:" in HTML
    assert "fonts.googleapis" not in HTML + CSS


def test_panel_shape_matches_the_deck():
    assert re.search(r"--radius:\s*20px", CSS)
    assert re.search(r"\.card\s*\{[^}]*border:\s*1px solid var\(--line\)", CSS)
    assert re.search(r"\.fn\s*\{[^}]*background:\s*var\(--note\)", CSS)
    assert re.search(r"\.kpis\.hero \.kpi\.hi\s*\{[^}]*background:\s*var\(--sel\)", CSS)
    assert "Межа висновку. " in JS


def test_blue_marks_only_interactive_states():
    """Blue (--accent) is the colour of what can be clicked or focused: buttons,
    hover, focus. Selection and highlighted cards are graphite (--sel)."""
    for rule in re.findall(r"([^{}]+)\{[^}]*var\(--accent\)[^}]*\}", CSS):
        selector = rule.strip().split("\n")[-1]
        assert any(
            k in selector for k in (":hover", ":focus", ".btn", "--focus", ":root")
        ), selector
