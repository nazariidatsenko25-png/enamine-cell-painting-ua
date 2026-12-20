#!/bin/sh
# Export a PPTX to PDF on macOS without LibreOffice.
#   slides/export_pdf.sh IN.pptx OUT.pdf [keynote|powerpoint]
# Both apps are sandboxed: a file outside their container triggers a
# "Grant File Access" dialog, so the deck is copied into the app's own
# container tmp folder, exported there and copied back. The document is
# closed without saving afterwards. Default engine: keynote (verified);
# powerpoint uses the same flow via "save ... as save as PDF".
set -eu
IN=$1
OUT=$2
ENGINE=${3:-keynote}
case "$ENGINE" in
  keynote) BUNDLE=com.apple.iWork.Keynote; APP=Keynote ;;
  powerpoint) BUNDLE=com.microsoft.Powerpoint; APP="Microsoft PowerPoint" ;;
  *) echo "unknown engine: $ENGINE" >&2; exit 2 ;;
esac
EXPORT_TMP="$HOME/Library/Containers/$BUNDLE/Data/tmp"
mkdir -p "$EXPORT_TMP"
WORK=$(mktemp -d "$EXPORT_TMP/enamine-export.XXXXXX")
trap 'rm -rf "$WORK"' EXIT
cp "$IN" "$WORK/deck.pptx"
open -g -a "$APP"   # cold AppleEvents to a just-launched Keynote fail with -609
sleep 3
if [ "$ENGINE" = keynote ]; then
  osascript - "$WORK/deck.pptx" "$WORK/deck.pdf" <<'EOF'
on run argv
  with timeout of 180 seconds
    tell application "Keynote"
      set theDoc to open (POSIX file (item 1 of argv))
      export theDoc to (POSIX file (item 2 of argv)) as PDF
      close theDoc saving no
    end tell
  end timeout
end run
EOF
else
  osascript - "$WORK/deck.pptx" "$WORK/deck.pdf" <<'EOF'
on run argv
  with timeout of 180 seconds
    tell application "Microsoft PowerPoint"
      open (POSIX file (item 1 of argv))
      set thePres to active presentation
      save thePres in (POSIX file (item 2 of argv)) as save as PDF
      close thePres saving no
    end tell
  end timeout
end run
EOF
fi
test -s "$WORK/deck.pdf" || { echo "PDF export failed" >&2; exit 1; }
cp "$WORK/deck.pdf" "$OUT"
echo "$OUT"
