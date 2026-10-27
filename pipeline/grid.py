"""
Namma Space: walkable floor grid (NavGrid) from a normalized splat. NumPy + OpenCV only.

World frame from S06: metres, +Y up, floor at y=0. One cell per cell_m x cell_m on the floor.
  1. Every Gaussian with opacity >= min_opacity whose centre is in the body height band
     (beds, tables, walls) adds its opacity to its cell.
  2. A cell is an obstacle when that sum >= occupied_opacity_sum. Blobs smaller than
     min_obstacle_m2 are dropped (mid-air floaters in the aisle).
  3. Obstacles grow by agent_radius_m, and everything outside the viewer bounds (walls) is
     blocked.
  4. Only the free area connected to the start point is kept.
Bits are row-major (row = z, column = x) and MSB first, which is what viewer/src/collision/grid.ts reads.
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np


def occupancy_counts(world_xyz: np.ndarray, opacity: np.ndarray, origin: Tuple[float, float], width: int,
                     height: int, cell_m: float, band: Tuple[float, float], min_opacity: float) -> np.ndarray:
    sel = (world_xyz[:, 1] > band[0]) & (world_xyz[:, 1] < band[1]) & (opacity >= min_opacity)
    col = np.floor((world_xyz[sel, 0] - origin[0]) / cell_m).astype(np.int64)
    row = np.floor((world_xyz[sel, 2] - origin[1]) / cell_m).astype(np.int64)
    ok = (col >= 0) & (col < width) & (row >= 0) & (row < height)
    counts = np.zeros((height, width), dtype=np.float64)
    np.add.at(counts, (row[ok], col[ok]), opacity[sel][ok])
    return counts


def to_cell(x: float, z: float, origin: Tuple[float, float], cell_m: float) -> Tuple[int, int]:
    return int(np.floor((z - origin[1]) / cell_m)), int(np.floor((x - origin[0]) / cell_m))


def build_free_mask(
    world_xyz: np.ndarray,
    opacity: np.ndarray,
    bounds: Dict[str, float],
    start_xz: Tuple[float, float],
    cfg: Dict[str, Any],
    path_xz: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Returns (free mask [height, width] bool, grid metadata + stats)."""
    cell = float(cfg.get("cell_m", 0.05))
    band = tuple(float(v) for v in cfg.get("height_band_m", [0.2, 1.7]))
    radius = float(cfg.get("agent_radius_m", 0.25))
    thr = float(cfg.get("occupied_opacity_sum", 6.0))
    min_op = float(cfg.get("min_opacity", 0.2))
    min_blob = max(1, int(round(float(cfg.get("min_obstacle_m2", 0.05)) / (cell * cell))))

    # Grid covers the bounds plus the agent radius (bounds are already inset from the walls)
    origin = (bounds["minX"] - radius, bounds["minZ"] - radius)
    width = int(np.ceil((bounds["maxX"] - bounds["minX"] + 2 * radius) / cell))
    height = int(np.ceil((bounds["maxZ"] - bounds["minZ"] + 2 * radius) / cell))

    counts = occupancy_counts(world_xyz, opacity, origin, width, height, cell, band, min_op)
    occ = (counts >= thr).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(occ, connectivity=8)
    small = stats[:, cv2.CC_STAT_AREA] < min_blob
    small[0] = False
    occ[small[lab]] = 0

    r = max(1, int(round(radius / cell)))
    blocked = cv2.dilate(occ, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))) > 0
    xs = origin[0] + (np.arange(width) + 0.5) * cell
    zs = origin[1] + (np.arange(height) + 0.5) * cell
    inside = ((xs >= bounds["minX"]) & (xs <= bounds["maxX"]))[None, :] & \
             ((zs >= bounds["minZ"]) & (zs <= bounds["maxZ"]))[:, None]
    free = (~blocked) & inside

    # Keep the free area connected to the start (nearest free cell if the start itself is blocked)
    sr, sc = to_cell(start_xz[0], start_xz[1], origin, cell)
    start_free = bool(0 <= sr < height and 0 <= sc < width and free[sr, sc])
    if not start_free and free.any():
        rr, cc = np.nonzero(free)
        i = int(np.argmin((rr - sr) ** 2 + (cc - sc) ** 2))
        sr, sc = int(rr[i]), int(cc[i])
    if free.any():
        _, comp = cv2.connectedComponents(free.astype(np.uint8), connectivity=4)
        free = comp == comp[sr, sc]

    meta: Dict[str, Any] = {
        "cell_m": cell,
        "origin": [round(origin[0], 4), round(origin[1], 4)],
        "width": width,
        "height": height,
        "agent_radius_m": radius,
        "grid_free_m2": round(float(free.sum()) * cell * cell, 2),
        "grid_obstacle_m2": round(float(occ.sum()) * cell * cell, 2),
        "grid_start_free": start_free,
        "grid_start_xz": [round(origin[0] + (sc + 0.5) * cell, 3), round(origin[1] + (sr + 0.5) * cell, 3)],
    }
    if path_xz is not None and len(path_xz):
        pr = np.floor((path_xz[:, 1] - origin[1]) / cell).astype(np.int64)
        pc = np.floor((path_xz[:, 0] - origin[0]) / cell).astype(np.int64)
        ok = (pr >= 0) & (pr < height) & (pc >= 0) & (pc < width)
        meta["grid_path_free_pct"] = round(100.0 * float(free[pr[ok], pc[ok]].mean()) if ok.any() else 0.0, 1)
    return free, meta


def encode_free_bits(free: np.ndarray) -> str:
    return base64.b64encode(np.packbits(free.astype(np.uint8).ravel(), bitorder="big").tobytes()).decode("ascii")


def decode_free_bits(b64: str, width: int, height: int) -> np.ndarray:
    bits = np.unpackbits(np.frombuffer(base64.b64decode(b64), dtype=np.uint8), bitorder="big")
    return bits[: width * height].reshape(height, width).astype(bool)


def write_preview(path: Path, free: np.ndarray, path_cells: Optional[np.ndarray] = None, px: int = 4) -> None:
    """Top-down picture: grey = walkable, black = blocked, green = where the camera went. Row 0 at the top (z grows down)."""
    img = np.zeros(free.shape + (3,), dtype=np.uint8)
    img[free] = (150, 150, 150)
    if path_cells is not None and len(path_cells):
        img[path_cells[:, 0], path_cells[:, 1]] = (0, 220, 0)
    cv2.imwrite(str(path), cv2.resize(img, None, fx=px, fy=px, interpolation=cv2.INTER_NEAREST))
