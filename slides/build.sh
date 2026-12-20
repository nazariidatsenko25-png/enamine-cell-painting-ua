#!/bin/sh
# Build the four- or five-slide deck: slide data -> PPTX -> PDF.
#   slides/build.sh                         template into slides/
#   slides/build.sh outputs/final01 OUTDIR  one verified run into OUTDIR
# Run from the repository root. Writes OUTDIR/enamine.pptx, enamine.pdf,
# slide_sources.csv; slide_data.json stays in a temporary folder.
set -eu
RUN_DIR=${1:-}
OUT=${2:-slides}
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
if [ -n "$RUN_DIR" ]; then
  uv run --offline --no-sync python -m enamine.frontend.slides --run-dir "$RUN_DIR" --out "$WORK"
else
  uv run --offline --no-sync python -m enamine.frontend.slides --out "$WORK"
fi
mkdir -p "$OUT"
cp "$WORK/slide_sources.csv" "$OUT/slide_sources.csv"
cp "$WORK/slide_claims.csv" "$OUT/slide_claims.csv"
node frontend/scripts/slides.mjs --data "$WORK/slide_data.json" --out "$OUT/enamine.pptx"
sh slides/export_pdf.sh "$OUT/enamine.pptx" "$OUT/enamine.pdf" "${PDF_ENGINE:-keynote}"

if [ -n "$RUN_DIR" ]; then
  uv run --offline --no-sync python -m enamine.frontend.slides --run-dir "$RUN_DIR" --out "$OUT" --seal
fi
