#!/bin/sh
# Wwise .wem (Vorbis, fmt 0xFFFF) -> standard .ogg (re-encoded) or .wav, via ww2ogg + FFmpeg.
# ww2ogg's raw OGG has non-standard granules; FFmpeg reads it but Android players
# ("Not supported", 00:00) do not, so the result is always re-encoded/re-muxed.
# Usage: wem_to_ogg.sh in.wem [out.ogg|out.wav]
T="${AOV_LAB:-$HOME/aov-lab}/tools/ww2ogg"
out="${2:-${1%.wem}.ogg}"
tmp="$(mktemp -u).ogg"
"$T/ww2ogg" "$1" -o "$tmp" --pcb "$T/packed_codebooks_aoTuV_603.bin" >/dev/null || exit 1
case "$out" in
  *.wav) ffmpeg -v error -y -i "$tmp" -c:a pcm_s16le "$out" ;;
  *)     ffmpeg -v error -y -i "$tmp" -c:a libvorbis -q:a 6 "$out" ;;
esac
rc=$?; rm -f "$tmp"; exit $rc
