"""Static, subsetted woff2 of Onest 400/500/600/700 and JetBrains Mono 400/500/700: Latin, Cyrillic, digits, signs used by the page.

Usage: uv run --with brotli python subset.py <dir with Onest.ttf and JetBrainsMono-*.ttf> <out dir>
"""
import sys
from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

UNI = ("U+0020-007E,U+00A0-00FF,U+0131,U+0400-045F,U+0490-0491,U+2010-2027,U+2030,U+2032-2033,U+2039-203A,"
       "U+20AC,U+2116,U+2190-2193,U+2212,U+221A,U+2248,U+2260,U+2264-2265,U+03A3,U+0394,U+03C1")
JOBS = [("Onest.ttf", {"wght": w}, f"onest-{w}") for w in (400, 500, 600, 700)] + [
    (f"JetBrainsMono-{name}.ttf", None, f"jbmono-{w}") for name, w in (("Regular", 400), ("Medium", 500), ("Bold", 700))
]
src_dir, out_dir = sys.argv[1], sys.argv[2]
for src, axes, name in JOBS:
    font = TTFont(f"{src_dir}/{src}")
    if axes:
        font = instancer.instantiateVariableFont(font, axes)
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = ["kern", "tnum", "ccmp", "locl", "mark", "mkmk", "case"]
    opts.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
    opts.notdef_outline = True
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=subset.parse_unicodes(UNI))
    sub.subset(font)
    font.flavor = "woff2"
    font.save(f"{out_dir}/{name}.woff2")
    cmap = font.getBestCmap()
    print(name, len(cmap), [hex(c) for c in (0x456, 0x491, 0x2192, 0x2212, 0x221A, 0x3A3, 0x2264) if c not in cmap])
