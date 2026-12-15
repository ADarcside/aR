"""
Synthetic tiered hall as a run folder (COLMAP text model, splat PLY, marks, capture.json) for the G3x and S06 tests.
Metres, +Y up, the hall of tests/fixtures/make_tiered_hall.py (20 x 18 m, 15 rows rising ~3.9 m). The world is then put
in a tilted, rescaled COLMAP frame like tests/pipeline/test_s06.py does.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from pipeline import normalize as nz
from pipeline.stages.s05_export import EXPECTED_PROPERTIES_ORDER
from tests.fixtures import make_tiered_hall as mh
from tests.pipeline.test_s06 import CX, CY, F, H, W, rot_x, rot_y, rotmat_to_qvec

TRUE_SCALE = 2.5            # metres per COLMAP unit
EYE = 1.4
TAPED = {"length": 20.0, "width": 18.0, "height": 3.5}
A_B = (np.array([14.0, 0.0, 1.5]), np.array([19.0, 0.0, 1.5]))   # on the front floor, right of the stage; 5.0 m
R_WC = rot_x(np.radians(110)) @ rot_y(np.radians(35))
T_WC = np.array([0.3, -1.2, 4.0])


def to_colmap(p):
    return (np.asarray(p) @ R_WC.T) / TRUE_SCALE + T_WC


def _fwd(heading, pitch_deg):
    p = np.radians(pitch_deg)
    return np.array([np.cos(p) * heading[0], np.sin(p), np.cos(p) * heading[1]])


def hall_cameras(fold: bool = False):
    """[(centre, forward)] in metres, in walking order (a continuous walk): a short arc around A-B, the front strip (-x),
    the left aisle up the tiers, the back walkway, the right aisle down.
    fold=True: what the 15 Dec mapper did: the seating depth shrinks to ~3 m and the back walkway lands at x = -13..-4
    at front-floor height."""
    cams = []
    pitches = [-25, -10, 0, 10, 25]
    i = 0

    def add(c, heading):
        nonlocal i
        cams.append((np.asarray(c, float), _fwd(heading, pitches[i % 5])))
        i += 1

    mid = 0.5 * (A_B[0] + A_B[1])                              # arc around A-B so both marks are seen from 2+ frames
    for ang in np.radians(np.linspace(160, 20, 6)):
        c = mid + np.array([2.5 * np.cos(ang), EYE, 2.5 * np.sin(ang)])
        f = mid - c
        cams.append((c, f / np.linalg.norm(f)))
    for x in np.arange(18.5, 0.9, -0.45):                      # front strip, walking -x
        add((x, EYE, 2.8), (-1.0, 0.0))
    top = mh.row_height(mh.ROWS - 1)
    if not fold:
        for z in np.arange(3.0, 17.5, 0.4):                    # left aisle up the tiers
            add((1.5, mh.floor_height_at(1.5, z) + EYE, z), (0.0, 1.0))
        for x in np.arange(1.5, 18.6, 0.45):                   # back walkway
            add((x, top + EYE, 17.8), (1.0, 0.0))
        for z in np.arange(17.5, 3.0, -0.4):                   # right aisle down
            add((18.5, mh.floor_height_at(18.5, z) + EYE, z), (0.0, -1.0))
    else:
        for z in np.arange(3.0, 6.0, 0.4):
            add((1.5, EYE + 0.05 * (z - 3.0), z), (0.0, 1.0))
        for x in np.arange(-13.0, -3.9, 0.45):                 # the folded back walkway
            add((x, EYE, 6.2), (1.0, 0.0))
        for z in np.arange(6.0, 3.0, -0.4):
            add((18.5, EYE + 0.05 * (6.0 - z), z), (0.0, -1.0))
    return cams


def hall_points(n: int = 130_000, seed: int = 3):
    pts, _ = mh.make_hall(seed=seed)
    rng = np.random.default_rng(seed)
    return pts[rng.choice(len(pts), min(n, len(pts)), replace=False)]


def _cam_rows(cams):
    out = []
    for k, (c, fwd) in enumerate(cams, 1):
        fwd = fwd / np.linalg.norm(fwd)
        right = np.cross(fwd, [0.0, 1.0, 0.0])
        right /= np.linalg.norm(right)
        down = np.cross(fwd, right)
        r_c2w = R_WC @ np.vstack([right, down, fwd]).T
        r_w2c = r_c2w.T
        cc = to_colmap(c.reshape(1, 3))[0]
        out.append((k, r_w2c, -r_w2c @ cc, f"frame_{k:06d}.jpg"))
    return out


def write_model(run: Path, cams, pts_world, with_frames_json: bool = True):
    """colmap/sparse/0 text model + frames.json (kept frame k <-> candidate 3k at 2 fps = 1.5 s per frame)."""
    rows = _cam_rows(cams)
    sparse = run / "colmap" / "sparse" / "0"
    sparse.mkdir(parents=True, exist_ok=True)
    (sparse / "cameras.txt").write_text(f"1 SIMPLE_RADIAL {W} {H} {F} {CX} {CY} 0.0\n")
    (sparse / "images.txt").write_text("".join(
        f"{k} {q[0]} {q[1]} {q[2]} {q[3]} {t[0]} {t[1]} {t[2]} 1 {name}\n10.0 10.0 -1\n"
        for k, r, t, name in rows for q in [rotmat_to_qvec(r)]))
    sub = to_colmap(pts_world[np.random.default_rng(5).choice(len(pts_world), 3000, replace=False)])
    (sparse / "points3D.txt").write_text("".join(f"{k} {p[0]} {p[1]} {p[2]} 128 128 128 0.5\n" for k, p in enumerate(sub, 1)))
    if with_frames_json:
        (run / "frames.json").write_text(json.dumps({"metrics": {"candidate_fps": 2.0}, "frames": [
            {"frame_id": name, "source_candidate": f"cand_{3 * k:06d}.jpg", "index": k} for k, _, _, name in rows]}))
    return rows


def write_marks(run: Path, rows):
    marks = {}
    for label, p in zip("AB", A_B):
        pc = to_colmap(p.reshape(1, 3))[0]
        obs = []
        for _, r, t, name in rows:
            x = r @ pc + t
            if x[2] <= 0.1:
                continue
            u, v = F * x[0] / x[2] + CX, F * x[1] / x[2] + CY
            if 0 <= u < W and 0 <= v < H:
                obs.append({"frame": name, "u": float(u), "v": float(v)})
        assert len(obs) >= 2, label
        marks[label] = obs[:4]
    (run / "marks_2d.json").write_text(json.dumps({"schema_version": 1, "marks": marks}))


def write_capture(run: Path, tier_rise: bool = True, scale_pairs: bool = True):
    dims = dict(TAPED)
    if tier_rise:
        dims["tier_rise_m"] = round(mh.row_height(mh.ROWS - 1), 2)
    cap = {"room_dims_m": dims}
    if scale_pairs:
        cap["scale_pairs"] = [{"a": "A", "b": "B", "distance_m": 5.0, "role": "scale"}]
    (run / "capture.json").write_text(json.dumps(cap))
    return run / "capture.json"


def write_splat(run: Path, pts_world):
    """splat.ply (+ identity dataparser transform): the hall's Gaussians in the COLMAP frame, Nerfstudio flip applied."""
    splat = to_colmap(pts_world) @ nz.COLMAP_WORLD_FLIP.T
    data = np.zeros((len(splat), 62), dtype="<f4")
    names = EXPECTED_PROPERTIES_ORDER
    data[:, 0:3] = splat
    data[:, names.index("opacity")] = 3.0
    data[:, names.index("scale_0"):names.index("scale_0") + 3] = np.log(0.05 / TRUE_SCALE)
    header = "ply\nformat binary_little_endian 1.0\nelement vertex %d\n" % len(data)
    header += "".join(f"property float {n}\n" for n in names) + "end_header\n"
    (run / "splat.ply").write_bytes(header.encode("ascii") + data.tobytes())
    ns = run / "splatfacto_run" / "splatfacto" / "2026-12-15_000000"
    ns.mkdir(parents=True, exist_ok=True)
    (ns / "dataparser_transforms.json").write_text(json.dumps({"transform": np.eye(4)[:3].tolist(), "scale": 1.0}))
    return splat


def build_hall_run(tmp_path, fold: bool = False, marks: bool = True, splat: bool = False, tier_rise: bool = True):
    run = Path(tmp_path) / "test_hall_run"
    run.mkdir(parents=True, exist_ok=True)
    pts = hall_points()
    rows = write_model(run, hall_cameras(fold), pts)
    if marks:
        write_marks(run, rows)
    cap = write_capture(run, tier_rise=tier_rise)
    splat_xyz = write_splat(run, pts) if splat else None
    return run, cap, pts, splat_xyz
