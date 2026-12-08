#!/usr/bin/env bash
# Namma Space: publish a finished scene to the live site (namma-space /round2/) in one command.
#   scripts/publish_scene.sh <run>/publish/<scene_id> --site ~/namma-space [--name "LHC 101"] [--kind "Lecture hall"]
#                            [--dry-run] [--rebuild] [--push] [--smoke URL]
# Without --push nothing leaves this computer. --dry-run prints the diff and writes nothing.
# --rebuild also rebuilds the viewer with VITE_AR=1 and copies it into round2/ (only needed when viewer code changed).
# --smoke <url> afterwards fetches <url>/<scene_id>/manifest.json and rooms.json and checks both (use after --push, ~1 min later).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
scene="${1:?usage: scripts/publish_scene.sh <run>/publish/<scene_id> --site <namma-space clone> [options]}"; shift
rebuild=0; smoke=""; site=""; pass=()
while [ $# -gt 0 ]; do
  case "$1" in
    --rebuild) rebuild=1 ;;
    --smoke) smoke="${2:?--smoke needs the round2 URL}"; shift ;;
    --site) site="${2:?}"; pass+=(--site "$2"); shift ;;
    *) pass+=("$1") ;;
  esac
  shift
done
[ -n "$site" ] || { echo "--site <namma-space clone> is required" >&2; exit 1; }
dry=0; for a in "${pass[@]}"; do [ "$a" = "--dry-run" ] && dry=1; done

if [ "$rebuild" = 1 ] && [ "$dry" = 0 ]; then
  VITE_AR=1 scripts/build_site.sh "$scene" "$root/site"
  # viewer shell only (index.html, assets, ar.html, ar-sw.js); scene folders are handled by publish.py
  for f in index.html ar.html ar-sw.js; do [ -f "$root/site/$f" ] && cp "$root/site/$f" "$site/round2/$f"; done
  rm -rf "$site/round2/assets" && cp -r "$root/site/assets" "$site/round2/assets"
elif [ "$rebuild" = 1 ]; then echo "[publish_scene] dry run: viewer rebuild would run with VITE_AR=1"; fi

python -m pipeline.tools.publish "$scene" "${pass[@]}"

if [ -n "$smoke" ] && [ "$dry" = 0 ]; then
  id="$(basename "$scene")"; base="${smoke%/}"
  curl -fsS "$base/rooms.json" | python -c "import json,sys; d=json.load(sys.stdin); ids=[r['scene_id'] for r in d['rooms']]; assert '$id' in ids and 'scn_hostelroom3f' in ids, ids; print('rooms.json ok:', ids)"
  curl -fsS "$base/$id/manifest.json" | python -c "import json,sys; d=json.load(sys.stdin); print('manifest ok:', d.get('scene_id'))"
  curl -fsSI "$base/$id/full.spz" | head -1
fi
