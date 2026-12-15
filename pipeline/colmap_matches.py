"""
Namma Space: drop weak links between frames that are far apart in time, from a COLMAP database (S03 option, default off).

Problem (15 Dec, tiered hall): the vocabulary-tree matcher pairs each frame with its 50 most similar frames, and identical
seat rows are "most similar", so many links join different passes on the wrong row, and the global mapper folds the hall.
A real link between two passes far apart in time (a loop closure) has many inliers; a wrong row-to-row link has few.

`filter_far_pairs` deletes rows of `two_view_geometries` (pair_id, rows = inlier matches, ...) for pairs whose frames are
more than near_window_s apart in video time AND whose inlier count is below min_far_inliers. Pairs inside a pass
(plain walls: few inliers but near in time) are never touched. A frame with no time is treated as near everything.

colmap.db is copied to colmap.db.prefilter once; every later run restores from that copy first, so thresholds can be
tried in any order. COLMAP documents pair ids as: image_id2 = pair_id % 2147483647, image_id1 = (pair_id - image_id2) / 2147483647.
"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

PAIR_MOD = 2147483647
BUCKETS = (15, 30, 60, 120, 250, 500)   # far-pair inlier histogram: <15, 15-30, 30-60, 60-120, 120-250, 250-500, 500+


def pair_id_to_image_ids(pair_id: int) -> tuple:
    i2 = pair_id % PAIR_MOD
    return (pair_id - i2) // PAIR_MOD, i2


def _bucket_label(i: int) -> str:
    edges = (0,) + BUCKETS
    return f"{edges[i]}-{BUCKETS[i]}" if i < len(BUCKETS) else f"{BUCKETS[-1]}+"


def _histogram(values: Sequence[int]) -> Dict[str, int]:
    hist = {_bucket_label(i): 0 for i in range(len(BUCKETS) + 1)}
    for v in values:
        i = next((k for k, e in enumerate(BUCKETS) if v < e), len(BUCKETS))
        hist[_bucket_label(i)] += 1
    return hist


def prefilter_path(db: Path) -> Path:
    return Path(str(db) + ".prefilter")


def filter_far_pairs(db_path: Path, times: Dict[str, float], near_window_s: float = 20.0, min_far_inliers: int = 120,
                     dry_run: bool = False, fresh_matches: bool = False) -> Dict[str, Any]:
    """
    Returns pairs, far pairs, far pairs kept / removed, a histogram of far-pair inliers, and the frames left with no far
    link or no link at all. dry_run changes nothing (reads the .prefilter copy when there is one).
    fresh_matches: the matcher just ran on this db (not a reuse_matches re-map), so the .prefilter copy is refreshed
    from it instead of restored over it.
    """
    db = Path(db_path)
    pre = prefilter_path(db)
    if not dry_run:
        if pre.is_file() and not fresh_matches:
            shutil.copy2(pre, db)          # always start from the unfiltered matches
        else:
            shutil.copy2(db, pre)
        src = db
    else:
        src = pre if pre.is_file() else db
    con = sqlite3.connect(f"file:{src}?mode=ro", uri=True) if dry_run else sqlite3.connect(str(db))
    try:
        names = {int(i): n for i, n in con.execute("SELECT image_id, name FROM images")}
        rows = [(int(p), int(r)) for p, r in con.execute("SELECT pair_id, rows FROM two_view_geometries")]
        remove: List[int] = []
        far_inliers: List[int] = []
        far_total = 0
        links_far = {i: 0 for i in names}
        links_all = {i: 0 for i in names}
        for pid, nrows in rows:
            a, b = pair_id_to_image_ids(pid)
            ta, tb = times.get(names.get(a, "")), times.get(names.get(b, ""))
            far = ta is not None and tb is not None and abs(ta - tb) > near_window_s
            if far:
                far_total += 1
                far_inliers.append(nrows)
            if far and nrows < min_far_inliers:
                remove.append(pid)
                continue
            if nrows > 0:
                for i in (a, b):
                    if i in links_all:
                        links_all[i] += 1
                        if far:
                            links_far[i] += 1
        if remove and not dry_run:
            con.executemany("DELETE FROM two_view_geometries WHERE pair_id = ?", [(p,) for p in remove])
            con.commit()
    finally:
        con.close()
    return {
        "pairs": len(rows),
        "far_pairs": far_total,
        "far_pairs_removed": len(remove),
        "far_pairs_kept": far_total - len(remove),
        "far_inlier_histogram": _histogram(far_inliers),
        "frames": len(names),
        "frames_without_far_link": sum(1 for v in links_far.values() if v == 0),
        "frames_without_any_link": sum(1 for v in links_all.values() if v == 0),
        "near_window_s": near_window_s,
        "min_far_inliers": min_far_inliers,
        "dry_run": dry_run,
    }
