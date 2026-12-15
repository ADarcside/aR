"""
Namma Space: pose geometry check "G3x" (NumPy only, seconds, never edits the model).

Gate G3 only checks registration and reprojection, which a folded reconstruction keeps perfect: in a hall
with identical seat rows the matcher pairs row N of one pass with row N of another, and the mapper
folds the hall (15 Dec: seating depth ~3 m, back-walkway pass at x = -13 m in a 9.72 m wide hall, at
front-floor height; G3 passed with 0.52 px). This module compares the camera path with the taped room
right after S03, before any training.

Checks (all in metres, horizontal = perpendicular to a pitch-proof up direction):
  path_span   camera path (principal axes, 2nd-98th percentile) vs the taped length x width
  tier_rise   camera height spread vs capture room_dims_m.tier_rise_m (only when given)
  points_span sparse-point extent vs the taped length / width (a model much smaller than the room)
  jumps       consecutive frames far apart in space but close in time
  pruned_block  cameras S03's prune_far_cameras dropped, when they form one long block

Scale: "marks" (tape pair triangulated in the COLMAP frame) > "prior" (camera height prior on the lowest cameras,
approximate) > "none". Only findings that use the marks scale can fail the gate; the rest only warn.
"""

from __future__ import annotations

import json
import re
import struct
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from pipeline import normalize as nz

DEFAULTS: Dict[str, Any] = {
    "gate": "off",               # off | warn | fail
    "try_aruco": False,          # look for printed ArUco markers when there is no marks_2d.json
    "span_tol_pct": 10.0,        # path may overshoot the taped room by this much (marks scale)
    "prior_span_tol_pct": 30.0,  # same with the approximate camera-height scale (warn only)
    "rise_min_frac": 0.6,        # measured camera height spread must be >= this x tier_rise_m
    "rise_extra_m": 2.0,         # ... and <= tier_rise_m + this
    "min_fill_frac": 0.7,        # sparse points must span >= this x the taped length / width
    "jump_m": 3.0,
    "jump_window_s": 5.0,
    "jump_window_frames": 2,     # used when frames.json has no times: neighbours in kept-frame order
    "prune_block_frames": 20,
    "low_camera_quantile": 0.3,  # cameras that stand on the lowest floor (prior scale)
    "prior_camera_height_m": 1.35,
}


def merged_config(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    out.update({k: v for k, v in (cfg or {}).items() if v is not None})
    return out


def gate_mode(cfg: Optional[Dict[str, Any]]) -> str:
    """off | warn | fail. YAML 1.1 reads a bare `off` as False."""
    v = (cfg or {}).get("gate", "off")
    if v is False or v is None:
        return "off"
    if v is True:
        return "fail"
    v = str(v).lower()
    return v if v in ("off", "warn", "fail") else "off"


# ---------------------------------------------------------------- times

def frame_times(frames_json: Optional[Dict[str, Any]], default_fps: float = 2.0) -> Dict[str, float]:
    """frame name -> video time in seconds, from frames.json (source_candidate cand_000123.jpg -> index / candidate_fps)."""
    if not frames_json:
        return {}
    fps = float((frames_json.get("metrics") or {}).get("candidate_fps") or frames_json.get("candidate_fps") or default_fps)
    out: Dict[str, float] = {}
    for rec in frames_json.get("frames", []):
        m = re.search(r"(\d+)", str(rec.get("source_candidate", "")))
        if m and rec.get("frame_id"):
            out[str(rec["frame_id"])] = int(m.group(1)) / fps
    return out


def frame_number(name: str) -> int:
    m = re.search(r"(\d+)", Path(name).stem)
    return int(m.group(1)) if m else 0


def fmt_time(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


# ---------------------------------------------------------------- scale

def scale_from_marks(marks: Dict[str, List[Dict[str, Any]]], capture: Dict[str, Any],
                     images: Dict[int, Dict[str, Any]], cameras: Dict[int, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Metres per COLMAP unit from the scale pair (and the check pair error), or None."""
    by_name = {img["name"]: img for img in images.values()}
    pts: Dict[str, np.ndarray] = {}
    for label, obs in (marks or {}).items():
        try:
            pts[label] = nz.triangulate_mark(obs, by_name, cameras)
        except (ValueError, KeyError):
            continue
    pairs = capture.get("scale_pairs", []) or []
    sp = next((p for p in pairs if p.get("role") == "scale" and p["a"] in pts and p["b"] in pts), None)
    if not sp:
        return None
    dist = float(np.linalg.norm(pts[sp["a"]] - pts[sp["b"]]))
    if dist < 1e-9:
        return None
    mpu = float(sp["distance_m"]) / dist
    out: Dict[str, Any] = {"source": "marks", "metres_per_unit": mpu, "marks": {k: v.tolist() for k, v in pts.items()}}
    cp = next((p for p in pairs if p.get("role") == "check" and p["a"] in pts and p["b"] in pts), None)
    if cp:
        measured = mpu * float(np.linalg.norm(pts[cp["a"]] - pts[cp["b"]]))
        out["check_error_pct"] = round(abs(measured - cp["distance_m"]) / cp["distance_m"] * 100, 2)
    return out


def scale_from_prior(centers: np.ndarray, points: np.ndarray, up: np.ndarray, cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Approximate metres per unit: the lowest cameras stand on the lowest floor (in a tiered hall the median camera
    is on the tiers). The floor is the strongest sparse-point layer under them; they are held at chest height.
    """
    h_c = centers @ up
    low = h_c <= np.quantile(h_c, float(cfg["low_camera_quantile"]))
    low_c = centers[low]
    e = nz.horizontal_basis(up)
    h_p = points @ up
    spread = float(np.percentile(h_p, 98) - np.percentile(h_p, 2))
    if spread < 1e-9 or len(low_c) < 5:
        return None
    on = nz.path_mask(points @ e.T, low_c @ e.T, 0.15 * spread)
    if on.sum() < 50:
        return None
    med_low = float(np.median(h_c[low]))
    lo = float(np.percentile(h_p[on], 0.5))
    hi = med_low - 0.25 * (med_low - lo)
    floor_h = nz.strongest_layer(h_p[on], lo, hi, 0.01 * max(med_low - lo, 1e-9), lowest_within=0.5)
    if floor_h is None or med_low - floor_h <= 1e-9:
        return None
    return {"source": "prior", "metres_per_unit": float(cfg["prior_camera_height_m"]) / (med_low - floor_h)}


# ---------------------------------------------------------------- the checks

def _principal_axes(xz: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    c = xz.mean(axis=0)
    _, _, vt = np.linalg.svd(xz - c, full_matrices=False)
    return c, vt


def longest_run(flags: Sequence[bool]) -> Tuple[int, int]:
    """(start, length) of the longest run of True."""
    best = (0, 0)
    start = None
    for i, f in enumerate(list(flags) + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            if i - start > best[1]:
                best = (start, i - start)
            start = None
    return best


def evaluate(images: Dict[int, Dict[str, Any]], cameras: Dict[int, Dict[str, Any]], points: np.ndarray,
             capture: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None,
             marks: Optional[Dict[str, List[Dict[str, Any]]]] = None, times: Optional[Dict[str, float]] = None,
             unpruned_names: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Runs every check. Returns the full result dict (verdicts under 'findings', cloud-checkable without a GPU)."""
    cfg = merged_config(cfg)
    times = times or {}
    names = [img["name"] for img in images.values()]
    centers, _, _ = nz.camera_centers_and_ups(images)
    up_info: Dict[str, Any] = {}
    up, up_dev = nz.up_from_camera_right(images, up_info)
    dims = (capture or {}).get("room_dims_m") or {}
    have_dims = all(k in dims for k in ("length", "width"))

    scale = scale_from_marks(marks or {}, capture or {}, images, cameras) if marks else None
    if scale is None and len(points) >= 100:
        scale = scale_from_prior(centers, points, up, cfg)
    if scale is None:
        scale = {"source": "none", "metres_per_unit": None}
    src = scale["source"]
    mpu = scale["metres_per_unit"]
    findings: List[Dict[str, Any]] = []

    def add(check: str, bad: bool, msg: str, uses_scale: bool = True, **detail: Any) -> None:
        if not bad:
            return
        level = "fail" if (uses_scale and src == "marks") else "warn"
        findings.append({"check": check, "level": level, "scale_source": src if uses_scale else "none", "message": msg, **detail})

    result: Dict[str, Any] = {
        "schema_version": 1,
        "scale_source": src,
        "metres_per_unit": None if mpu is None else round(mpu, 6),
        "registered_images": len(images),
        "up_vs_mean_cam_up_deg": round(up_dev, 2),
        "up_source": up_info.get("up_source"),
        "findings": findings,
        "measures": {},
    }
    if "check_error_pct" in scale:
        result["scale_check_error_pct"] = scale["check_error_pct"]

    if mpu is not None:
        e = nz.horizontal_basis(up)
        xz = (centers @ e.T) * mpu
        heights = (centers @ up) * mpu
        c0, vt = _principal_axes(xz)
        proj = (xz - c0) @ vt.T
        spans = np.percentile(proj, 98, axis=0) - np.percentile(proj, 2, axis=0)
        result["measures"]["path_span_m"] = {"long": round(float(spans[0]), 3), "short": round(float(spans[1]), 3)}
        result["measures"]["camera_height_p5_p95_m"] = [round(float(np.percentile(heights, 5)), 3),
                                                        round(float(np.percentile(heights, 95)), 3)]
        result["_plot"] = {"xz": xz, "axes": vt, "centre": c0}

        if have_dims and len(centers) >= 10:
            tol = float(cfg["span_tol_pct"] if src == "marks" else cfg["prior_span_tol_pct"])
            sp = nz.path_span_check(xz, dims, tol)
            result["measures"]["path_span_limit_m"] = sp["path_span_limit_m"]
            add("path_span", bool(sp["path_span_over"]),
                f"camera path spans {sp['path_span_m']['long']} x {sp['path_span_m']['short']} m, the taped room is "
                f"{max(dims['length'], dims['width'])} x {min(dims['length'], dims['width'])} m (limit {sp['path_span_limit_m']['long']} x "
                f"{sp['path_span_limit_m']['short']} m): the poses are folded (identical seat rows?). Try the far-match filter "
                f"(colmap.far_match_enabled, pipeline.tools.matchfilter) or film a linking pass.",
                over=sp["path_span_over"])

            if len(points) >= 100:
                pxz = (points @ e.T) * mpu
                pp = (pxz - c0) @ vt.T
                pspan = np.percentile(pp, 98, axis=0) - np.percentile(pp, 2, axis=0)
                long_side, short_side = max(dims["length"], dims["width"]), min(dims["length"], dims["width"])
                frac = float(cfg["min_fill_frac"])
                result["measures"]["points_span_m"] = {"long": round(float(pspan[0]), 3), "short": round(float(pspan[1]), 3)}
                add("points_span", bool(pspan[0] < frac * long_side or pspan[1] < frac * short_side),
                    f"sparse points span {pspan[0]:.1f} x {pspan[1]:.1f} m, far less than the taped {long_side} x {short_side} m "
                    f"(needs >= {frac:.0%}): part of the room is missing or collapsed", uses_scale=False)

        rise = float(dims.get("tier_rise_m") or 0.0)
        if rise > 0:
            spread = float(np.percentile(heights, 95) - np.percentile(heights, 5))
            result["measures"]["camera_height_spread_m"] = round(spread, 3)
            lo_lim, hi_lim = float(cfg["rise_min_frac"]) * rise, rise + float(cfg["rise_extra_m"])
            add("tier_rise", spread < lo_lim or spread > hi_lim,
                f"camera height spread is {spread:.2f} m, the taped tier rise is {rise:.2f} m (allowed {lo_lim:.2f}-{hi_lim:.2f} m): "
                f"the back rows are not above the front floor, which means the poses are folded")

        # jumps
        order = sorted(range(len(names)), key=lambda i: (times.get(names[i], float(frame_number(names[i]))), names[i]))
        have_times = all(n in times for n in names)
        worst: List[Dict[str, Any]] = []
        for a, b in zip(order[:-1], order[1:]):
            if have_times:
                dt = times[names[b]] - times[names[a]]
                close = dt <= float(cfg["jump_window_s"])
            else:
                close = abs(frame_number(names[b]) - frame_number(names[a])) <= int(cfg["jump_window_frames"])
            d = float(np.linalg.norm(centers[b] - centers[a])) * mpu
            if close and d > float(cfg["jump_m"]):
                worst.append({"from": names[a], "to": names[b], "metres": round(d, 2),
                              "video_time": fmt_time(times[names[a]]) if names[a] in times else None})
        worst.sort(key=lambda w: -w["metres"])
        result["measures"]["jumps"] = len(worst)
        add("jumps", bool(worst), f"{len(worst)} jumps of more than {cfg['jump_m']} m between frames taken within "
            f"{cfg['jump_window_s']} s; worst: " + ", ".join(f"{w['from']}->{w['to']} {w['metres']} m"
                                                              + (f" at {w['video_time']}" if w["video_time"] else "") for w in worst[:5]),
            uses_scale=False, worst=worst[:5])

    if unpruned_names:
        kept = set(names)
        ordered = sorted(unpruned_names)
        flags = [n not in kept for n in ordered]
        start, length = longest_run(flags)
        result["measures"]["pruned_cameras"] = int(sum(flags))
        result["measures"]["pruned_block_frames"] = int(length)
        add("pruned_block", length >= int(cfg["prune_block_frames"]),
            f"S03 dropped {sum(flags)} cameras, {length} of them in one block starting at {ordered[start] if length else '-'}: "
            f"a whole pass was placed outside the room", uses_scale=False)
    return result


def verdict(result: Dict[str, Any]) -> str:
    levels = {f["level"] for f in result["findings"]}
    return "fail" if "fail" in levels else ("warn" if "warn" in levels else "pass")


# ---------------------------------------------------------------- top view picture

def write_png(path: Path, img: np.ndarray) -> None:
    """Pure NumPy/zlib PNG writer, RGB uint8 (no OpenCV or PIL needed)."""
    h, w, _ = img.shape
    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def draw_top_view(result: Dict[str, Any], dims: Dict[str, Any], names: Sequence[str],
                  times: Dict[str, float], px: int = 900) -> Optional[np.ndarray]:
    """Camera path in metres (principal axes), coloured by video time, taped L x W box around the path centre."""
    plot = result.get("_plot")
    if not plot:
        return None
    proj = (plot["xz"] - plot["centre"]) @ plot["axes"].T
    half = [0.5 * max(dims.get("length", 0), dims.get("width", 0)), 0.5 * min(dims.get("length", 0), dims.get("width", 0))]
    ext = np.maximum(np.abs(proj).max(axis=0), half) * 1.1 + 0.5
    scale = (px - 40) / (2 * max(ext))
    h, w = int(2 * ext[1] * scale) + 40, int(2 * ext[0] * scale) + 40
    img = np.full((h, w, 3), 255, np.uint8)

    def to_px(p: np.ndarray) -> np.ndarray:
        return np.c_[(p[:, 0] + ext[0]) * scale + 20, (p[:, 1] + ext[1]) * scale + 20].astype(int)

    # taped box
    for (a, b) in [((-half[0], -half[1]), (half[0], -half[1])), ((half[0], -half[1]), (half[0], half[1])),
                   ((half[0], half[1]), (-half[0], half[1])), ((-half[0], half[1]), (-half[0], -half[1]))]:
        t = np.linspace(0, 1, 800)[:, None]
        q = to_px(np.asarray(a) * (1 - t) + np.asarray(b) * t)
        ok = (q[:, 0] >= 0) & (q[:, 0] < w) & (q[:, 1] >= 0) & (q[:, 1] < h)
        img[q[ok, 1], q[ok, 0]] = (0, 0, 0)
        if q[ok].size:
            img[np.clip(q[ok, 1] + 1, 0, h - 1), q[ok, 0]] = (0, 0, 0)
    # cameras by time (blue -> red); no times: by frame number
    key = np.array([times.get(n, float(frame_number(n))) for n in names])
    f = (key - key.min()) / max(np.ptp(key), 1e-9)
    col = np.c_[255 * f, 40 * np.ones_like(f), 255 * (1 - f)].astype(np.uint8)
    q = to_px(proj)
    for (x, y), c in zip(q, col):
        if 1 <= x < w - 1 and 1 <= y < h - 1:
            img[y - 1:y + 2, x - 1:x + 2] = c
    return img


# ---------------------------------------------------------------- files

def find_marks_file(run_dir: Path, model_dir: Optional[Path] = None) -> Optional[Path]:
    """marks_2d.json in the run dir, else next to the real colmap folder (variant dirs symlink `colmap`)."""
    cands = [run_dir / "marks_2d.json", (run_dir / "colmap").resolve().parent / "marks_2d.json"]
    if model_dir is not None:
        cands.append(Path(model_dir).resolve().parent.parent.parent / "marks_2d.json")
    return next((c for c in cands if c.is_file()), None)


def find_frames_json(run_dir: Path) -> Optional[Path]:
    cands = [run_dir / "frames.json", (run_dir / "colmap").resolve().parent / "frames.json"]
    return next((c for c in cands if c.is_file()), None)


def message_for(result: Dict[str, Any]) -> str:
    if not result["findings"]:
        return "no problems found"
    return "; ".join(f"[{f['level']}] {f['message']}" for f in result["findings"])
