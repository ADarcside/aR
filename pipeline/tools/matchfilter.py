"""
Try the far-match filter (pipeline/colmap_matches.py) on a finished run's colmap.db, without COLMAP.

  python -m pipeline.tools.matchfilter --run-dir runs/<run> --near-s 20 --min-inliers 120 --dry-run   # histogram only
  python -m pipeline.tools.matchfilter --run-dir runs/<run> --near-s 20 --min-inliers 120             # filter colmap.db

Then map again on the filtered matches (about 20 min for 1,000 frames; matching is not repeated):
  set colmap.far_match_enabled: true, near/min in the config and colmap.reuse_matches: true, then scripts/finale.sh ...
and check the new model with  python -m pipeline.stages.s03x_posecheck --run-dir runs/<run> --capture capture.json
The original matches stay in colmap.db.prefilter; every run starts from them.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from pipeline import colmap_matches as cm
from pipeline import posecheck as pc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--near-s", type=float, default=20.0, help="frames closer than this in video time are never filtered")
    ap.add_argument("--min-inliers", type=int, default=120, help="far links with fewer inliers are removed")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--db", default=None, help="default <run-dir>/colmap.db")
    a = ap.parse_args(argv)
    run = Path(a.run_dir)
    db = Path(a.db) if a.db else run / "colmap.db"
    if not db.is_file():
        print(f"no database at {db}", file=sys.stderr)
        return 2
    fj = pc.find_frames_json(run)
    times = pc.frame_times(json.loads(fj.read_text())) if fj else {}
    if not times:
        print("WARNING: no frames.json times found: every pair counts as near, nothing will be removed", file=sys.stderr)
    res = cm.filter_far_pairs(db, times, a.near_s, a.min_inliers, a.dry_run)
    print(json.dumps(res, indent=2))
    print(("would remove" if a.dry_run else "removed") + f" {res['far_pairs_removed']} of {res['far_pairs']} far pairs "
          f"({res['frames_without_any_link']} frames left with no link at all)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
