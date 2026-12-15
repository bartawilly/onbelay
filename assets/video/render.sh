#!/usr/bin/env bash
# Rebuilds the hero film and everything cut from it, from the sources in this folder:
#
#   ../hero.mp4          the whole film, 1920x1080, 30 fps, H.264 yuv420p, silent
#   ../hero.gif          the loop: the catch, the swing back, the climb, the catch again
#   ../hero-poster.png   the catch, 1280x720
#   ../social-card.png   the picture a shared link shows, 1280x640
#   ../day-strip.mp4     "A day with onbelay", the chat strip, 1600x900, 30 fps, silent
#   ../day-strip.gif     the same strip as a loop, 900 px wide
#   character-sheet.png  both characters and the palette
#   style-frame.png      the catch at full size
#
# Usage:  bash assets/video/render.sh          (from the repository root, or from anywhere)
#         bash assets/video/render.sh card     only social-card.png; the film files are left alone
#         bash assets/video/render.sh strip    only day-strip.mp4 and day-strip.gif; the film files are left alone
# Needs:  node with npx, ffmpeg with libx264, gifski, gifsicle. The first run downloads a browser.
set -euo pipefail
cd "$(dirname "$0")"

HF_VERSION="0.10.44"
export HYPERFRAMES_NO_TELEMETRY=1 DO_NOT_TRACK=1

# Seconds on the film's clock. They mirror OB.marks at the end of compositions/film.html:
# change a beat there and change it here.
UP=14.68        # the camera moves to the upper wall
THUMB=23.10     # the catch: held on the rope, thumb up, an inch short of PROD
CLOCK=25.11     # the cut to the wall clock
GIF_FPS=15
GIF_WIDTH=960
MP4_MAX_BYTES=8000000
GIF_MAX_BYTES=5000000
CARD_MAX_BYTES=1000000
STRIP_FPS=10
STRIP_WIDTH=900
STRIP_GIF_MAX_BYTES=3000000

say() { printf '\n== %s\n' "$*"; }
die() { printf 'render.sh: %s\n' "$*" >&2; exit 1; }
size_of() { wc -c < "$1" | tr -d ' '; }

# Some machines have a build of ffmpeg first on PATH that cannot start. Find one that can.
if ! (ffmpeg -version >/dev/null 2>&1) 2>/dev/null; then
  for dir in /opt/homebrew/bin /usr/local/bin /usr/bin; do
    if "$dir/ffmpeg" -version >/dev/null 2>&1; then PATH="$dir:$PATH"; break; fi
  done
fi
ffmpeg -version >/dev/null 2>&1 || die "no working ffmpeg on PATH"
ffmpeg -hide_banner -encoders 2>/dev/null | grep -q libx264 || die "this ffmpeg has no libx264"
for tool in npx gifski gifsicle; do command -v "$tool" >/dev/null 2>&1 || die "missing tool: $tool"; done

hf() { npx --yes "hyperframes@${HF_VERSION}" "$@"; }
ff() { ffmpeg -hide_banner -loglevel error -y "$@"; }

OUT="out"
rm -rf "$OUT"
mkdir -p "$OUT/gif" "$OUT/sheet" "$OUT/card" "$OUT/strip/compositions" "$OUT/strip-gif"

# The card is a page of its own, like the character sheet: it is staged as a small project so
# that it finds the rig. It is 1280x640, the size hosts ask for; the middle 640 px reads alone.
build_card() {
  say "social-card.png"
  cp boards/social-card.html "$OUT/card/index.html"
  cp -R assets "$OUT/card/assets"
  hf snapshot "$OUT/card" --at 0.5 --no-end -o "$OUT/card-shot" >/dev/null
  cp "$(ls "$OUT"/card-shot/frame-*.png | head -n 1)" ../social-card.png
  chmod 644 ../social-card.png
  [ "$(size_of ../social-card.png)" -le "$CARD_MAX_BYTES" ] || die "social-card.png is over ${CARD_MAX_BYTES} bytes"
  printf '%10s bytes  %s\n' "$(size_of ../social-card.png)" "../social-card.png"
}

# The chat strip is a film of its own with its own root page, staged the same way.
# It never touches hero.mp4.
build_strip() {
  say "day-strip.mp4"
  cp boards/day-strip.html "$OUT/strip/index.html"
  cp compositions/day-strip.html "$OUT/strip/compositions/day-strip.html"
  cp -R assets "$OUT/strip/assets"
  hf render "$OUT/strip" --fps 30 --crf 12 --output "$OUT/strip-master.mp4" --quiet
  ff -i "$OUT/strip-master.mp4" -an -c:v libx264 -preset slow -crf 20 -pix_fmt yuv420p \
    -movflags +faststart ../day-strip.mp4
  say "day-strip.gif"
  ff -i "$OUT/strip-master.mp4" -vf "fps=${STRIP_FPS},scale=${STRIP_WIDTH}:-1:flags=lanczos" "$OUT/strip-gif/f%04d.png"
  # gifski alone: it already loops forever, and gifsicle -O3 makes this one larger, not smaller.
  gifski --quiet --fps "$STRIP_FPS" --width "$STRIP_WIDTH" --quality 75 -o ../day-strip.gif "$OUT"/strip-gif/f*.png
  chmod 644 ../day-strip.mp4 ../day-strip.gif
  for f in ../day-strip.mp4 ../day-strip.gif; do printf '%10s bytes  %s\n' "$(size_of "$f")" "$f"; done
  [ "$(size_of ../day-strip.mp4)" -le "$MP4_MAX_BYTES" ] || die "day-strip.mp4 is over ${MP4_MAX_BYTES} bytes"
  [ "$(size_of ../day-strip.gif)" -le "$STRIP_GIF_MAX_BYTES" ] || die "day-strip.gif is over ${STRIP_GIF_MAX_BYTES} bytes"
}
if [ "${1:-}" = "card" ]; then build_card; echo "done"; exit 0; fi
if [ "${1:-}" = "strip" ]; then build_strip; echo "done"; exit 0; fi

say "checking the composition"
hf lint

say "rendering the master (a few minutes)"
hf render --fps 30 --crf 12 --output "$OUT/master.mp4" --quiet

say "hero.mp4"
ff -i "$OUT/master.mp4" -an -c:v libx264 -preset slow -crf 20 -pix_fmt yuv420p \
  -movflags +faststart ../hero.mp4

say "hero.gif"
# One pass through the loop, starting and ending on the same frame of the catch.
ff -i "$OUT/master.mp4" -filter_complex "\
[0:v]trim=start=${THUMB}:end=${CLOCK},setpts=PTS-STARTPTS[a];\
[0:v]trim=start=${UP}:end=${THUMB},setpts=PTS-STARTPTS[b];\
[a][b]concat=n=2:v=1:a=0,fps=${GIF_FPS},scale=${GIF_WIDTH}:-1:flags=lanczos[v]" \
  -map "[v]" "$OUT/gif/f%04d.png"
gifski --quiet --fps "$GIF_FPS" --width "$GIF_WIDTH" --quality 80 -o "$OUT/hero-raw.gif" "$OUT"/gif/f*.png
gifsicle -O3 --loopcount=forever "$OUT/hero-raw.gif" -o ../hero.gif

say "hero-poster.png and style-frame.png"
hf snapshot --at "$THUMB" --no-end -o "$OUT/poster" >/dev/null
POSTER_SRC="$(ls "$OUT"/poster/frame-*.png | head -n 1)"
cp "$POSTER_SRC" style-frame.png
ff -i "$POSTER_SRC" -vf "scale=1280:720:flags=lanczos" -frames:v 1 -update 1 ../hero-poster.png

say "character-sheet.png"
# The sheet is a page of its own. It is staged as a small project so that it finds the rig.
cp boards/character-sheet.html "$OUT/sheet/index.html"
cp -R assets "$OUT/sheet/assets"
hf snapshot "$OUT/sheet" --at 0.5 --no-end -o "$OUT/sheet-shot" >/dev/null
cp "$(ls "$OUT"/sheet-shot/frame-*.png | head -n 1)" character-sheet.png

build_card
build_strip
chmod 644 character-sheet.png style-frame.png ../hero.mp4 ../hero.gif ../hero-poster.png

say "results"
ffprobe -v error -select_streams v:0 \
  -show_entries stream=codec_name,pix_fmt,width,height,r_frame_rate:format=duration \
  -of default=noprint_wrappers=1 ../hero.mp4
for f in ../hero.mp4 ../hero.gif ../hero-poster.png character-sheet.png style-frame.png; do
  printf '%10s bytes  %s\n' "$(size_of "$f")" "$f"
done
[ "$(size_of ../hero.mp4)" -le "$MP4_MAX_BYTES" ] || die "hero.mp4 is over ${MP4_MAX_BYTES} bytes"
[ "$(size_of ../hero.gif)" -le "$GIF_MAX_BYTES" ] || die "hero.gif is over ${GIF_MAX_BYTES} bytes"
echo "done"
echo "Next: hero.mp4 changed, so upload it to a GitHub comment box and update the README hero-video block and assets/video/uploaded.json (scripts/tests/test_hero_video.py checks both)."
