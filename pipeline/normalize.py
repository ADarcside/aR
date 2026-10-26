"""
Namma Space: S06 normalization math (NumPy only).

Builds world_from_splat: right-handed, +Y up, metres, floor at y=0.
- Up direction comes from the COLMAP cameras (phone held upright), mapped into the
  splat frame with Nerfstudio's dataparser_transforms.json.
- Floor: RANSAC plane on Gaussians in the bottom height band, normal near up.
- Scale: tape pair (marks_2d.json triangulated with COLMAP poses), else a manual
  override, else a labelled camera-height prior (approximate).
- Yaw: dominant floor axis along +X. Origin: tape mark A on the floor if present,
  else the median camera position dropped onto the floor.
Per Hard Rule 8 the PLY is never rotated or scaled; cleanup only removes Gaussians.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np


# ---------------------------------------------------------------- COLMAP helpers

def qvec_to_rotmat(q: List[float]) -> np.ndarray:
    w, x, y, z = q
    return np.array(
        [
            [1 - 2 * y * y - 2 * z * z, 2 * x * y - 2 * w * z, 2 * x * z + 2 * w * y],
            [2 * x * y + 2 * w * z, 1 - 2 * x * x - 2 * z * z, 2 * y * z - 2 * w * x],
            [2 * x * z - 2 * w * y, 2 * y * z + 2 * w * x, 1 - 2 * x * x - 2 * y * y],
        ]
    )


def camera_centers_and_ups(images: Dict[int, Dict[str, Any]]) -> Tuple[np.ndarray, np.ndarray, List[str]]:
    """World-space camera centres and 'up' vectors (COLMAP/OpenCV: image y points down)."""
    centers, ups, names = [], [], []
    for img in images.values():
        r = qvec_to_rotmat(img["qvec"])
        t = np.asarray(img["tvec"], dtype=np.float64)
        centers.append(-r.T @ t)
        ups.append(-r[1, :])
        names.append(img["name"])
    return np.asarray(centers), np.asarray(ups), names


def undistort_simple_radial(u: float, v: float, params: List[float], model: str) -> Tuple[float, float]:
    """Returns normalized image coordinates for SIMPLE_PINHOLE / SIMPLE_RADIAL / PINHOLE."""
    if model == "PINHOLE":
        fx, fy, cx, cy = params[:4]
        return (u - cx) / fx, (v - cy) / fy
    f, cx, cy = params[:3]
    k = params[3] if model == "SIMPLE_RADIAL" and len(params) > 3 else 0.0
    xd, yd = (u - cx) / f, (v - cy) / f
    x, y = xd, yd
    for _ in range(10):
        r2 = x * x + y * y
        x, y = xd / (1 + k * r2), yd / (1 + k * r2)
    return x, y


def triangulate_mark(
    observations: List[Dict[str, Any]],
    images_by_name: Dict[str, Dict[str, Any]],
    cameras: Dict[int, Dict[str, Any]],
) -> np.ndarray:
    """Linear (DLT) triangulation of one tape mark clicked in >= 2 frames."""
    rows = []
    for obs in observations:
        img = images_by_name.get(obs["frame"])
        if img is None:
            raise ValueError(f"Frame '{obs['frame']}' is not registered in COLMAP")
        cam = cameras[img["camera_id"]]
        x, y = undistort_simple_radial(float(obs["u"]), float(obs["v"]), cam["params"], cam["model"])
        r = qvec_to_rotmat(img["qvec"])
        p = np.hstack([r, np.asarray(img["tvec"], dtype=np.float64).reshape(3, 1)])
        rows.append(x * p[2] - p[0])
        rows.append(y * p[2] - p[1])
    if len(rows) < 4:
        raise ValueError("Each tape mark needs clicks in at least 2 frames")
    _, _, vt = np.linalg.svd(np.asarray(rows))
    xh = vt[-1]
    return xh[:3] / xh[3]


# ---------------------------------------------------------------- frames

# Nerfstudio's colmap dataparser (assume_colmap_world_coordinate_convention=True) swaps
# y/z and negates the new z before its own transform; that swap is not stored in
# dataparser_transforms.json.
COLMAP_WORLD_FLIP = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]])


def dataparser_matrix(dp: Dict[str, Any], flip: bool = False) -> Tuple[np.ndarray, float]:
    """Nerfstudio dataparser_transforms.json -> (3x4 transform from COLMAP world, scale). splat = s * (T @ [p;1])."""
    t = np.asarray(dp["transform"], dtype=np.float64)
    if t.shape == (4, 4):
        t = t[:3]
    if flip:
        t = np.hstack([t[:, :3] @ COLMAP_WORLD_FLIP, t[:, 3:]])
    return t, float(dp.get("scale", 1.0))


def colmap_to_splat_points(p: np.ndarray, t: np.ndarray, s: float) -> np.ndarray:
    return s * (p @ t[:, :3].T + t[:, 3])


def colmap_to_splat_dirs(d: np.ndarray, t: np.ndarray) -> np.ndarray:
    out = d @ t[:, :3].T
    return out / np.linalg.norm(out, axis=-1, keepdims=True)


def frame_mismatch(mapped_sparse: np.ndarray, splat_xyz: np.ndarray, n_sparse: int = 1500, n_splat: int = 40000) -> float:
    """
    Median nearest-splat distance of the mapped COLMAP points, relative to the splat extent.
    Splatfacto starts from the SfM points, so the right mapping puts most of them on a Gaussian.
    """
    rng = np.random.default_rng(0)
    a = mapped_sparse[rng.choice(len(mapped_sparse), min(n_sparse, len(mapped_sparse)), replace=False)]
    b = splat_xyz[rng.choice(len(splat_xyz), min(n_splat, len(splat_xyz)), replace=False)]
    best = np.full(len(a), np.inf)
    for i in range(0, len(b), 4000):
        chunk = b[i:i + 4000]
        d2 = ((a[:, None, :] - chunk[None, :, :]) ** 2).sum(axis=2)
        best = np.minimum(best, d2.min(axis=1))
    extent = np.linalg.norm(np.percentile(splat_xyz, 95, axis=0) - np.percentile(splat_xyz, 5, axis=0))
    return float(np.median(np.sqrt(best)) / max(extent, 1e-9))


def choose_colmap_frame(dp: Dict[str, Any], sparse_xyz: np.ndarray, splat_xyz: np.ndarray) -> Tuple[np.ndarray, float, str, Dict[str, float]]:
    """
    Picks the COLMAP->splat mapping that matches the trained splat: Nerfstudio's dataparser
    transform with or without the COLMAP world flip, or (if an exporter undid the dataparser
    transform) the flip alone or the raw COLMAP frame.
    """
    ident = {"transform": np.eye(4)[:3].tolist(), "scale": 1.0}
    candidates = {
        "dataparser+flip": dataparser_matrix(dp, True),
        "dataparser": dataparser_matrix(dp, False),
        "flip_only": dataparser_matrix(ident, True),
        "colmap_raw": dataparser_matrix(ident, False),
    }
    # Drop candidates that are the same mapping (e.g. an identity dataparser transform)
    unique: Dict[str, Tuple[np.ndarray, float]] = {}
    for k, (t, s) in candidates.items():
        if not any(np.allclose(t, t2) and np.isclose(s, s2) for t2, s2 in unique.values()):
            unique[k] = (t, s)
    candidates = unique
    errs = {k: frame_mismatch(colmap_to_splat_points(sparse_xyz, t, s), splat_xyz) for k, (t, s) in candidates.items()}
    name = min(errs, key=errs.get)
    t, s = candidates[name]
    return t, s, name, errs


# ---------------------------------------------------------------- floor

def fit_plane_svd(pts: np.ndarray) -> Tuple[np.ndarray, float]:
    c = pts.mean(axis=0)
    _, _, vt = np.linalg.svd(pts - c, full_matrices=False)
    n = vt[-1]
    return n, -float(n @ c)


def ransac_floor(
    points: np.ndarray,
    up: np.ndarray,
    band_fraction: float,
    max_tilt_deg: float = 25.0,
    iterations: int = 600,
    seed: int = 0,
    thresh: Optional[float] = None,
) -> Dict[str, Any]:
    """
    RANSAC floor plane among points in the bottom band along `up`.
    Returns normal (pointing along up), offset d (n.p + d = 0), inlier mask over `points`.
    """
    up = up / np.linalg.norm(up)
    h = points @ up
    lo_rob, hi_rob = float(np.percentile(h, 2)), float(np.percentile(h, 90))
    extent = max((hi_rob - lo_rob) / 0.88, 1e-9)
    lo = lo_rob
    band = (h >= lo - 0.05 * extent) & (h <= lo + band_fraction * extent)
    cand = points[band]
    if len(cand) < 50:
        raise ValueError(f"Too few floor candidates ({len(cand)}) in the bottom band")
    if thresh is None:
        thresh = 0.01 * extent
    cos_max = np.cos(np.radians(max_tilt_deg))
    rng = np.random.default_rng(seed)

    best_count, best = -1, None
    for _ in range(iterations):
        s = cand[rng.choice(len(cand), 3, replace=False)]
        n = np.cross(s[1] - s[0], s[2] - s[0])
        norm = np.linalg.norm(n)
        if norm < 1e-12:
            continue
        n /= norm
        if abs(n @ up) < cos_max:
            continue
        d = -n @ s[0]
        count = int(np.count_nonzero(np.abs(cand @ n + d) < thresh))
        if count > best_count:
            best_count, best = count, (n, d)
    if best is None:
        raise ValueError("RANSAC found no plane close to the up direction")

    n, d = best
    inl = np.abs(cand @ n + d) < thresh
    n, d = fit_plane_svd(cand[inl])
    if n @ up < 0:
        n, d = -n, -d
    inl = np.abs(cand @ n + d) < thresh
    resid = cand[inl] @ n + d
    return {
        "normal": n,
        "d": float(d),
        "inliers": cand[inl],
        "rms": float(np.sqrt(np.mean(resid ** 2))),
        "band_count": int(len(cand)),
        "inlier_count": int(inl.sum()),
        "threshold": float(thresh),
    }


def rotation_to_y_up(n: np.ndarray, floor_pts: np.ndarray) -> np.ndarray:
    """Rotation R (rows = world X, Y, Z axes in splat frame) with n -> +Y and the dominant floor axis -> +X."""
    y = n / np.linalg.norm(n)
    proj = floor_pts - floor_pts.mean(axis=0)
    proj = proj - np.outer(proj @ y, y)
    _, _, vt = np.linalg.svd(proj, full_matrices=False)
    x = vt[0] - (vt[0] @ y) * y
    x /= np.linalg.norm(x)
    z = np.cross(x, y)
    return np.vstack([x, y, z])


def build_world_from_splat(r: np.ndarray, scale: float, origin: np.ndarray) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = scale * r
    m[:3, 3] = -scale * (r @ origin)
    return m


def to_column_major(m: np.ndarray) -> List[float]:
    return [float(v) for v in m.T.reshape(-1)]


def apply(m: np.ndarray, p: np.ndarray) -> np.ndarray:
    return p @ m[:3, :3].T + m[:3, 3]


# ---------------------------------------------------------------- cleanup

def sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def cleanup_mask(
    data: np.ndarray,
    names: List[str],
    world_xyz: np.ndarray,
    min_opacity: float,
    scale_outlier_multiple: float,
    room_box_pad_m: float,
    room_box: Optional[Dict[str, float]] = None,
    room_height_m: Optional[float] = None,
) -> Tuple[np.ndarray, Dict[str, int]]:
    """Keep mask: opacity, scale outliers, and outside the room box + pad (world metres)."""
    idx = {n: i for i, n in enumerate(names)}
    opacity = sigmoid(data[:, idx["opacity"]])
    max_scale = np.exp(data[:, [idx["scale_0"], idx["scale_1"], idx["scale_2"]]]).max(axis=1)

    keep_op = opacity >= min_opacity
    keep_sc = max_scale <= scale_outlier_multiple * np.median(max_scale)

    if room_box is None:
        lo = np.percentile(world_xyz[keep_op], 0.5, axis=0)
        hi = np.percentile(world_xyz[keep_op], 99.5, axis=0)
        room_box = {"min": lo.tolist(), "max": hi.tolist()}
    lo = np.asarray(room_box["min"], dtype=np.float64) - room_box_pad_m
    hi = np.asarray(room_box["max"], dtype=np.float64) + room_box_pad_m
    # Nothing real sits under the floor: keep only a thin band below y=0
    lo[1] = -0.1
    if room_height_m:
        hi[1] = min(hi[1], room_height_m + room_box_pad_m)
    keep_box = np.all((world_xyz >= lo) & (world_xyz <= hi), axis=1)

    keep = keep_op & keep_sc & keep_box
    stats = {
        "removed_low_opacity": int((~keep_op).sum()),
        "removed_scale_outlier": int((keep_op & ~keep_sc).sum()),
        "removed_outside_box": int((keep_op & keep_sc & ~keep_box).sum()),
        "kept": int(keep.sum()),
        "room_box_min": [round(float(v), 3) for v in lo],
        "room_box_max": [round(float(v), 3) for v in hi],
    }
    return keep, stats
