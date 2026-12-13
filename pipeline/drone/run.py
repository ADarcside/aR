"""
Drone driver. Off by default, branch `drone` only.

  python -m pipeline.drone.run --ply clean.ply --transform transform.json --colmap <sparse/0> --frames <frames> \
         --out <work dir> [--points world_points.npy] [--max-cams 150]

Writes <out>/cells.npz (labels + votes), <out>/report.json, <out>/junk_candidates.npy (Gaussian indices proposed
for removal). Removal itself is NOT done here: feed the candidates to pipeline/autofix.py's cluster test.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Sequence

import numpy as np

from pipeline.drone import cells as dc
from pipeline.drone import depth as dd
from pipeline.drone import roomgrid as rg
from pipeline.drone import stretch as ds


def zbuffer_points(cam: Dict[str, Any], intr: Dict[str, float], pts: np.ndarray, size, block: int = 8,
                   keep_within: float = 1.1) -> tuple:
    """Pixels (u,v) and depths z of world points seen by a camera (R = cam_from_world, c = centre).
    Coarse z-buffer: in each block x block pixel tile only points within keep_within x the nearest depth are kept,
    so points hidden behind a nearer surface don't pull the depth fit."""
    pc = (pts - cam["c"]) @ cam["R"].T
    z = pc[:, 2]
    ok = z > 0.2
    u = intr["fx"] * pc[ok, 0] / z[ok] + intr["cx"]
    v = intr["fy"] * pc[ok, 1] / z[ok] + intr["cy"]
    inside = (u >= 0) & (u < size[0]) & (v >= 0) & (v < size[1])
    u, v, z = u[inside], v[inside], z[ok][inside]
    if len(z):
        nbx = int(size[0]) // block + 1
        tile = (v.astype(int) // block) * nbx + (u.astype(int) // block)
        near = np.full(int(tile.max()) + 1, np.inf)
        np.minimum.at(near, tile, z)
        vis = z <= keep_within * near[tile]
        u, v, z = u[vis], v[vis], z[vis]
    return np.stack([u, v], 1), z


def run_drone(scene, cams: Dict[str, Any], depth_fn: Callable[[str], Optional[np.ndarray]], box_lo: Sequence[float],
              box_hi: Sequence[float], cfg: Optional[Dict[str, Any]] = None, up: Sequence[float] = (0, 1, 0),
              max_cams: int = 150, size: Optional[Sequence[int]] = None, log=print,
              grid_box: Optional[Sequence[Sequence[float]]] = None, open_sides: Sequence[str] = (),
              length_axis: int = 0) -> Dict[str, Any]:
    """
    scene: pipeline.floaters.Scene; cams: autofix.load_cameras output; depth_fn(name) -> metric depth HxW in the
    resolution given by `size` (w, h) or None to skip that photo. Returns report dict with cells, junk mask.
    """
    c = dc.merged(cfg)
    n_cells = int(np.prod(np.ceil((np.asarray(box_hi, float) - np.asarray(box_lo, float)) / c["cell_m"])))
    if n_cells > c.get("max_cells", 6_000_000):
        raise ValueError(f"drone box needs {n_cells} cells (limit {c.get('max_cells', 6_000_000)}): box too big, "
                         "pass the room's wall box or a tighter one")
    cells = dc.make_cells(box_lo, box_hi, c["cell_m"])
    scale_max = 2.0 * scene.sc.max(1)
    dc.add_splats(cells, scene.w, scene.op, scale_max, c["min_opacity"])
    names = sorted(cams["cams"])
    if len(names) > max_cams:
        names = [names[i] for i in np.linspace(0, len(names) - 1, max_cams).round().astype(int)]
    used = 0
    for name in names:
        d = depth_fn(name)
        if d is None:
            continue
        h, w = d.shape
        sx, sy = w / cams["w"], h / cams["h"]
        cam = cams["cams"][name]
        R = np.asarray(cam["R"], float)
        dc.carve(cells, {"R": R, "t": -R @ np.asarray(cam["c"], float), "fx": cams["fx"] * sx, "fy": cams["fy"] * sy,
                         "cx": cams["cx"] * sx, "cy": cams["cy"] * sy}, d, c)
        used += 1
    log(f"[drone] carved with {used} of {len(names)} photos")
    planes = dc.fit_planes(scene.w, scene.op, up)
    box = None
    if grid_box is not None:
        # the taped room's walls, floor and ceiling (trusted sides only) replace the fitted planes
        planes = rg.planes_from_grid(grid_box[0], grid_box[1], open_sides, length_axis) or planes
        box = rg.box_bounds(grid_box[0], grid_box[1], open_sides, length_axis)
    dc.label(cells, planes, c, box=box)
    junk = dc.junk_splats(cells, scene.w, scene.op, c["min_opacity"])
    outside = dc.outside_suspects(scene.w, scene.op, box, 0.3, c["min_opacity"]) if box is not None else np.zeros(len(junk), bool)
    st = ds.stretch_score(scene.w, scene.op, planes, None, scene.sc * 2, None)
    rep = {"photos_used": used, "planes": planes, "cells": dc.summary(cells), "junk_gaussians": int(junk.sum()),
           "outside_suspects": int(outside.sum()), "grid_used": box is not None,
           "stretch": st, "removal": "none here: candidates go through the auto fixer's photo test"}
    return {"report": rep, "cells": cells, "junk": junk, "outside": outside}


def save(out: Path, res: Dict[str, Any]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    cl = res["cells"]
    np.savez_compressed(out / "cells.npz", labels=cl.labels, free=cl.free, surf=cl.surf, seen=cl.seen, mass=cl.mass,
                        lo=cl.lo, cell=cl.cell)
    np.save(out / "junk_candidates.npy", np.flatnonzero(res["junk"]))           # free-space evidence
    np.save(out / "outside_suspects.npy", np.flatnonzero(res["outside"]))       # position only: weaker, kept apart
    (out / "report.json").write_text(json.dumps(res["report"], indent=1))


def main(argv: Optional[Sequence[str]] = None) -> int:  # pragma: no cover (needs a trained room + depth model)
    import cv2
    from pipeline import autofix as af
    from pipeline import floaters as fl

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ply", required=True, type=Path)
    ap.add_argument("--transform", required=True, type=Path)
    ap.add_argument("--colmap", required=True, type=Path)
    ap.add_argument("--dataparser", type=Path)
    ap.add_argument("--frames", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--points", type=Path, help="world-frame sparse points .npy for the depth fit (default: opaque Gaussian centres)")
    ap.add_argument("--capture", type=Path, help="capture.json: taped room box (and open_sides) guide the drone")
    ap.add_argument("--max-cams", type=int, default=150)
    ap.add_argument("--long-side", type=int, default=640)
    a = ap.parse_args(argv)
    tr = json.loads(a.transform.read_text())
    data, names, scene = af.load_scene(a.ply, tr)
    dp = json.loads(a.dataparser.read_text()) if a.dataparser else None
    cams = af.load_cameras(a.colmap, tr, dp, splat_xyz=af.splat_xyz(data, names))
    model = dd.load_depth_model()
    pts = np.load(a.points) if a.points else scene.w[scene.op > 0.8][::20]
    k = a.long_side / max(cams["w"], cams["h"])
    size = (int(cams["w"] * k), int(cams["h"] * k))
    intr = {"fx": cams["fx"] * k, "fy": cams["fy"] * k, "cx": cams["cx"] * k, "cy": cams["cy"] * k}

    def depth_fn(name: str):
        img = cv2.imread(str(a.frames / name))
        if img is None:
            return None
        rgb = cv2.cvtColor(cv2.resize(img, size), cv2.COLOR_BGR2RGB)
        uv, z = zbuffer_points(cams["cams"][name], intr, pts, size)
        return dd.metric_depth(model(rgb), uv, z)

    # cell box: the bulk of the opaque splats (a far floater would otherwise blow the cell count up)
    opq = scene.w[scene.op > 0.5]
    box = (np.percentile(opq, 0.5, axis=0) - 0.3, np.percentile(opq, 99.5, axis=0) + 0.3)
    gbox, osides, laxis = None, (), 0
    m = tr.get("metrics", {})
    # only S06's measured wall box counts as the grid (room_box_min/max is padded, and is a splat-percentile
    # box when the run was pinned or had no tape dims)
    if a.capture and m.get("room_box_walls_min") and m.get("room_box_walls_max"):
        osides = tuple(json.loads(a.capture.read_text()).get("open_sides", []))
        gbox = (m["room_box_walls_min"], m["room_box_walls_max"])
        laxis = 0 if m.get("length_axis", "x") == "x" else 2
    elif a.capture:
        print("[drone] transform.json has no measured wall box (pinned run or no tape dims): grid not used")
    res = run_drone(scene, cams, depth_fn, box[0], box[1], max_cams=a.max_cams, grid_box=gbox, open_sides=osides,
                    length_axis=laxis)
    save(a.out, res)
    print(json.dumps({k2: v for k2, v in res["report"].items() if k2 != "planes"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
