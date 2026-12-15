"""
Namma Space: stair-aware walkable map for tiered floors (auditoriums, lecture halls). Off by default
(grid.tiers.enabled: false); with it off nothing in grid.py changes.

The flat map measures obstacles above one floor at y = 0. In a tiered hall the rows climb, so the
back rows would read as walls. Here every 5 cm cell gets its own floor height h:
  1. h = the lowest strong horizontal layer of Gaussians (2 cm opacity histogram) between
     floor_min_m and max_rise_m. Layers below the fitted floor (y = 0) - 0.05 m are reflections and dropped.
  2. A cell whose h sits far above its neighbours' low percentile is a seat top, not floor: its h is dropped.
     Cells without h (floor hidden under seats) take the median of known neighbours within fill_radius_m,
     repeated fill_passes times; still none = blocked.
  2b. Never worse than the flat map: cells the flat map walks keep y = 0 where no plausible low floor was found
     (a plain floor drawn by a few big Gaussians has no layer of its own) and stay walkable.
  3. Obstacles are measured relative to the local floor (same band, thresholds, blob filter, dilation
     and bounds as the flat map): every Gaussian is moved down by the h of its own cell and the flat code runs.
  4. Two neighbouring cells connect only when their heights differ by at most max_step_m. The walkable area is the
     part reachable from the start under that rule, so riser faces and the stage edge stay walls and routes use
     the aisle steps.
Heights go into grid.json as floor_heights {y0_m, dy_m, b64 = uint16 little endian per cell, row-major,
65535 = unknown} plus max_step_m. free_bits_b64 stays valid on its own; old viewers ignore the extras.
"""

from __future__ import annotations

import base64
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np

UNKNOWN_U16 = 65535
DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "floor_min_m": -0.1,           # layers below this are ignored (under the floor)
    "max_rise_m": 6.0,             # highest floor searched for
    "bin_m": 0.02,                 # histogram bin
    "layer_opacity_sum": 3.0,      # a layer: contiguous bins whose opacity adds up to this in a cell
    "reflection_margin_m": 0.05,   # layers below (fitted floor - this) are reflections
    "max_step_m": 0.45,            # largest riser a walker climbs
    "fill_radius_m": 0.3,          # unknown-floor cells take the median of known cells this close
    "fill_passes": 3,
    "outlier_m": 0.42,             # a cell this far above its neighbours' 25th percentile is a seat top
    "outlier_radius_m": 0.4,
    "height_dy_m": 0.01,           # storage resolution
}


def settings(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    out.update((cfg or {}).get("tiers", {}) or {})
    return out


def enabled(cfg: Optional[Dict[str, Any]]) -> bool:
    return bool(settings(cfg).get("enabled", False))


def _cell_index(world_xyz: np.ndarray, origin: Tuple[float, float], width: int, height: int, cell: float):
    col = np.floor((world_xyz[:, 0] - origin[0]) / cell).astype(np.int64)
    row = np.floor((world_xyz[:, 2] - origin[1]) / cell).astype(np.int64)
    ok = (col >= 0) & (col < width) & (row >= 0) & (row < height)
    return row, col, ok


def raw_floor_heights(world_xyz: np.ndarray, opacity: np.ndarray, origin: Tuple[float, float], width: int,
                      height: int, cell: float, s: Dict[str, Any], min_opacity: float) -> np.ndarray:
    """Lowest strong layer per cell (metres), NaN where none. Processed in row stripes to bound memory."""
    # Searched from a little below floor_min_m so the fitted floor can still reject reflections beneath it
    lo = float(s["floor_min_m"]) - 0.5
    top = float(s["max_rise_m"])
    bin_m = float(s["bin_m"])
    nb = max(2, int(np.ceil((top - lo) / bin_m)))
    thr = float(s["layer_opacity_sum"])
    sel = (opacity >= min_opacity) & (world_xyz[:, 1] >= lo) & (world_xyz[:, 1] < top)
    row, col, ok = _cell_index(world_xyz, origin, width, height, cell)
    sel &= ok
    r, c, y, op = row[sel], col[sel], world_xyz[sel, 1], opacity[sel]
    b = np.minimum(nb - 1, np.floor((y - lo) / bin_m).astype(np.int64))
    out = np.full((height, width), np.nan, dtype=np.float32)
    stripe = 64
    order = np.argsort(r, kind="stable")
    r, c, b, op, y = r[order], c[order], b[order], op[order], y[order]
    edges = np.searchsorted(r, np.arange(0, height + stripe, stripe))
    for k, r0 in enumerate(range(0, height, stripe)):
        r1 = min(height, r0 + stripe)
        i0, i1 = edges[k], edges[k + 1] if k + 1 < len(edges) else len(r)
        if i1 <= i0:
            continue
        rr, cc, bb, oo, yy = r[i0:i1] - r0, c[i0:i1], b[i0:i1], op[i0:i1], y[i0:i1]
        n = (r1 - r0) * width
        flat = (bb * n + rr * width + cc)
        hist = np.bincount(flat, weights=oo, minlength=nb * n).reshape(nb, n)
        ysum = np.bincount(flat, weights=oo * yy, minlength=nb * n).reshape(nb, n)
        # Smooth over 3 bins so a layer split by a bin edge still counts
        sm = hist.copy()
        sm[1:] += hist[:-1]
        sm[:-1] += hist[1:]
        strong = sm >= thr
        has = strong.any(axis=0)
        first = np.argmax(strong, axis=0)
        idx = np.nonzero(has)[0]
        if not len(idx):
            continue
        f = first[idx]
        # Height = opacity-weighted mean over the layer's 3 bins
        w3 = hist[f, idx] + np.where(f > 0, hist[np.maximum(f - 1, 0), idx], 0) + np.where(f < nb - 1, hist[np.minimum(f + 1, nb - 1), idx], 0)
        y3 = ysum[f, idx] + np.where(f > 0, ysum[np.maximum(f - 1, 0), idx], 0) + np.where(f < nb - 1, ysum[np.minimum(f + 1, nb - 1), idx], 0)
        h = np.where(w3 > 0, y3 / np.maximum(w3, 1e-9), lo + (f + 0.5) * bin_m)
        out[r0:r1].reshape(-1)[idx] = h.astype(np.float32)
    return out


def _window_stat(h: np.ndarray, radius_cells: int, q: float) -> np.ndarray:
    """q-th percentile of known (non-NaN) heights in the window around each cell (offsets every 2nd cell
    to bound memory), NaN where none known."""
    H, W = h.shape
    r = radius_cells
    pad = np.pad(h, r, constant_values=np.nan)
    stack = np.stack([pad[dr:dr + H, dc:dc + W] for dr in range(0, 2 * r + 1, 2) for dc in range(0, 2 * r + 1, 2)])
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        return np.nanpercentile(stack, q, axis=0).astype(np.float32)


def floor_heights(world_xyz: np.ndarray, opacity: np.ndarray, origin: Tuple[float, float], width: int,
                  height: int, cell: float, s: Dict[str, Any], min_opacity: float) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Per-cell floor height (NaN = unknown) after reflection, seat-top and hole handling."""
    h = raw_floor_heights(world_xyz, opacity, origin, width, height, cell, s, min_opacity)
    known0 = int(np.isfinite(h).sum())
    # Fitted floor = the mode of the lowest layers; below it - margin is a reflection
    vals = h[np.isfinite(h)]
    if len(vals):
        hist, edges = np.histogram(vals, bins=np.arange(float(vals.min()), float(vals.min()) + 6.0, 0.05))
        base = float(edges[int(np.argmax(hist))]) if len(hist) else 0.0
        h[h < min(base, 0.0) - float(s["reflection_margin_m"])] = np.nan
    r_cells = max(1, int(round(float(s["fill_radius_m"]) / cell)))
    # Seat tops: far above the neighbours nearby
    # (a low percentile, not the median: a wide block of seats would otherwise be its own neighbourhood)
    low = _window_stat(h, max(2, int(round(float(s["outlier_radius_m"]) / cell))), 25.0)
    outlier = np.isfinite(h) & np.isfinite(low) & (h - low > float(s["outlier_m"]))
    h[outlier] = np.nan
    for _ in range(int(s["fill_passes"])):
        miss = ~np.isfinite(h)
        if not miss.any():
            break
        med = _window_stat(h, r_cells, 50.0)
        fill = miss & np.isfinite(med)
        if not fill.any():
            break
        h[fill] = med[fill]
    stats = {"tiers_cells_with_layer": known0, "tiers_seat_top_cells": int(outlier.sum()),
             "tiers_unknown_cells": int((~np.isfinite(h)).sum()),
             "tiers_floor_min_m": round(float(np.nanmin(h)), 3) if np.isfinite(h).any() else None,
             "tiers_floor_max_m": round(float(np.nanmax(h)), 3) if np.isfinite(h).any() else None}
    return h, stats


def step_reachable(free: np.ndarray, h: np.ndarray, start_rc: Tuple[int, int], max_step_m: float) -> np.ndarray:
    """Free cells reachable from start by 4-neighbour moves whose height change is at most max_step_m."""
    H, W = free.shape
    out = np.zeros_like(free, dtype=bool)
    if not (0 <= start_rc[0] < H and 0 <= start_rc[1] < W) or not free[start_rc]:
        return out
    hh = np.where(np.isfinite(h), h, 0.0)
    stack = [start_rc]
    out[start_rc] = True
    lim = max_step_m + 1e-6
    while stack:
        r, c = stack.pop()
        base = hh[r, c]
        for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if 0 <= nr < H and 0 <= nc < W and free[nr, nc] and not out[nr, nc] and abs(hh[nr, nc] - base) <= lim:
                out[nr, nc] = True
                stack.append((nr, nc))
    return out


def _clear_cliffs(free: np.ndarray, h: np.ndarray, max_step_m: float, r: int) -> np.ndarray:
    hh = np.where(np.isfinite(h), h, 0.0)
    bad = np.zeros_like(free)
    for dr, dc in ((1, 0), (0, 1)):
        a = free[: free.shape[0] - dr, : free.shape[1] - dc]
        b = free[dr:, dc:]
        jump = a & b & (np.abs(hh[: free.shape[0] - dr, : free.shape[1] - dc] - hh[dr:, dc:]) > max_step_m + 1e-6)
        bad[: free.shape[0] - dr, : free.shape[1] - dc] |= jump
        bad[dr:, dc:] |= jump
    if not bad.any():
        return free
    grown = cv2.dilate(bad.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))) > 0
    return free & ~grown


def build_tiered_free_mask(world_xyz: np.ndarray, opacity: np.ndarray, bounds: Dict[str, float],
                           start_xz: Tuple[float, float], cfg: Dict[str, Any],
                           path_xz: Optional[np.ndarray] = None) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Same return as grid.build_free_mask; meta also holds 'floor_heights_m' (float32 array, NaN unknown)."""
    from pipeline import grid as navgrid
    s = settings(cfg)
    cell = float(cfg.get("cell_m", 0.05))
    radius = float(cfg.get("agent_radius_m", 0.25))
    min_op = float(cfg.get("min_opacity", 0.2))
    origin = (bounds["minX"] - radius, bounds["minZ"] - radius)
    width = int(np.ceil((bounds["maxX"] - bounds["minX"] + 2 * radius) / cell))
    height = int(np.ceil((bounds["maxZ"] - bounds["minZ"] + 2 * radius) / cell))

    band0 = float(cfg.get("height_band_m", [0.2, 1.7])[0])
    h, hstats = floor_heights(world_xyz, opacity, origin, width, height, cell, s, min_op)
    flat_cfg = {**cfg, "tiers": {**s, "enabled": False}}
    # Never worse than the flat map: a cell the flat map walks has nothing in the body band above y = 0, so its
    # floor is within band[0] of y = 0. Where the layer search found no floor there or an implausible one (a
    # plain floor drawn by a few big Gaussians gives no layer, so the lowest layer was a mattress or the
    # ceiling), the cell keeps the fitted floor y = 0 and stays walkable.
    row, col, ok = _cell_index(world_xyz, origin, width, height, cell)
    # Work from the y = 0 floor: only path samples standing on it steer the flat searches, and a start on a
    # raised row moves to the nearest of them (else the flat map lands on the back rows and calls them free).
    low_path = None
    start_in = (float(start_xz[0]), float(start_xz[1]))
    if path_xz is not None and len(path_xz) and float(cfg.get("start_switch_ratio", 0.5)) > 0:
        qr = np.floor((path_xz[:, 1] - origin[1]) / cell).astype(np.int64)
        qc = np.floor((path_xz[:, 0] - origin[0]) / cell).astype(np.int64)
        inb = (qr >= 0) & (qr < height) & (qc >= 0) & (qc < width)
        hp = np.full(len(path_xz), np.nan)
        hp[inb] = h[qr[inb], qc[inb]]
        low = np.isfinite(hp) & (np.abs(hp) <= band0)
        if low.any():
            low_path = np.asarray(path_xz)[low]
            r0, c0 = navgrid.to_cell(start_xz[0], start_xz[1], origin, cell)
            # anchor unless the start is known to be on the low floor (a raised row whose floor the layer
            # search missed has h = NaN and must move too, else the back rows win again)
            inside = 0 <= r0 < height and 0 <= c0 < width
            if inside and not (np.isfinite(h[r0, c0]) and abs(h[r0, c0]) <= band0):
                d = (low_path[:, 0] - start_xz[0]) ** 2 + (low_path[:, 1] - start_xz[1]) ** 2
                start_xz = (float(low_path[int(np.argmin(d)), 0]), float(low_path[int(np.argmin(d)), 1]))
    flat_free, fmeta = navgrid.build_free_mask(world_xyz, opacity, bounds, start_xz, flat_cfg, low_path)
    low_ok = np.isfinite(h) & (np.abs(h) <= band0)
    flat_kept = flat_free & ~low_ok
    h[flat_kept] = 0.0
    hz = np.where(np.isfinite(h), h, 0.0)
    shifted = world_xyz.copy()
    shifted[ok, 1] -= hz[row[ok], col[ok]]
    # the second flat search starts where the first one settled, so both pick the same area
    start2 = tuple(fmeta["grid_start_xz"]) if low_path is not None else start_xz
    free, meta = navgrid.build_free_mask(shifted, opacity, bounds, start2, flat_cfg, low_path)

    free = (free & np.isfinite(h)) | flat_free
    sr, sc = navgrid.to_cell(*meta["grid_start_xz"], origin, cell)
    if not (0 <= sr < height and 0 <= sc < width and free[sr, sc]) and free.any():
        rr, cc = np.nonzero(free)
        i = int(np.argmin((rr - sr) ** 2 + (cc - sc) ** 2))
        sr, sc = int(rr[i]), int(cc[i])
    free = step_reachable(free, h, (sr, sc), float(s["max_step_m"]))
    # Cliffs: where two free cells touch but differ by more than a step (stage edge seen from both sides,
    # a riser the walker could reach from above and below), keep an agent radius clear on both sides
    free = _clear_cliffs(free, h, float(s["max_step_m"]), max(1, int(round(radius / cell))))
    free = step_reachable(free, h, (sr, sc), float(s["max_step_m"]))

    meta["grid_free_m2"] = round(float(free.sum()) * cell * cell, 2)
    meta["grid_start_xz"] = [round(origin[0] + (sc + 0.5) * cell, 3), round(origin[1] + (sr + 0.5) * cell, 3)]
    meta["max_step_m"] = float(s["max_step_m"])
    meta["floor_heights_m"] = h
    meta.update(hstats)
    meta["tiers_flat_floor_cells"] = int(flat_kept.sum())
    meta["grid_tiers"] = True
    if (float(start_xz[0]), float(start_xz[1])) != start_in or fmeta.get("grid_start_moved"):
        meta["grid_start_moved"] = True
        meta["grid_start_xz_in"] = [round(start_in[0], 3), round(start_in[1], 3)]
    if path_xz is not None and len(path_xz):
        pr = np.floor((path_xz[:, 1] - origin[1]) / cell).astype(np.int64)
        pc = np.floor((path_xz[:, 0] - origin[0]) / cell).astype(np.int64)
        okp = (pr >= 0) & (pr < height) & (pc >= 0) & (pc < width)
        meta["grid_low_path_samples"] = int(low_path.shape[0]) if low_path is not None else 0  # 0 = rule A off
        meta["grid_path_free_pct"] = round(100.0 * float(free[pr[okp], pc[okp]].mean()) if okp.any() else 0.0, 1)
    return free, meta


def encode_heights(h: np.ndarray, s: Dict[str, Any]) -> Dict[str, Any]:
    dy = float(s["height_dy_m"])
    y0 = float(s["floor_min_m"]) - 0.5
    q = np.where(np.isfinite(h), np.clip(np.round((h - y0) / dy), 0, UNKNOWN_U16 - 1), UNKNOWN_U16).astype("<u2")
    return {"y0_m": round(y0, 4), "dy_m": dy, "b64": base64.b64encode(q.tobytes()).decode("ascii")}


def decode_heights(doc: Dict[str, Any], width: int, height: int) -> np.ndarray:
    q = np.frombuffer(base64.b64decode(doc["b64"]), dtype="<u2")[: width * height].reshape(height, width)
    return np.where(q == UNKNOWN_U16, np.nan, doc["y0_m"] + q.astype(np.float64) * doc["dy_m"]).astype(np.float32)


def write_heights_preview(path, h: np.ndarray, free: np.ndarray, px: int = 3) -> None:
    """Height map picture: blue (low) to red (high) on walkable cells, black elsewhere."""
    img = np.zeros(h.shape + (3,), dtype=np.uint8)
    if free.any():
        v = h[free]
        lo, hi = float(np.nanmin(v)), float(np.nanmax(v))
        norm = np.clip((np.nan_to_num(h, nan=lo) - lo) / max(hi - lo, 1e-6), 0, 1)
        col = cv2.applyColorMap((norm * 255).astype(np.uint8), cv2.COLORMAP_JET)
        img[free] = col[free]
    cv2.imwrite(str(path), cv2.resize(img, None, fx=px, fy=px, interpolation=cv2.INTER_NEAREST))
