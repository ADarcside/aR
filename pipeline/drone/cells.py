"""
Drone step 1: a 3D grid (10 cm cells) over the room box, with evidence per cell and one label per cell.

Evidence per cell (all automatic, nothing picked by hand):
  splats / opacity mass   how much of the model sits in the cell
  free votes              real cameras whose depth map shows a surface BEHIND the cell: the cell was seen as air
  surface votes           cameras whose depth map says the surface is at the cell
  seen                    cameras that saw the cell at all (not hidden behind a nearer surface)

Labels: LABELS below. Only JUNK cells are ever acted on, and only through the auto fixer's photo test.
Depth maps come from a depth model matched to COLMAP's own points (see depth.py); this file only needs metres.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

EMPTY, SURFACE, WALL, OBJECT, JUNK, SMEAR, UNSURE, OUTSIDE = range(8)
LABELS = ["empty", "surface", "wall", "object", "junk", "smear", "unsure", "outside"]  # WALL also covers floor and ceiling

DEFAULTS: Dict[str, Any] = {
    "cell_m": 0.10,
    "min_opacity": 0.05,
    "occupied_mass": 0.5,       # summed opacity for a cell to count as occupied
    "free_margin_m": 0.15,      # a camera sees "air" in a cell if its depth is more than this beyond the cell
    "surf_margin_m": 0.10,      # ... "surface" if its depth is within this of the cell
    "min_seen": 4,              # fewer cameras than this and the cell is UNSURE
    "junk_free_share": 0.8,     # junk: occupied, and at least this share of the votes say air ...
    "junk_min_free": 6,         # ... from at least this many cameras ...
    "junk_max_surface": 1,      # ... and at most this many say surface
    "plane_tol_m": 0.12,        # an occupied cell this close to a fitted plane is wall/floor/ceiling
    "smear_scale_cells": 3.0,   # occupied cell whose median splat is wider than this many cells
    "max_cells": 6_000_000,     # refuse a box bigger than this (memory: ~25 bytes per cell plus centres)
}


def merged(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    out.update(cfg or {})
    return out


@dataclass
class Cells:
    lo: np.ndarray
    shape: Tuple[int, int, int]
    cell: float
    mass: np.ndarray = field(default=None)       # opacity mass per cell
    count: np.ndarray = field(default=None)      # splats per cell
    wide: np.ndarray = field(default=None)       # median largest splat scale per cell / cell size
    free: np.ndarray = field(default=None)       # int16 votes
    surf: np.ndarray = field(default=None)
    seen: np.ndarray = field(default=None)
    labels: np.ndarray = field(default=None)

    def centres(self) -> np.ndarray:
        if getattr(self, "_centres", None) is None:      # cached: carve() asks once per photo
            idx = np.indices(self.shape).reshape(3, -1).T
            self._centres = self.lo + (idx + 0.5) * self.cell
        return self._centres

    def index_of(self, xyz: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        ij = np.floor((xyz - self.lo) / self.cell).astype(np.int64)
        ok = np.all((ij >= 0) & (ij < np.array(self.shape)), axis=1)
        return ij, ok


def make_cells(lo: Sequence[float], hi: Sequence[float], cell_m: float = 0.10) -> Cells:
    lo = np.asarray(lo, float)
    shape = tuple(int(x) for x in np.ceil((np.asarray(hi, float) - lo) / cell_m))
    z = lambda dt: np.zeros(shape, dt)
    return Cells(lo, shape, cell_m, mass=z(np.float32), count=z(np.int32), wide=z(np.float32),
                 free=z(np.int16), surf=z(np.int16), seen=z(np.int16), labels=z(np.uint8))


def add_splats(cells: Cells, xyz: np.ndarray, opacity: np.ndarray, scale_max: np.ndarray, min_opacity: float = 0.05) -> None:
    """Fills mass, count and wide from the Gaussians (world metres, opacity 0..1, largest axis in metres)."""
    use = opacity >= min_opacity
    ij, ok = cells.index_of(xyz)
    use &= ok
    ii = ij[use]
    flat = np.ravel_multi_index(ii.T, cells.shape)
    n = int(np.prod(cells.shape))
    cells.mass = np.bincount(flat, weights=opacity[use], minlength=n).reshape(cells.shape).astype(np.float32)
    cells.count = np.bincount(flat, minlength=n).reshape(cells.shape).astype(np.int32)
    # median scale per cell: sort by (cell, scale) then take the middle of each run
    sc = scale_max[use]
    order = np.lexsort((sc, flat))
    f, s = flat[order], sc[order]
    starts = np.r_[0, np.flatnonzero(np.diff(f)) + 1]
    ends = np.r_[starts[1:], len(f)]
    med = np.zeros(n, np.float32)
    med[f[starts]] = s[(starts + ends - 1) // 2]
    cells.wide = (med / cells.cell).reshape(cells.shape)


def carve(cells: Cells, cam: Dict[str, Any], depth: np.ndarray, cfg: Optional[Dict[str, Any]] = None,
          sample_every: int = 1) -> None:
    """
    Adds one camera's votes. cam: world_from_cam is NOT needed, give cam_from_world R (3x3), t (3), and pinhole
    fx, fy, cx, cy for the depth map's size. depth: HxW metres along the optical axis (+z forward), 0 or NaN = unknown.
    """
    c = merged(cfg)
    h, w = depth.shape
    p = cells.centres()
    pc = p @ np.asarray(cam["R"], float).T + np.asarray(cam["t"], float)
    z = pc[:, 2]
    front = z > 0.2
    u = np.zeros(len(p)); v = np.zeros(len(p))
    u[front] = cam["fx"] * pc[front, 0] / z[front] + cam["cx"]
    v[front] = cam["fy"] * pc[front, 1] / z[front] + cam["cy"]
    inside = front & (u >= 0) & (u < w - 1) & (v >= 0) & (v < h - 1)
    d = np.zeros(len(p))
    d[inside] = depth[v[inside].astype(int), u[inside].astype(int)]
    known = inside & np.isfinite(d) & (d > 0)
    behind_surface = known & (d > z + c["free_margin_m"])        # surface far beyond the cell: cell is air
    on_surface = known & (np.abs(d - z) <= c["surf_margin_m"])
    visible = behind_surface | on_surface                           # cells in front of the surface or on it
    # cells nearer than the depth were seen; cells beyond it are hidden and cast no vote
    cells.free += behind_surface.reshape(cells.shape).astype(np.int16)
    cells.surf += on_surface.reshape(cells.shape).astype(np.int16)
    cells.seen += visible.reshape(cells.shape).astype(np.int16)


def fit_planes(xyz: np.ndarray, opacity: np.ndarray, up: Sequence[float] = (0, 1, 0), max_planes: int = 6,
               tol: float = 0.05, iters: int = 300, seed: int = 0) -> List[Dict[str, Any]]:
    """RANSAC planes (floor, ceiling, walls) from opaque splat centres. Each plane: n (unit), d, name."""
    rng = np.random.default_rng(seed)
    pts = xyz[opacity > 0.5]
    if len(pts) > 60000:
        pts = pts[rng.choice(len(pts), 60000, replace=False)]
    up = np.asarray(up, float)
    planes: List[Dict[str, Any]] = []
    remain = pts
    for _ in range(max_planes):
        if len(remain) < 200:
            break
        best, best_in = None, None
        for _ in range(iters):
            s = remain[rng.choice(len(remain), 3, replace=False)]
            n = np.cross(s[1] - s[0], s[2] - s[0])
            nn = np.linalg.norm(n)
            if nn < 1e-9:
                continue
            n /= nn
            d = -n @ s[0]
            inl = np.abs(remain @ n + d) < tol
            if best_in is None or inl.sum() > best_in.sum():
                best, best_in = (n, d), inl
        if best is None or best_in.sum() < 0.05 * len(pts):
            break
        # refine on the inliers
        q = remain[best_in]
        cen = q.mean(0)
        n = np.linalg.svd(q - cen)[2][-1]
        d = -n @ cen
        horiz = abs(n @ up)
        name = "wall" if horiz < 0.3 else ("floor" if (cen @ up) < np.median(pts @ up) else "ceiling")
        planes.append({"n": n.tolist(), "d": float(d), "name": name, "inliers": int(best_in.sum())})
        remain = remain[np.abs(remain @ n + d) >= tol]
    return planes


def label(cells: Cells, planes: Sequence[Dict[str, Any]] = (), cfg: Optional[Dict[str, Any]] = None,
          box: Optional[Tuple[Sequence[float], Sequence[float]]] = None) -> np.ndarray:
    c = merged(cfg)
    occ = cells.mass >= c["occupied_mass"]
    votes = cells.free + cells.surf
    seen_enough = cells.seen >= c["min_seen"]
    lab = np.full(cells.shape, UNSURE, np.uint8)
    lab[seen_enough & ~occ] = EMPTY
    on_plane = np.zeros(cells.shape, bool)
    if len(planes):
        cen = cells.centres()
        for pl in planes:
            dist = np.abs(cen @ np.asarray(pl["n"]) + pl["d"]).reshape(cells.shape)
            on_plane |= dist <= c["plane_tol_m"]
    air_share = cells.free / np.maximum(votes, 1)
    junk = (occ & seen_enough & (cells.free >= c["junk_min_free"]) & (air_share >= c["junk_free_share"])
            & (cells.surf <= c["junk_max_surface"]) & ~on_plane)
    smear = occ & seen_enough & ~junk & (cells.wide >= c["smear_scale_cells"])
    solid = occ & seen_enough & ~junk & ~smear
    lab[solid & on_plane] = WALL
    lab[solid & ~on_plane] = OBJECT
    lab[smear] = SMEAR
    lab[junk] = JUNK
    lab[occ & ~seen_enough] = UNSURE
    if box is not None:     # taped room box from the virtual grid; +-inf on open sides = not trusted, never 'outside'
        cen = cells.centres()
        lo, hi = np.asarray(box[0], float), np.asarray(box[1], float)
        out = np.any((cen < lo - c["plane_tol_m"]) | (cen > hi + c["plane_tol_m"]), axis=1).reshape(cells.shape)
        lab[out & ~(lab == JUNK)] = OUTSIDE
    cells.labels = lab
    return lab


def junk_splats(cells: Cells, xyz: np.ndarray, opacity: np.ndarray, min_opacity: float = 0.05) -> np.ndarray:
    """Boolean mask of Gaussians sitting in JUNK cells. A proposal only; the fixer's photo test decides."""
    ij, ok = cells.index_of(xyz)
    out = np.zeros(len(xyz), bool)
    sel = ok & (opacity >= min_opacity)
    out[sel] = cells.labels[tuple(ij[sel].T)] == JUNK
    return out


def summary(cells: Cells) -> Dict[str, Any]:
    n = np.bincount(cells.labels.ravel(), minlength=len(LABELS))
    return {"cells": int(cells.labels.size), "cell_m": cells.cell, "counts": {LABELS[i]: int(n[i]) for i in range(len(LABELS))}}


def outside_suspects(xyz: np.ndarray, opacity: np.ndarray, box: Tuple[Sequence[float], Sequence[float]],
                     pad_m: float = 0.3, min_opacity: float = 0.05) -> np.ndarray:
    """Gaussians centred more than pad_m past a TRUSTED side of the grid box. A suspect only: walls are partly
    drawn by splats centred just outside them, so position alone never removes anything (photo test decides)."""
    lo, hi = np.asarray(box[0], float), np.asarray(box[1], float)
    out = np.any((xyz < lo - pad_m) | (xyz > hi + pad_m), axis=1)
    return out & (opacity >= min_opacity)
