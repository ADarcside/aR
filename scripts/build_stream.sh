#!/usr/bin/env bash
# EXPERIMENTAL (viewer ?stream=1): build chunked level-of-detail files for a publish folder.
# Usage: scripts/build_stream.sh <publish_dir>      e.g. runs/room_x/publish/scn_hostelroom3f
# Writes <publish_dir>/stream/full-lod.rad + full-lod-N.radc. Never touches full.spz, lite.spz,
# manifest.json, pois.json or grid.json. Needs git and Rust (rustup, user-level, no sudo).
# Uses Spark's own build-lod at tag v2.3.1, the same version as the viewer, so the .rad format matches.
# SPARK_SRC overrides where the Spark checkout lives (default ~/.cache/namma/spark-v2.3.1).
set -euo pipefail
dir="${1:?usage: scripts/build_stream.sh <publish_dir>}"
[ -f "$dir/full.spz" ] || { echo "no full.spz in $dir" >&2; exit 1; }
dir="$(cd "$dir" && pwd)"
src="${SPARK_SRC:-$HOME/.cache/namma/spark-v2.3.1}"
command -v cargo >/dev/null || { echo "cargo not found: install Rust with rustup (https://rustup.rs), no sudo needed" >&2; exit 1; }
if [ ! -d "$src/rust/build-lod" ]; then
  command -v git >/dev/null || { echo "git not found" >&2; exit 1; }
  mkdir -p "$(dirname "$src")"
  git clone --depth 1 --branch v2.3.1 https://github.com/sparkjsdev/spark.git "$src"
fi
bin="$src/rust/target/release/build-lod"
[ -x "$bin" ] || (cd "$src/rust/build-lod" && cargo build --release)
[ -x "$bin" ] || { echo "build-lod missing after build: $bin" >&2; exit 1; }

# build-lod writes next to its input, so work in a scratch folder and move the result into stream/
tmp="$(mktemp -d "${TMPDIR:-/tmp}/ns_stream.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT
cp "$dir/full.spz" "$tmp/full.spz"
start=$(date +%s)
(cd "$tmp" && "$bin" full.spz --quality --rad-chunked)
secs=$(( $(date +%s) - start ))
[ -f "$tmp/full-lod.rad" ] || { echo "build-lod produced no full-lod.rad" >&2; exit 1; }

rm -rf "$dir/stream.new"
mkdir "$dir/stream.new"
mv "$tmp"/full-lod* "$dir/stream.new/"
rm -rf "$dir/stream"
mv "$dir/stream.new" "$dir/stream"

chunks=$(ls "$dir/stream"/*.radc 2>/dev/null | wc -l)
echo "stream/: header $(stat -c %s "$dir/stream/full-lod.rad") bytes, $chunks chunks, $(du -sh "$dir/stream" | cut -f1) total, built in ${secs}s"
python3 "$(dirname "$0")/../tools/stream_check.py" "$dir"
