"""
Straighten ladder (plan v2, part B), run inside S03 right after COLMAP, before training:

  B1  retry S03 once with the exhaustive matcher            (slow, adds no assumptions)
  B2  per-direction rescale of the sparse model to the tape (even stretch only; refused when not evenly off)
  B3  grid-guided pose re-solve: NOT BUILT (needs pyceres bundle adjustment; see `resolve` in the report)
  B4  still failing: the report names the direction and the amount; the gate stops the run or warns

The grid is a reference. B2 moves cameras and points by one straight-line transform; it edits nothing in a model.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from pipeline import normalize as nz
from pipeline.drone import roomgrid as rg
from pipeline.stages.s03_poses import parse_cameras_txt, parse_images_txt, parse_points3D_txt

DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "retry": True,
    "rescale": True,
    "resolve": False,           # B3, not built
    "gate": "fail",             # fail | warn
    "max_axis_ratio": 1.5,      # refuse when one direction needs more than this correction against the median
    "max_spread_ratio": 2.0,    # ... or the largest and smallest direction scales differ by more than this
    "rescale_mode": "splats",   # splats: write grid_rescale.json, applied to the trained splats (poses stay consistent with the photos)
                                # sparse: rewrite the sparse model before training (only accepted if reprojection stays good)
    "retry_timeout_s": 43200,   # COLMAP timeout for the exhaustive retry (12 h; the normal S03 timeout is too short for it)
    "max_reproj_increase": 1.5, # sparse mode: refuse a rescale that makes mean reprojection error this many times worse
    "open_sides": [],
}


def merged(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    out.update(cfg or {})
    return out


def load_model(model_dir: Path) -> Tuple[Dict, Dict, np.ndarray]:
    cams = parse_cameras_txt(model_dir / "cameras.txt")
    imgs = parse_images_txt(model_dir / "images.txt")
    pts = parse_points3D_txt(model_dir / "points3D.txt")
    arr = np.asarray([p["xyz"] for p in pts.values()], float).reshape(-1, 3)
    return cams, imgs, arr


def check_model(model_dir: Path, dims: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    _, imgs, pts = load_model(model_dir)
    grid = rg.build_room_grid(imgs, pts, dims, cfg.get("open_sides", ()), cfg)
    return {"grid": grid, "check": rg.stretch_check(grid, cfg)}


def _axes_ambiguous(grid: Dict[str, Any], cfg: Dict[str, Any]) -> bool:
    """The grid calls the model's longer horizontal span 'length'. If the model is stretched along the width enough,
    that guess is wrong. Ambiguous when the swapped reading is also a correction the ladder would accept."""
    sp, tp = grid["spans_model"], grid["taped_m"]
    if not (sp.get("length") and sp.get("width") and sp.get("height")):
        return False
    alt = [tp["length"] / sp["width"], tp["width"] / sp["length"], tp["height"] / sp["height"]]
    k = float(np.median(alt))
    r = [a / k for a in alt]
    lim = cfg["max_axis_ratio"]
    return max(r) <= lim and min(r) >= 1 / lim and max(r) / min(r) <= cfg["max_spread_ratio"]


def rescale_plan(grid: Dict[str, Any], check: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Model -> metric affine (3x3 M and offset) or a refusal. Needs all 3 directions trusted."""
    s = grid["scale_m_per_unit"]
    if not all(s.get(k) for k in rg.DIRECTIONS):
        return {"ok": False, "why": "needs length, width and height all taped and trusted (an open side leaves one unknown)"}
    if _axes_ambiguous(grid, cfg):
        return {"ok": False, "why": "length and width could be swapped (the model's long side may be the taped width): "
                                    "a per-direction rescale could stretch the wrong way; refilm or check by eye"}
    if not check.get("even", False):
        return {"ok": False, "why": "stretch is uneven (a wall's position moves along the room): a straight rescale cannot fix it; needs B3"}
    k = check["median_scale"]
    ratios = [s[d] / k for d in rg.DIRECTIONS]
    if max(ratios) > cfg["max_axis_ratio"] or min(ratios) < 1 / cfg["max_axis_ratio"] or max(ratios) / min(ratios) > cfg["max_spread_ratio"]:
        return {"ok": False, "why": f"direction corrections {np.round(ratios, 2).tolist()} beyond the allowed range: broken capture, refilm"}
    ax = grid["axes"]
    diag = np.zeros(3)
    diag[ax["length"]] = s["length"]
    diag[ax["width"]] = s["width"]
    diag[1] = s["height"]
    M = np.diag(diag) @ np.asarray(grid["rotation"], float)       # metric = M @ (p - origin)
    # pure stretch in the COLMAP frame (no rotation, so SH colours stay valid): L = R^T diag(s/k) R, fixed at the origin
    R = np.asarray(grid["rotation"], float)
    D = np.zeros(3)
    D[ax["length"]], D[ax["width"]], D[1] = s["length"] / k, s["width"] / k, s["height"] / k
    L = R.T @ np.diag(D) @ R
    o = np.asarray(grid["origin"], float)
    return {"ok": True, "M": M.tolist(), "origin": grid["origin"], "ratios": dict(zip(rg.DIRECTIONS, np.round(ratios, 3).tolist())),
            "stretch_matrix": L.tolist(), "stretch_offset": (-L @ o).tolist(), "units": "colmap frame, relative (median scale = 1)"}


def apply_stretch_to_gaussians(data: np.ndarray, names: Sequence[str], L: np.ndarray, b: np.ndarray) -> np.ndarray:
    """
    Straight-line stretch p' = L p + b of a splat-frame Gaussian array (x,y,z, log scale_0..2, wxyz rot_0..3).
    Covariance becomes L S L^T, refitted to a rotation and scales. Opacity and colours are untouched. Returns a copy.
    (L, b must already be in the splat frame: see to_splat_frame.)
    """
    ix = {k: i for i, k in enumerate(names)}
    out = np.array(data, dtype=np.float64, copy=True)
    pc = [ix["x"], ix["y"], ix["z"]]
    sc = [ix[f"scale_{i}"] for i in range(3)]
    rc = [ix[f"rot_{i}"] for i in range(4)]
    out[:, pc] = out[:, pc] @ L.T + b
    q = out[:, rc]
    q = q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)
    w, x, y, z = q.T
    Rm = np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], 1),
                   np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], 1),
                   np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], 1)], 1)
    sig = np.exp(out[:, sc])
    A = L[None] @ (Rm * sig[:, None, :])          # L R S: A A^T = L (R S S R^T) L^T
    u, sv, _ = np.linalg.svd(A)                   # A A^T = U diag(sv^2) U^T
    det = np.linalg.det(u)
    u[:, :, 2] *= det[:, None]                    # proper rotation
    out[:, sc] = np.log(np.maximum(sv, 1e-12))
    qq = np.stack([_rot_to_q(u[i]) for i in range(len(u))]) if len(u) < 50 else _rots_to_q(u)
    out[:, rc] = qq
    return out.astype(np.float32)


def _rots_to_q(R: np.ndarray) -> np.ndarray:
    """Vectorised rotation matrices -> wxyz quaternions."""
    m00, m11, m22 = R[:, 0, 0], R[:, 1, 1], R[:, 2, 2]
    q = np.zeros((len(R), 4))
    w = np.sqrt(np.maximum(1 + m00 + m11 + m22, 0)) / 2
    x = np.sqrt(np.maximum(1 + m00 - m11 - m22, 0)) / 2
    y = np.sqrt(np.maximum(1 - m00 + m11 - m22, 0)) / 2
    z = np.sqrt(np.maximum(1 - m00 - m11 + m22, 0)) / 2
    x = np.copysign(x, R[:, 2, 1] - R[:, 1, 2])
    y = np.copysign(y, R[:, 0, 2] - R[:, 2, 0])
    z = np.copysign(z, R[:, 1, 0] - R[:, 0, 1])
    q[:] = np.stack([w, x, y, z], 1)
    return q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)


def to_splat_frame(L: np.ndarray, b: np.ndarray, splat_from_colmap: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Conjugates a COLMAP-frame stretch with the 4x4 similarity COLMAP->splat frame (same one S06 records)."""
    A = np.asarray(splat_from_colmap, float)
    Ai = np.linalg.inv(A)
    full = np.eye(4); full[:3, :3] = L; full[:3, 3] = b
    out = A @ full @ Ai
    return out[:3, :3], out[:3, 3]


def _rot_to_q(R: np.ndarray) -> List[float]:
    t = np.trace(R)
    if t > 0:
        s = np.sqrt(t + 1) * 2
        q = [s / 4, (R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s]
    else:
        i = int(np.argmax(np.diag(R)))
        j, k = (i + 1) % 3, (i + 2) % 3
        s = np.sqrt(1 + R[i, i] - R[j, j] - R[k, k]) * 2
        v = [0.0] * 4
        v[0] = (R[k, j] - R[j, k]) / s
        v[1 + i] = s / 4
        v[1 + j] = (R[j, i] + R[i, j]) / s
        v[1 + k] = (R[k, i] + R[i, k]) / s
        q = v
    q = np.asarray(q)
    q /= np.linalg.norm(q)
    return [float(x) for x in (q if q[0] >= 0 else -q)]


def new_pose(qvec, tvec, M: np.ndarray, origin: np.ndarray):
    R = nz.qvec_to_rotmat(qvec)
    c = -R.T @ np.asarray(tvec, float)
    c2 = M @ (c - origin)
    A = M @ R.T                                  # camera axes as world directions, under the new metric
    u, _, vt = np.linalg.svd(A)
    Rt = u @ vt                                   # nearest rotation (R^T of the new pose)
    if np.linalg.det(Rt) < 0:
        Rt = u @ np.diag([1, 1, -1]) @ vt
    R2 = Rt.T
    return R2, -R2 @ c2


def reproj_error(cams, imgs, pts_by_id: Dict[int, np.ndarray], poses: Dict[int, Tuple[np.ndarray, np.ndarray]]) -> float:
    """Mean pixel error of the tracks, pinhole + first radial term (matches COLMAP SIMPLE_RADIAL)."""
    errs: List[float] = []
    for iid, img in imgs.items():
        cam = cams[img["camera_id"]]
        p = cam["params"]
        f, cx, cy = p[0], p[1], p[2]
        k1 = p[3] if len(p) > 3 and cam["model"] == "SIMPLE_RADIAL" else 0.0
        R, t = poses[iid]
        for (u, v, pid) in img["points2D"][::5]:
            if pid < 0 or pid not in pts_by_id:
                continue
            pc = R @ pts_by_id[pid] + t
            if pc[2] <= 1e-6:
                continue
            x, y = pc[0] / pc[2], pc[1] / pc[2]
            r2 = x * x + y * y
            e = np.hypot(f * x * (1 + k1 * r2) + cx - u, f * y * (1 + k1 * r2) + cy - v)
            errs.append(float(e))
    return float(np.mean(errs)) if errs else float("nan")


def apply_rescale(src: Path, dst: Path, plan: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Writes the rescaled text model to dst (cameras unchanged). Refuses when reprojection gets much worse."""
    M, origin = np.asarray(plan["M"], float), np.asarray(plan["origin"], float)
    cams = parse_cameras_txt(src / "cameras.txt")
    imgs = parse_images_txt(src / "images.txt")
    pts = parse_points3D_txt(src / "points3D.txt")
    ids = list(pts)
    xyz = {i: np.asarray(pts[i]["xyz"], float) for i in ids}
    xyz2 = {i: M @ (xyz[i] - origin) for i in ids}
    old = {iid: (nz.qvec_to_rotmat(im["qvec"]), np.asarray(im["tvec"], float)) for iid, im in imgs.items()}
    new = {iid: new_pose(im["qvec"], im["tvec"], M, origin) for iid, im in imgs.items()}
    before = reproj_error(cams, imgs, xyz, old)
    after = reproj_error(cams, imgs, xyz2, new)
    rep = {"reproj_before_px": round(before, 3), "reproj_after_px": round(after, 3), "ratios": plan.get("ratios")}
    if not np.isfinite(after) or after > max(before, 0.5) * cfg["max_reproj_increase"]:
        rep.update(applied=False, why="rescale makes the reprojection error much worse: refused")
        return rep
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy(src / "cameras.txt", dst / "cameras.txt")
    lines = (src / "images.txt").read_text().split("\n")
    out, body = [], [ln for ln in lines]
    pair, i = 0, 0
    while i < len(body):
        ln = body[i]
        if ln.startswith("#"):
            out.append(ln); i += 1; continue
        parts = ln.split()
        if len(parts) >= 10 and int(parts[0]) in new:
            R2, t2 = new[int(parts[0])]
            q = _rot_to_q(R2)
            parts[1:8] = [f"{v:.12g}" for v in (*q, *t2)]
            out.append(" ".join(parts))
            out.append(body[i + 1] if i + 1 < len(body) else "")
            i += 2
        else:
            out.append(ln); i += 1
    (dst / "images.txt").write_text("\n".join(out))
    pl = []
    for ln in (src / "points3D.txt").read_text().split("\n"):
        if ln and not ln.startswith("#"):
            q = ln.split()
            q[1:4] = [f"{v:.9g}" for v in xyz2[int(q[0])]]
            ln = " ".join(q)
        pl.append(ln)
    (dst / "points3D.txt").write_text("\n".join(pl))
    rep.update(applied=True)
    return rep


def run_ladder(model_dir: Path, dims: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None,
               rerun: Optional[Callable[[], Path]] = None, log=print,
               restore: Optional[Callable[[], None]] = None, out_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Returns the report; its 'model_dir' is the model to use and 'final' is pass | fail | unknown."""
    cfg = merged(cfg)
    steps: List[Dict[str, Any]] = []
    cur = Path(model_dir)
    res = check_model(cur, dims, cfg)
    steps.append({"step": "check", **res["check"]})
    log(f"[grid] stretch check: {res['check']['verdict']} {res['check'].get('error_pct', '')}")
    if res["check"]["verdict"] == "fail" and cfg["retry"] and rerun is not None:
        first = res
        try:
            new_dir = Path(rerun())
            res2 = check_model(new_dir, dims, cfg)
        except (RuntimeError, ValueError, IndexError, OSError) as e:
            res2, new_dir = None, None
            steps.append({"step": "B1 retry exhaustive", "applied": False, "why": f"retry failed: {e}"})
            log(f"[grid] exhaustive retry failed ({e}); keeping the first model")
        if res2 is not None:
            worse = max(res2["check"].get("error_pct", {}).values(), default=1e9) > \
                max(first["check"].get("error_pct", {}).values(), default=1e9)
            steps.append({"step": "B1 retry exhaustive", "kept": "first" if worse else "retry", **res2["check"]})
            log(f"[grid] after exhaustive retry: {res2['check']['verdict']} {res2['check'].get('error_pct', '')}")
            if worse:
                if restore is not None:
                    restore()
            else:
                cur, res = new_dir, res2
        elif restore is not None:
            restore()
    if res["check"]["verdict"] == "fail" and cfg["rescale"]:
        plan = rescale_plan(res["grid"], res["check"], cfg)
        if plan["ok"] and cfg["rescale_mode"] == "splats":
            path = Path(out_dir or cur.parent) / "grid_rescale.json"
            path.write_text(json.dumps({k: plan[k] for k in ("stretch_matrix", "stretch_offset", "ratios", "units")}, indent=1))
            steps.append({"step": "B2 per-direction rescale", "applied": "after training (splats)", "file": str(path),
                          "ratios": plan["ratios"], "predicted_error_pct": 0.0})
            # Applied by S06 (straighten.apply_pending: stretches raw.ply and the sparse model once). The verdict stays
            # distinct from "pass" so reports show the model needed a rescale; the S03 gate lets it through.
            res["check"] = {**res["check"], "verdict": "rescale_pending", "rescale_pending": True}
            log("[grid] rescale planned; S06 applies it to the trained splats: " + str(plan["ratios"]))
        elif plan["ok"]:
            backup = cur.parent / (cur.name + "_before_rescale")
            if backup.exists():
                shutil.rmtree(backup)
            tmp = cur.parent / (cur.name + "_rescaled")
            rep = apply_rescale(cur, tmp, plan, cfg)
            steps.append({"step": "B2 per-direction rescale", **rep})
            if rep["applied"]:
                cur.rename(backup)
                tmp.rename(cur)
                res = check_model(cur, dims, cfg)
                steps.append({"step": "recheck after B2", **res["check"]})
                log(f"[grid] after rescale: {res['check']['verdict']} {res['check'].get('error_pct', '')}")
            else:
                shutil.rmtree(tmp, ignore_errors=True)
        else:
            steps.append({"step": "B2 per-direction rescale", "applied": False, "why": plan["why"]})
    if res["check"]["verdict"] == "fail" and cfg["resolve"]:
        steps.append({"step": "B3 grid-guided re-solve", "applied": False, "why": "not built (needs pyceres)"})
    return {"final": res["check"]["verdict"], "model_dir": str(cur), "grid": res["grid"], "check": res["check"], "steps": steps}


def apply_pending(run_dir: Path, ply_path: Path, dp_path: Path, log=print) -> Optional[Dict[str, Any]]:
    """
    S06 entry: if S03 left grid_rescale.json, stretch the exported splat AND the sparse model by it (same straight-line
    stretch, p' = L (p - origin)), so S06 sees one consistent, now evenly scaled room. Originals are kept
    (raw_prerescale.ply, colmap/sparse/0_before_rescale). Runs once; grid_rescale_applied.json marks it.
    """
    from pipeline.stages.s05_export import read_ply_gaussians_numpy
    from pipeline import floaters as fl

    run_dir = Path(run_dir)
    plan_path, done_path = run_dir / "grid_rescale.json", run_dir / "grid_rescale_applied.json"
    if not plan_path.is_file() or done_path.is_file():
        return None
    plan = json.loads(plan_path.read_text())
    L = np.asarray(plan["stretch_matrix"], float)
    b = np.asarray(plan["stretch_offset"], float)
    sparse = run_dir / "colmap" / "sparse" / "0"
    pts = parse_points3D_txt(sparse / "points3D.txt")
    sparse_xyz = np.asarray([p["xyz"] for p in pts.values()], float).reshape(-1, 3)
    ply = read_ply_gaussians_numpy(ply_path)
    data, names = ply["data"], ply["property_names"]
    ix = {k: i for i, k in enumerate(names)}
    xyz = data[:, [ix["x"], ix["y"], ix["z"]]].astype(np.float64)
    op = 1 / (1 + np.exp(-data[:, ix["opacity"]].astype(np.float64)))
    t_dp, s_dp, frame, errs = nz.choose_colmap_frame(json.loads(Path(dp_path).read_text()), sparse_xyz, xyz[op >= 0.5])
    A = np.eye(4)
    A[:3, :] = s_dp * np.asarray(t_dp, float)
    Ls, bs = to_splat_frame(L, b, A)
    new = apply_stretch_to_gaussians(data, names, Ls, bs)
    backup = run_dir / "raw_prerescale.ply"
    if not backup.exists():
        shutil.copy2(ply_path, backup)
    del data, ply
    tmp = run_dir / "_rescaled.ply"
    fl.write_ply(backup, tmp, new, np.ones(len(new), bool))
    os.replace(tmp, ply_path)
    stretched = sparse.parent / "0_rescaled"
    rep = apply_rescale(sparse, stretched, {"M": L.tolist(), "origin": (-np.linalg.solve(L, b)).tolist()},
                        {**merged({}), "max_reproj_increase": float("inf")})
    keep_orig = sparse.parent / "0_before_rescale"
    if keep_orig.exists():
        shutil.rmtree(keep_orig)
    sparse.rename(keep_orig)
    stretched.rename(sparse)
    info = {"applied": True, "frame": frame, "ratios": plan.get("ratios"), "gaussians": int(len(new)), "sparse": rep}
    done_path.write_text(json.dumps(info, indent=1))
    log(f"[grid] stretched {len(new):,} Gaussians and the sparse model to the taped room: {plan.get('ratios')}")
    return info
