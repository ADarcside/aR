"""
Drone step 2: stretch study (plan B5). Measures signs of a stretched or smeared model; never repairs anything.

Signs per room axis (the axis a fitted wall/floor/ceiling plane is perpendicular to):
  thickness_m   spread of opaque Gaussian centres around the plane (a clean wall is a thin layer; 15-30 cm is bad)
  ghost         a second big parallel plane within ghost_gap_m of the first (doubled wall)
  elongated     share of Gaussians that are long and thin, and whose long axis points along this room axis
A stop sign, like room_dims_gate, and the only one when no tape or markers were used. Report only.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

import numpy as np

DEFAULTS: Dict[str, Any] = {
    "band_m": 0.40,            # Gaussians within this of a plane count towards its thickness
    "thick_warn_m": 0.12,
    "thick_fail_m": 0.20,
    "ghost_gap_m": 0.60,
    "ghost_min_share": 0.25,   # second plane needs at least this share of the first plane's inliers
    "needle_ratio": 6.0,       # largest scale / median scale of the Gaussian
}


def quat_long_axis(quat_wxyz: np.ndarray, scales: np.ndarray) -> np.ndarray:
    """World direction (N,3) of each Gaussian's largest axis."""
    q = quat_wxyz / np.maximum(np.linalg.norm(quat_wxyz, axis=1, keepdims=True), 1e-12)
    w, x, y, z = q.T
    R = np.stack([
        np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], 1),
        np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], 1),
        np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], 1),
    ], 1)  # (N,3,3) columns = local axes
    k = np.argmax(scales, axis=1)
    return R[np.arange(len(k)), :, k]


def stretch_score(xyz: np.ndarray, opacity: np.ndarray, planes: Sequence[Dict[str, Any]],
                  quats: Optional[np.ndarray] = None, scales: Optional[np.ndarray] = None,
                  cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    c = dict(DEFAULTS); c.update(cfg or {})
    op = opacity > 0.5
    rows = []
    for i, pl in enumerate(planes):
        n = np.asarray(pl["n"], float)
        dist = xyz @ n + pl["d"]
        band = op & (np.abs(dist) < c["band_m"])
        if band.sum() < 50:
            continue
        d = dist[band]
        # thickness = sigma of the main layer from its half-maximum width (other walls crossing the band add a flat floor)
        fine, fe = np.histogram(d, bins=np.arange(-c["band_m"], c["band_m"] + 0.005, 0.01))
        sm = np.convolve(fine, np.ones(3) / 3, mode="same")
        top = int(np.argmax(sm))
        base = float(np.median(sm))
        half = base + 0.5 * (sm[top] - base)
        lo_i = top
        while lo_i > 0 and sm[lo_i - 1] >= half:
            lo_i -= 1
        hi_i = top
        while hi_i < len(sm) - 1 and sm[hi_i + 1] >= half:
            hi_i += 1
        thick = float((hi_i - lo_i + 1) * 0.01 / 2.355)
        ghost = False
        # ghost: a second dense layer on the same side within the gap
        hist, edges = np.histogram(d, bins=np.arange(-c["band_m"], c["band_m"] + 0.02, 0.02))
        pk = int(np.argmax(hist))
        for j in range(len(hist)):
            gap = abs(edges[j] - edges[pk])
            if 0.1 < gap <= c["ghost_gap_m"] and hist[j] >= c["ghost_min_share"] * hist[pk] \
                    and hist[j] >= hist[max(j - 1, 0)] and hist[j] >= hist[min(j + 1, len(hist) - 1)]:
                ghost = True
        row = {"plane": i, "name": pl.get("name"), "normal": np.round(n, 3).tolist(), "gaussians": int(band.sum()),
               "thickness_m": round(thick, 3), "ghost": ghost}
        if quats is not None and scales is not None:
            sc = scales[band]
            needle = sc.max(1) / np.maximum(np.median(sc, 1), 1e-9) >= c["needle_ratio"]
            if needle.any():
                ax = quat_long_axis(quats[band][needle], sc[needle])
                row["needles_along_normal"] = round(float(np.mean(np.abs(ax @ n) > 0.8)), 3)
                row["needle_share"] = round(float(needle.mean()), 3)
        row["verdict"] = ("fail" if thick >= c["thick_fail_m"] else "warn" if thick >= c["thick_warn_m"] or ghost else "ok")
        rows.append(row)
    worst = max((r["thickness_m"] for r in rows), default=0.0)
    verdict = "fail" if any(r["verdict"] == "fail" for r in rows) else "warn" if any(r["verdict"] == "warn" for r in rows) else "ok"
    return {"planes": rows, "worst_thickness_m": worst, "verdict": verdict if rows else "unknown",
            "note": "report only: a stretched model cannot be repaired by removing Gaussians"}
