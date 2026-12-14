#!/usr/bin/env bash
# Record a tape and encode the GIF with gifski for cleaner text.
# Usage, from the kit root:   bash assets/tapes/render.sh demo|install
# Needs vhs, ttyd, ffmpeg and gifski. Without gifski, `vhs assets/tapes/NAME.tape` alone
# still writes assets/NAME.gif.
#
# vhs saves its frames as two layers (text, then cursor on top). This script lays them over
# the terminal background with ffmpeg and hands the result to gifski. Width, height, padding
# and frame rate are read from the tape's Set lines; the background is the tapes' theme.
set -euo pipefail

BACKGROUND=0x151d27

name="${1:?usage: render.sh demo|install}"
tape="assets/tapes/$name.tape"
[ -f "$tape" ] || { echo "render: run from the kit root; $tape not found" >&2; exit 2; }

setting() { awk -v k="$1" '$1 == "Set" && $2 == k { print $3; exit }' "$tape"; }
WIDTH="$(setting Width)"
HEIGHT="$(setting Height)"
PADDING="$(setting Padding)"
FPS="$(setting Framerate)"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir "$work/out"
{ echo "Output \"$work/layers/\""; cat "$tape"; } > "$work/$name.tape"
vhs "$work/$name.tape" >/dev/null

ffmpeg -v error -f lavfi -i "color=c=$BACKGROUND:s=${WIDTH}x${HEIGHT}:r=$FPS" \
  -framerate "$FPS" -i "$work/layers/frame-text-%05d.png" \
  -framerate "$FPS" -i "$work/layers/frame-cursor-%05d.png" \
  -filter_complex "[0][1]overlay=$PADDING:$PADDING:shortest=1[a];[a][2]overlay=$PADDING:$PADDING:shortest=1" \
  "$work/out/%05d.png"

gifski --quiet --fps "$FPS" --width "$WIDTH" --quality 100 -o "assets/$name.gif" "$work"/out/*.png
ls -l "assets/$name.gif" | awk '{print "render: assets/'"$name"'.gif " $5 " bytes"}'
