#!/usr/bin/env bash
# Namma Space finale: phone video -> publish-ready scene, one command (any Linux CUDA box).
#   scripts/finale.sh <video> <capture.json> <run_name> [--no-preview] [--preview-only] [--poses-only] [--iterations N]
#                     [--frames-only | --from-frames frames.tar] [--no-autofix] [--config file.yaml]
#   scripts/finale.sh --setup        one-off, with internet: download the COLMAP vocabulary tree (loop detection)
# Prints stage times, the gate table and free disk. Re-running the same command resumes.
# See pipeline/finale.py for what each step does.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
[ -f "$HOME/ns_env.sh" ] && . "$HOME/ns_env.sh" || true   # lab PC / Omen env helper, if present

if [ "${1:-}" = "--setup" ]; then
  d="$HOME/.cache/colmap"; f="$d/vocab_tree_faiss_flickr100K_words256K.bin"
  mkdir -p "$d"
  if [ -s "$f" ]; then echo "vocab tree already at $f"; exit 0; fi
  # COLMAP's own vocabulary tree, FAISS format (COLMAP 3.12+ / 4.x abort on the old FLANN .bin files), ~72 MB.
  # Pre-fetch before the trip: no downloads on site.
  curl -fL --retry 3 -o "$f.part" "https://github.com/colmap/colmap/releases/download/3.11.1/vocab_tree_faiss_flickr100K_words256K.bin"
  mv "$f.part" "$f"; ls -lh "$f"; exit 0
fi

exec python -m pipeline.finale "$@"
