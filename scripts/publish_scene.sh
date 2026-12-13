#!/usr/bin/env bash
# Namma Space: publish a finished scene to the live site (namma-space /round2/) in one command.
#   scripts/publish_scene.sh <run>/publish/<scene_id> --site ~/namma-space [--name "LHC 101"] [--kind "Lecture hall"]
#                            [--dry-run] [--rebuild] [--push] [--smoke URL]
# Without --push nothing leaves this computer. --dry-run prints the diff and writes nothing.
# --rebuild also rebuilds the viewer with the live settings (VITE_AR=1, Save-to-live, multiplayer, default room)
#   and copies it into round2/, old shell to trash/ (only needed when viewer code changed).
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

# Live tag saves commit straight to GitHub: update the clone before touching it (publish.py pulls too)
if [ "$dry" = 0 ] && [ -d "$site/.git" ]; then git -C "$site" pull --ff-only -q; fi

# The live /round2/ build settings (read from the live bundle, 23 Nov build). Without them a rebuild would drop
# Save-to-live (tagging), the Play with friends button and the default room. Override any of them from the env.
export VITE_AR=1
export VITE_DEFAULT_SCENE="${VITE_DEFAULT_SCENE:-scn_hostelroomac}"
export VITE_MP_BUTTON="${VITE_MP_BUTTON:-1}"
export VITE_MP_URL="${VITE_MP_URL:-wss://namma-mp.adarck.workers.dev}"
export VITE_SAVE_LIVE="${VITE_SAVE_LIVE:-ADarcside/namma-space@main:round2/scn_hostelroomac}"
export VITE_SAVE_SOURCE="${VITE_SAVE_SOURCE:-ADarcside/NSIITB@round-2:sample/test-capture/pois.json}"

if [ "$rebuild" = 1 ] && [ "$dry" = 0 ]; then
  scripts/build_site.sh "$scene" "$root/site"
  # viewer shell only (index.html, assets, ar.html, ar-sw.js); scene folders are handled by publish.py.
  # The old shell goes to trash/ (project rule: keep, don't delete); a git rename costs no upload.
  old="$site/trash/viewer-$(date +%Y-%m-%d-%H%M%S)"; mkdir -p "$old"
  for f in index.html ar.html ar-sw.js assets; do [ -e "$site/round2/$f" ] && mv "$site/round2/$f" "$old/"; done
  for f in index.html ar.html ar-sw.js; do [ -f "$root/site/$f" ] && cp "$root/site/$f" "$site/round2/$f"; done
  cp -r "$root/site/assets" "$site/round2/assets"
  echo "[publish_scene] viewer rebuilt (VITE_AR=1, default room $VITE_DEFAULT_SCENE, saving + multiplayer on); old shell in $old"
elif [ "$rebuild" = 1 ]; then echo "[publish_scene] dry run: viewer rebuild would run with VITE_AR=1, default room $VITE_DEFAULT_SCENE"; fi

python -m pipeline.tools.publish "$scene" "${pass[@]}"

if [ -n "$smoke" ] && [ "$dry" = 0 ]; then
  id="$(basename "$scene")"; base="${smoke%/}"
  curl -fsS "$base/rooms.json" | python -c "import json,sys; d=json.load(sys.stdin); ids=[r['scene_id'] for r in d['rooms']]; assert '$id' in ids and 'scn_hostelroom3f' in ids, ids; print('rooms.json ok:', ids)"
  curl -fsS "$base/$id/manifest.json" | python -c "import json,sys; d=json.load(sys.stdin); print('manifest ok:', d.get('scene_id'))"
  curl -fsSI "$base/$id/full.spz" | head -1
fi
