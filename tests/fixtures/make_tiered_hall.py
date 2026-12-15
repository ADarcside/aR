"""Synthetic tiered hall (Gaussian centres + opacity) for the stair-aware map tests. Metres, +Y up.

Layout (x across, z away from the stage; hall 20 m x 20 m):
  - stage: x 2..12, z 0..2.5, 1.0 m high, with two side steps (0.33, 0.66) on its right (x 12..13.2)
  - front floor strip z 0..3 at y = 0 (stage footprint excluded)
  - 15 rows, pitch 1.0 m from z = 3: each tread rises by a riser that grows 0.12 -> 0.40 m
  - seats x 3..17 on every tread (hollow below the cushion, floor under them not seen), side aisles x 0.2..3 and 17..19.8
  - walls around the hall, 3.5 m above the local floor
"""
from __future__ import annotations

import numpy as np

CELL = 0.05
ROWS = 15
PITCH = 1.0
Z0 = 3.0
X_MAX, Z_MAX = 20.0, 20.0


def riser(k: int) -> float:
    return 0.12 + (0.40 - 0.12) * k / (ROWS - 1)


def row_height(k: int) -> float:
    """Floor height of tread k (0-based); -1 = the front floor."""
    return float(sum(riser(i) for i in range(k + 1)))


def floor_height_at(x: float, z: float) -> float:
    if z < 2.5 and 2.0 <= x < 12.0:
        return 1.0
    if z < 2.5 and 12.0 <= x < 12.6:
        return 0.66
    if z < 2.5 and 12.6 <= x < 13.2:
        return 0.33
    if z < Z0:
        return 0.0
    k = min(ROWS - 1, int((z - Z0) // PITCH))
    return row_height(k)


def aisle_step_height(z: float, k: int) -> float:
    """Realistic aisle (aisle_steps=2): two steps per row, the first half of tread k is half a riser lower."""
    if k >= 0 and (z - Z0) % PITCH < 0.5 * PITCH:
        return row_height(k) - riser(k) / 2
    return row_height(k)


def make_hall(seed: int = 0, cushion: float = 0.45, aisle_steps: int = 1, riser_faces: bool = False):
    """cushion: seat cushion height above its row; aisle_steps: 1 (one step per row, riser up to 0.40 m) or 2
    (two half steps per row, as most halls); riser_faces: vertical faces on the aisle steps."""
    rng = np.random.default_rng(seed)
    pts, ops = [], []
    xs = np.arange(CELL / 2, X_MAX, CELL)
    zs = np.arange(CELL / 2, Z_MAX, CELL)
    aisle = lambda x: x < 3.0 or x > 17.0  # noqa: E731
    for z in zs:
        for x in xs:
            if z >= Z0 + ROWS * PITCH:
                continue
            h = floor_height_at(x, z)
            k = int((z - Z0) // PITCH) if z >= Z0 else -1
            if aisle_steps == 2 and k >= 0 and aisle(x):
                h = aisle_step_height(z, k)
            under_seat = k >= 0 and 3.0 <= x <= 17.0 and (z - Z0) % PITCH >= 0.4 and (z - Z0) % PITCH < 0.9
            if not under_seat:
                for j in range(8):  # dense floor so the flat map sees it as solid above 0.2 m
                    pts.append((x, h + 0.002 * j, z))
                    ops.append(1.0)
            else:
                # seat: hollow below the cushion, cushion at +cushion, back to +1.0 on the rear 0.1 m
                for y in np.arange(h + cushion, h + cushion + 0.1, 0.0125):
                    pts.append((x, y, z))
                    ops.append(1.0)
                if (z - Z0) % PITCH >= 0.8:
                    for y in np.arange(h + cushion + 0.1, h + 1.0, 0.05):
                        pts.append((x, y, z))
                        ops.append(1.0)
    if riser_faces:
        edges = []
        for k in range(ROWS):
            lo = row_height(k - 1) if k > 0 else 0.0
            if aisle_steps == 2:
                edges += [(Z0 + k * PITCH, lo, row_height(k) - riser(k) / 2), (Z0 + (k + 0.5) * PITCH, row_height(k) - riser(k) / 2, row_height(k))]
            else:
                edges.append((Z0 + k * PITCH, lo, row_height(k)))
        for ze, a, b in edges:
            for x in xs:
                if aisle(x):
                    for y in np.arange(a, b, 0.0125):
                        pts.append((x, y, ze - 0.01))
                        ops.append(1.0)
    # walls (floor-relative height 3.5 m)
    for z in zs:
        for x in (CELL / 2, X_MAX - CELL / 2):
            h = floor_height_at(x, z) if z < Z0 + ROWS * PITCH else 0.0
            for y in np.arange(h, h + 3.5, 0.1):
                pts.append((x, y, z))
                ops.append(1.0)
    for x in xs:
        for y in np.arange(0.0, 3.5, 0.1):
            pts.append((x, y, CELL / 2))
            ops.append(1.0)
        hb = row_height(ROWS - 1)
        zb = Z0 + ROWS * PITCH - CELL / 2
        for y in np.arange(hb, hb + 3.5, 0.1):
            pts.append((x, y, zb))
            ops.append(1.0)
    p = np.asarray(pts, dtype=np.float64) + rng.normal(0, 0.001, (len(pts), 3))
    return p, np.asarray(ops, dtype=np.float64)


BOUNDS = {"minX": 0.3, "maxX": X_MAX - 0.3, "minZ": 0.3, "maxZ": Z0 + ROWS * PITCH - 0.3}
