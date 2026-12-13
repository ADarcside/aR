"""
Virtual room grid (plan v2, part A). A REFERENCE only: never drawn into the model or the viewer scene.

Built right after S03 from COLMAP's own points and camera path (no training needed), in model units:
  floor (RANSAC, S06's method) -> upright -> wall yaw -> outer wall layers -> ceiling.
Then compared with the taped room (capture.json room_dims_m: length, width, height). Each direction gets its own
scale (metres per model unit). If they disagree by more than `warn_pct` the poses are stretched.

Sides listed in `open_sides` (length_min, length_max, width_min, width_max, ceiling) are not trusted: a direction
is only used when both of its sides are trusted. Corridors with an open side give no width estimate.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from pipeline import normalize as nz

DEFAULTS: Dict[str, Any] = {
    "warn_pct": 5.0,              # same limit as room_dims_gate
    "floor_band_fraction": 0.25,
    "min_points": 2000,
    "drift_slices": 4,
    "drift_max_pct": 3.0,         # a wall position that moves more than this along the room: uneven stretch
    "cell_m": 0.10,
}
DIRECTIONS = ("length", "width", "height")
SIDES = ("length_min", "length_max", "width_min", "width_max", "ceiling")


def _cfg(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    out.update(cfg or {})
    return out


def _layer_drift(coord: np.ndarray, along: np.ndarray, at: float, band: float, slices: int) -> Optional[float]:
    """Spread of a layer's position (coord near `at`) across slices of `along`, in the layer's own units."""
    sel = np.abs(coord - at) < band
    if sel.sum() < 100 * slices:
        return None
    a, c = along[sel], coord[sel]
    edges = np.quantile(a, np.linspace(0, 1, slices + 1))
    meds = []
    for i in range(slices):
        m = (a >= edges[i]) & (a <= edges[i + 1])
        if m.sum() >= 30:
            meds.append(float(np.median(c[m])))
    return float(max(meds) - min(meds)) if len(meds) >= 2 else None


def build_room_grid(images: Dict[int, Dict[str, Any]], points: np.ndarray, dims: Dict[str, Any],
                    open_sides: Sequence[str] = (), cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """images: parsed images.txt; points: (N,3) COLMAP points (model units); dims: {length,width,height} metres."""
    c = _cfg(cfg)
    dims = dict(dims)
    if float(dims["width"]) > float(dims["length"]):     # the grid calls the longer horizontal side 'length'
        dims["length"], dims["width"] = dims["width"], dims["length"]
    bad = [s for s in open_sides if s not in SIDES]
    if bad:
        raise ValueError(f"unknown open side {bad}; use {SIDES}")
    pts = np.asarray(points, float)
    if len(pts) < c["min_points"]:
        raise ValueError(f"only {len(pts)} COLMAP points; the grid needs at least {c['min_points']}")
    centers, ups, _ = nz.camera_centers_and_ups(images)
    up = np.median(ups, axis=0)
    up /= np.linalg.norm(up)
    floor = nz.ransac_floor(pts, up, c["floor_band_fraction"])
    n, d = floor["normal"], floor["d"]
    r = nz.rotation_to_y_up(n, floor["inliers"])
    cm = np.median(centers, axis=0)
    origin = cm - (cm @ n + d) * n

    def to_aligned(p: np.ndarray) -> np.ndarray:
        return (p - origin) @ r.T

    a_pts, a_cam = to_aligned(pts), to_aligned(centers)
    cam_y = float(np.median(a_cam[:, 1]))
    if cam_y <= 0:
        raise ValueError("cameras are below the fitted floor")
    on_path = nz.path_mask(a_pts[:, [0, 2]], a_cam[:, [0, 2]], 0.2 * cam_y)
    ceiling = nz.strongest_layer(a_pts[on_path, 1], 1.25 * cam_y, 4.0 * cam_y, 0.01 * cam_y)
    top = min(0.85 * ceiling, 1.8 * cam_y) if ceiling else 1.8 * cam_y
    mid = (a_pts[:, 1] > 0.25 * cam_y) & (a_pts[:, 1] < top)
    if mid.sum() < 500:
        raise ValueError("too few wall points between floor and ceiling")
    yaw = nz.wall_yaw(a_pts[mid][:, [0, 2]], np.ones(int(mid.sum())))
    ry = nz.yaw_rotation(yaw)
    r_full = ry @ r
    a_pts, a_cam = (p @ ry.T for p in (a_pts, a_cam))
    wall_pts = a_pts[mid]
    walked = {ax: tuple(np.percentile(a_cam[:, ax], [2, 98])) for ax in (0, 2)}
    walls = {ax: nz.outer_walls(wall_pts[:, ax], 0.02 * cam_y, walked=walked[ax], clearance=0.1 * cam_y) for ax in (0, 2)}
    span = {ax: float(walls[ax][1] - walls[ax][0]) for ax in (0, 2)}
    long_ax = 0 if span[0] >= span[2] else 2
    short_ax = 2 - long_ax
    spans = {"length": span[long_ax], "width": span[short_ax], "height": float(ceiling) if ceiling else None}

    trusted = {
        "length": not ({"length_min", "length_max"} & set(open_sides)),
        "width": not ({"width_min", "width_max"} & set(open_sides)),
        "height": bool(ceiling) and "ceiling" not in open_sides,
    }
    scale = {k: (float(dims[k]) / spans[k] if trusted[k] and spans[k] else None) for k in DIRECTIONS}

    # evenness: does a wall's position move along the room? (slices along the other horizontal axis)
    drift: Dict[str, Optional[float]] = {}
    for name, ax, other in (("length", long_ax, short_ax), ("width", short_ax, long_ax)):
        vals = [_layer_drift(wall_pts[:, ax], wall_pts[:, other], float(w), 0.05 * span[ax], int(c["drift_slices"]))
                for w in walls[ax]]
        vals = [v / span[ax] * 100 for v in vals if v is not None]
        drift[name] = round(max(vals), 2) if vals else None
    if ceiling:
        ceil_pts = a_pts
        v = _layer_drift(ceil_pts[:, 1], ceil_pts[:, long_ax], float(ceiling), 0.05 * ceiling, int(c["drift_slices"]))
        drift["height"] = round(v / ceiling * 100, 2) if v is not None else None
    else:
        drift["height"] = None

    return {
        "schema_version": 1,
        "model_units": True,
        "axes": {"length": long_ax, "width": short_ax},      # index into the aligned frame (0 = x, 2 = z; y is up)
        "rotation": r_full.tolist(),                          # aligned = (model - origin) @ rotation.T
        "origin": origin.tolist(),
        "walls": {"x": [float(v) for v in walls[0]], "z": [float(v) for v in walls[2]]},
        "ceiling": float(ceiling) if ceiling else None,
        "camera_height": cam_y,
        "spans_model": spans,
        "taped_m": {k: float(dims[k]) for k in DIRECTIONS},
        "trusted": trusted,
        "open_sides": list(open_sides),
        "scale_m_per_unit": scale,
        "drift_pct": drift,
        "cell_m": c["cell_m"],
        "floor_rms": float(floor["rms"]),
    }


def stretch_check(grid: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Per-direction stretch against the tape. verdict: pass | fail | unknown (fewer than 2 trusted directions)."""
    c = _cfg(cfg)
    est = {k: v for k, v in grid["scale_m_per_unit"].items() if v}
    if len(est) < 2:
        return {"verdict": "unknown", "reason": "fewer than 2 trusted directions", "scale_m_per_unit": est}
    k = float(np.median(list(est.values())))
    err = {key: round(abs(v / k - 1) * 100, 2) for key, v in est.items()}
    worst = max(err, key=err.get)
    even = all((grid["drift_pct"].get(key) or 0.0) <= c["drift_max_pct"] for key in est)
    return {"verdict": "fail" if err[worst] > c["warn_pct"] else "pass", "median_scale": k, "error_pct": err,
            "worst_direction": worst, "limit_pct": c["warn_pct"], "even": even,
            "stretch_ratio": {key: round(v / k, 3) for key, v in est.items()}}


def _open_dirs(open_sides: Sequence[str]) -> set:
    """Open sides per direction. Which end is 'min' depends on the model's frame, which the operator can't know,
    so one open side of a direction makes both of its sides untrusted (fewer suspects, never more)."""
    s = set(open_sides)
    out = set()
    for d in ("length", "width"):
        if {f"{d}_min", f"{d}_max"} & s:
            out |= {f"{d}_min", f"{d}_max"}
    return out | ({"ceiling"} & s)


def planes_from_grid(box_lo: Sequence[float], box_hi: Sequence[float], open_sides: Sequence[str] = (),
                     length_axis: int = 0) -> List[Dict[str, Any]]:
    """Walls, floor and ceiling of the taped box in the S06 world frame (y up, metres) for the drone.
    box_lo/hi: world box (e.g. S06 room_box). Open sides are skipped (the drone then ignores them)."""
    lo, hi = np.asarray(box_lo, float), np.asarray(box_hi, float)
    open_sides = _open_dirs(open_sides)
    names = {("length", 0): "length_min", ("length", 1): "length_max", ("width", 0): "width_min", ("width", 1): "width_max"}
    width_axis = 2 - length_axis
    planes = []
    for ax, role in ((length_axis, "length"), (width_axis, "width")):
        for side, bound in enumerate((lo[ax], hi[ax])):
            if names[(role, side)] in open_sides:
                continue
            nv = np.zeros(3); nv[ax] = 1.0
            planes.append({"n": nv.tolist(), "d": float(-bound), "name": "wall", "from_grid": True})
    nv = np.array([0, 1.0, 0])
    planes.append({"n": nv.tolist(), "d": float(-lo[1]), "name": "floor", "from_grid": True})
    if "ceiling" not in open_sides:
        planes.append({"n": nv.tolist(), "d": float(-hi[1]), "name": "ceiling", "from_grid": True})
    return planes


def box_bounds(box_lo: Sequence[float], box_hi: Sequence[float], open_sides: Sequence[str] = (),
               length_axis: int = 0) -> tuple:
    """(lo, hi) of the taped box with -inf/+inf on open sides, so open sides are never used as walls."""
    lo, hi = np.asarray(box_lo, float).copy(), np.asarray(box_hi, float).copy()
    open_sides = _open_dirs(open_sides)
    width_axis = 2 - length_axis
    for ax, a, b in ((length_axis, "length_min", "length_max"), (width_axis, "width_min", "width_max")):
        if a in open_sides:
            lo[ax] = -np.inf
        if b in open_sides:
            hi[ax] = np.inf
    if "ceiling" in open_sides:
        hi[1] = np.inf
    return lo, hi
