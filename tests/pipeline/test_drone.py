import numpy as np
import pytest

from pipeline.drone import cells as dc
from pipeline.drone import depth as dd
from pipeline.drone import stretch as ds
from pipeline.drone.run import run_drone, zbuffer_points


class FakeScene:
    def __init__(self, w, op, sc):
        self.w, self.op, self.sc = w, op, sc

    def __len__(self):
        return len(self.w)


def room_points(rng, L=4.0, W=3.0, H=2.5, n=4000, noise=0.01):
    """Splats on the six faces of a box, y is up."""
    pts = []
    for ax, val in [(0, 0), (0, L), (1, 0), (1, H), (2, 0), (2, W)]:
        p = rng.uniform([0, 0, 0], [L, H, W], (n, 3))
        p[:, ax] = val + rng.normal(0, noise, n)
        pts.append(p)
    return np.concatenate(pts)


def box_depth(cam_pos, R, f, size, L=4.0, W=3.0, H=2.5):
    w, h = size
    u, v = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
    d_cam = np.stack([(u - w / 2) / f, (v - h / 2) / f, np.ones_like(u)], -1)
    d_world = d_cam @ R            # R is cam_from_world: world = R.T @ cam
    lo, hi = np.zeros(3), np.array([L, H, W])
    t = np.full((h, w), np.inf)
    for ax in range(3):
        for bound in (lo[ax], hi[ax]):
            with np.errstate(divide="ignore", invalid="ignore"):
                s = (bound - cam_pos[ax]) / d_world[..., ax]
            ok = s > 0
            pt = cam_pos + d_world * s[..., None]
            other = [a for a in range(3) if a != ax]
            inside = np.all((pt[..., other] >= lo[other] - 1e-6) & (pt[..., other] <= hi[other] + 1e-6), -1)
            t = np.where(ok & inside & (s < t), s, t)
    return t.astype(np.float32)   # unit-z rays: parameter s equals depth along the optical axis


def look(eye, target):
    z = target - eye; z /= np.linalg.norm(z)
    x = np.cross([0, 1, 0], z); x /= np.linalg.norm(x)
    y = np.cross(z, x)
    return np.stack([x, -y, z]) if False else np.stack([x, y, z])


def test_junk_blob_found_and_walls_kept():
    rng = np.random.default_rng(1)
    walls = room_points(rng)
    blob = rng.normal([2.0, 1.2, 1.5], 0.05, (400, 3))
    xyz = np.concatenate([walls, blob])
    scene = FakeScene(xyz, np.full(len(xyz), 0.9), np.full((len(xyz), 3), 0.02))
    size, f = (96, 72), 60.0
    cams = {"w": 96, "h": 72, "fx": f, "fy": f, "cx": 48, "cy": 36, "cams": {}}
    depths = {}
    eyes = [np.array([x, 1.2, z]) for x in (0.6, 1.2, 2.8, 3.4) for z in (0.6, 1.5, 2.4)]
    for i, e in enumerate(eyes):
        for j, tgt in enumerate([[2, 1.2, 1.5], [4, 1.2, 1.5], [0, 1.2, 1.5], [2, 1.2, 3], [2, 1.2, 0]]):
            tgt = np.array(tgt, float)
            if np.linalg.norm(tgt - e) < 0.5:
                continue
            R = look(e, tgt)
            name = f"c{i}_{j}"
            cams["cams"][name] = {"c": e, "R": R}
            d = box_depth(e, R, f, size)
            # the blob is NOT in the depth (the photos saw the wall behind it)
            depths[name] = d
    res = run_drone(scene, cams, lambda n: depths[n], [0, 0, 0], [4, 2.5, 3], max_cams=500, log=lambda *_: None)
    junk = res["junk"]
    assert junk[len(walls):].mean() > 0.5          # the blob in mid-air is proposed
    assert junk[:len(walls)].mean() < 0.02         # walls are not
    assert res["report"]["cells"]["counts"]["wall"] > 100
    assert res["report"]["stretch"]["verdict"] in ("ok", "warn")


def test_thick_wall_flags_stretch():
    rng = np.random.default_rng(2)
    xyz = room_points(rng, noise=0.01)
    thick = xyz.copy()
    thick[:, 0] += rng.normal(0, 0.18, len(xyz)) * (np.abs(xyz[:, 0] - 0) < 0.5)
    op = np.full(len(xyz), 0.9)
    planes = dc.fit_planes(thick, op, tol=0.3)
    out = ds.stretch_score(thick, op, planes)
    assert out["worst_thickness_m"] > 0.05
    clean = ds.stretch_score(xyz, op, dc.fit_planes(xyz, op))
    assert clean["worst_thickness_m"] < 0.05
    assert clean["verdict"] in ("ok", "warn")


def test_depth_fit_recovers_scale():
    rng = np.random.default_rng(3)
    z = rng.uniform(1, 6, (200,))
    h, w = 60, 80
    flat = rng.choice(w * h, 200, replace=False)
    uv = np.stack([flat % w, flat // w], 1)
    rel = np.zeros((h, w), np.float32)
    rel[uv[:, 1], uv[:, 0]] = (1 / z - 0.05) / 0.5
    d = dd.metric_depth(rel, uv, z)
    assert np.allclose(d[uv[:, 1], uv[:, 0]], z, rtol=0.02)


def test_depth_fit_refuses_few_points():
    assert dd.fit_inverse_depth(np.ones((10, 10), np.float32), np.zeros((5, 2), int), np.ones(5)) is None


def test_zbuffer_points_in_front_only():
    cam = {"c": np.zeros(3), "R": np.eye(3)}
    intr = {"fx": 50, "fy": 50, "cx": 50, "cy": 50}
    uv, z = zbuffer_points(cam, intr, np.array([[0, 0, 2.0], [0, 0, -2.0]]), (100, 100))
    assert len(z) == 1 and abs(z[0] - 2.0) < 1e-9


# ---------------------------------------------------------------- virtual room grid + straighten ladder

import json  # noqa: E402

from pipeline.drone import roomgrid as rg  # noqa: E402
from pipeline.drone import straighten as st  # noqa: E402
from pipeline.normalize import qvec_to_rotmat  # noqa: E402

DIMS = {"length": 6.0, "width": 3.4, "height": 2.6}


def _q(R):
    return st._rot_to_q(R)


def make_model(tmp, stretch=(1.0, 1.0, 1.0), seed=0, rot=0.3):
    """Synthetic COLMAP text model of a taped box (y up in truth), stretched per axis, in an arbitrary frame."""
    rng = np.random.default_rng(seed)
    L, W, H = DIMS["length"], DIMS["width"], DIMS["height"]
    pts = []
    for ax, val in [(0, 0), (0, L), (2, 0), (2, W), (1, 0), (1, H)]:
        p = rng.uniform([0, 0, 0], [L, H, W], (1500, 3))
        p[:, ax] = val + rng.normal(0, 0.005, 1500)
        pts.append(p)
    pts = np.concatenate(pts)
    cams = []
    for x in np.linspace(0.8, L - 0.8, 24):
        for z in (1.0, 2.4):
            cams.append(np.array([x, 1.4, z]))
    S = np.diag(stretch)
    c, s = np.cos(rot), np.sin(rot)
    A = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) @ np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])  # tilt: model y is not up
    f, w, h = 900.0, 1920, 1080
    tru_R = []
    imgs_txt, kept_pts = [], pts
    P = (S @ pts.T).T @ A.T
    out = tmp / "0"
    out.mkdir(parents=True)
    (out / "cameras.txt").write_text(f"1 SIMPLE_RADIAL {w} {h} {f} {w/2} {h/2} 0.0\n")
    lines = []
    for i, cpos in enumerate(cams):
        fwd = np.array([L / 2, 1.4, 1.7]) - cpos
        fwd = np.array([0.0, 0.0, 1.0]) * 0 + fwd / np.linalg.norm(fwd)
        zc = A @ (S @ fwd)
        zc /= np.linalg.norm(zc)
        upv = A @ (S @ np.array([0, 1.0, 0]))
        xc = np.cross(-upv, zc); xc /= np.linalg.norm(xc)
        yc = np.cross(zc, xc)
        Rcw = np.stack([xc, yc, zc])
        cc = A @ (S @ cpos)
        t = -Rcw @ cc
        # observations
        pc = (P @ Rcw.T) + t
        ok = (pc[:, 2] > 0.3)
        u = f * pc[ok, 0] / pc[ok, 2] + w / 2
        v = f * pc[ok, 1] / pc[ok, 2] + h / 2
        ins = (u >= 0) & (u < w) & (v >= 0) & (v < h)
        ids = np.flatnonzero(ok)[ins][::7]
        uu, vv = u[ins][::7], v[ins][::7]
        q = _q(Rcw)
        lines.append(f"{i+1} {q[0]} {q[1]} {q[2]} {q[3]} {t[0]} {t[1]} {t[2]} 1 frame_{i:06d}.jpg")
        lines.append(" ".join(f"{a} {b} {int(k)+1}" for a, b, k in zip(uu, vv, ids)))
    (out / "images.txt").write_text("\n".join(lines) + "\n")
    (out / "points3D.txt").write_text("\n".join(f"{k+1} {p[0]} {p[1]} {p[2]} 200 200 200 0.4 1 0" for k, p in enumerate(P)) + "\n")
    return out


def test_grid_passes_a_true_room(tmp_path):
    d = make_model(tmp_path)
    res = st.check_model(d, DIMS, st.merged({}))
    assert res["check"]["verdict"] == "pass", res["check"]
    assert max(res["check"]["error_pct"].values()) < 3


def test_grid_flags_stretch_and_names_direction(tmp_path):
    d = make_model(tmp_path, stretch=(1.35, 1.0, 1.0))
    res = st.check_model(d, DIMS, st.merged({}))
    assert res["check"]["verdict"] == "fail"
    assert res["check"]["worst_direction"] in ("length", "width", "height")
    assert res["check"]["even"]


def test_ladder_splat_rescale_writes_plan(tmp_path):
    d = make_model(tmp_path, stretch=(1.0, 1.0, 1.3))
    rep = st.run_ladder(d, DIMS, {"retry": False}, log=lambda *_: None)
    assert rep["final"] == "rescale_pending" and rep["check"]["rescale_pending"]   # planned, not applied: not a pass
    plan = json.loads((tmp_path / "grid_rescale.json").read_text())
    L = np.array(plan["stretch_matrix"])
    assert np.allclose(L, L.T) and np.linalg.det(L) > 0          # a pure stretch, no rotation
    assert abs(np.linalg.det(L) - 1) < 0.5
    assert (tmp_path / "0" / "images.txt").is_file()               # sparse model untouched in splats mode


def test_stretch_applies_to_gaussians():
    rng = np.random.default_rng(5)
    n = 200
    names = ["x", "y", "z", "scale_0", "scale_1", "scale_2", "rot_0", "rot_1", "rot_2", "rot_3", "opacity"]
    q = rng.normal(size=(n, 4)); q /= np.linalg.norm(q, axis=1, keepdims=True)
    data = np.concatenate([rng.normal(size=(n, 3)), np.log(rng.uniform(0.02, 0.2, (n, 3))), q, rng.normal(size=(n, 1))], 1).astype(np.float32)
    L = np.diag([1.0, 1.0, 0.75]); b = np.array([0, 0, 0.1])
    out = st.apply_stretch_to_gaussians(data, names, L, b)
    assert np.allclose(out[:, :3], data[:, :3] @ L.T + b, atol=1e-5)
    assert np.allclose(out[:, 10], data[:, 10])
    def cov(d):
        qq = d[:, 6:10].astype(float); qq /= np.linalg.norm(qq, axis=1, keepdims=True)
        w, x, y, z = qq.T
        R = np.stack([np.stack([1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], 1), np.stack([2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], 1), np.stack([2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)], 1)], 1)
        s = np.exp(d[:, 3:6].astype(float))
        return (R * s[:, None, :]) @ np.swapaxes(R * s[:, None, :], 1, 2)
    assert np.allclose(cov(out), L @ cov(data) @ L.T, atol=2e-4)


def test_sparse_mode_refused_by_reprojection_guard(tmp_path):
    d = make_model(tmp_path, stretch=(1.0, 1.0, 1.3))
    rep = st.run_ladder(d, DIMS, {"retry": False, "rescale_mode": "sparse"}, log=lambda *_: None)
    b2 = [s for s in rep["steps"] if s["step"].startswith("B2")][0]
    assert b2["applied"] is False and "reprojection" in b2["why"]


def test_ladder_retry_is_called_once_then_rescale(tmp_path):
    d = make_model(tmp_path, stretch=(1.3, 1.0, 1.0))
    calls = []
    rep = st.run_ladder(d, DIMS, {}, rerun=lambda: calls.append(1) or d, log=lambda *_: None)
    assert len(calls) == 1 and rep["final"] == "rescale_pending"


def test_open_side_leaves_direction_unknown_and_refuses_rescale(tmp_path):
    d = make_model(tmp_path, stretch=(1.3, 1.0, 1.0))
    rep = st.run_ladder(d, DIMS, {"open_sides": ["width_max"], "retry": False}, log=lambda *_: None)
    assert rep["grid"]["trusted"]["width"] is False
    b2 = [s for s in rep["steps"] if s["step"].startswith("B2")]
    assert not b2 or not b2[0].get("applied")


def test_crazy_stretch_is_refused(tmp_path):
    d = make_model(tmp_path, stretch=(2.2, 1.0, 1.0))
    rep = st.run_ladder(d, DIMS, {"retry": False}, log=lambda *_: None)
    assert rep["final"] == "fail"
    assert any(not s.get("applied", True) for s in rep["steps"])


def test_grid_planes_and_box_skip_open_sides():
    pl = rg.planes_from_grid([0, 0, 0], [6, 2.6, 3.4], ["width_max", "ceiling"], 0)
    assert len(pl) == 3   # 2 length walls + floor: one open width side makes both width sides untrusted
    lo, hi = rg.box_bounds([0, 0, 0], [6, 2.6, 3.4], ["width_max", "ceiling"], 0)
    assert np.isinf(hi[2]) and np.isinf(lo[2]) and np.isinf(hi[1]) and np.isfinite(hi[0])


def test_drone_uses_grid_box_for_outside_label():
    xyz = np.array([[1, 1, 1], [8, 1, 1.0]])
    box = rg.box_bounds([0, 0, 0], [6, 2.6, 3.4])
    assert dc.outside_suspects(xyz, np.array([0.9, 0.9]), box).tolist() == [False, True]


def test_s03_runs_the_ladder_and_gates(tmp_path):
    from pipeline.common import GateFailure
    from pipeline.stages.s03_poses import run_s03_poses
    sparse = tmp_path / "sparse"
    make_model(sparse, stretch=(1.0, 1.0, 1.3))
    cap = tmp_path / "capture.json"
    cap.write_text(json.dumps({"room_dims_m": DIMS}))
    cfg = tmp_path / "c.yaml"
    cfg.write_text("colmap:\n  min_registered_ratio: 0.0\n  max_reproj_px: 5.0\n  drop_far_cameras: false\ngrid:\n  enabled: true\n  retry: false\n  rescale: false\n  gate: warn\n")
    out = run_s03_poses(sparse, 48, tmp_path / "run", config_path=cfg, capture_path=cap)
    assert out["room_grid"]["final"] == "fail"
    assert (tmp_path / "run" / "room_grid.json").is_file()
    cfg.write_text(cfg.read_text().replace("gate: warn", "gate: fail"))
    with pytest.raises(GateFailure):
        run_s03_poses(sparse, 48, tmp_path / "run2", config_path=cfg, capture_path=cap)
    cfg.write_text(cfg.read_text().replace("rescale: false", "rescale: true"))
    out = run_s03_poses(sparse, 48, tmp_path / "run3", config_path=cfg, capture_path=cap)   # S06 applies the rescale: gate lets it through
    assert out["room_grid"]["final"] == "rescale_pending" and out["room_grid"]["check"]["rescale_pending"]
    assert (tmp_path / "run3" / "grid_rescale.json").is_file()


def test_grid_off_by_default_leaves_s03_alone(tmp_path):
    from pipeline.stages.s03_poses import run_s03_poses
    sparse = tmp_path / "sparse"
    make_model(sparse, stretch=(1.0, 1.0, 1.3))
    cap = tmp_path / "capture.json"
    cap.write_text(json.dumps({"room_dims_m": DIMS}))
    cfg = tmp_path / "c.yaml"
    cfg.write_text("colmap:\n  min_registered_ratio: 0.0\n  max_reproj_px: 5.0\n  drop_far_cameras: false\n")
    out = run_s03_poses(sparse, 48, tmp_path / "run", config_path=cfg, capture_path=cap)
    assert out["room_grid"] is None


def test_width_stretched_past_length_is_ambiguous_and_refused(tmp_path):
    # width 3.4 x 1.9 = 6.46 > length 6.0: the grid's 'length' is really the width; never rescale the wrong way
    d = make_model(tmp_path, stretch=(1.0, 1.0, 1.9))
    rep = st.run_ladder(d, DIMS, {"retry": False, "max_axis_ratio": 2.0, "max_spread_ratio": 3.0}, log=lambda *_: None)
    b2 = [s for s in rep["steps"] if s["step"].startswith("B2")][0]
    assert b2["applied"] is False and "swapped" in b2["why"]


def test_taped_width_longer_than_length_is_sorted(tmp_path):
    d = make_model(tmp_path)
    res = st.check_model(d, {"length": 3.4, "width": 6.0, "height": 2.6}, st.merged({}))
    assert res["check"]["verdict"] == "pass"


def test_retry_failure_keeps_first_model(tmp_path):
    d = make_model(tmp_path, stretch=(1.3, 1.0, 1.0))
    restored = []
    def boom():
        raise RuntimeError("colmap died")
    rep = st.run_ladder(d, DIMS, {"rescale": False}, rerun=boom, restore=lambda: restored.append(1), log=lambda *_: None)
    assert restored == [1] and rep["final"] == "fail" and rep["model_dir"] == str(d)


def test_worse_retry_is_dropped(tmp_path):
    good = make_model(tmp_path / "a", stretch=(1.2, 1.0, 1.0))
    worse = make_model(tmp_path / "b", stretch=(1.4, 1.0, 1.0))
    restored = []
    rep = st.run_ladder(good, DIMS, {"rescale": False}, rerun=lambda: worse, restore=lambda: restored.append(1),
                        log=lambda *_: None)
    assert restored == [1] and rep["model_dir"] == str(good)


def test_zbuffer_drops_hidden_points():
    cam = {"c": np.zeros(3), "R": np.eye(3)}
    intr = {"fx": 100.0, "fy": 100.0, "cx": 50.0, "cy": 50.0}
    pts = np.array([[0.0, 0.0, 2.0], [0.001, 0.0, 5.0], [0.4, 0.0, 2.0]])   # 2nd hides behind the 1st
    uv, z = zbuffer_points(cam, intr, pts, (100, 100))
    assert sorted(z.tolist()) == [2.0, 2.0]


def test_apply_pending_stretches_ply_and_sparse_together(tmp_path):
    from pipeline import floaters as fl
    from pipeline.stages.s05_export import read_ply_gaussians_numpy, write_synthetic_ply
    run = tmp_path / "run"
    sparse = run / "colmap" / "sparse"
    make_model(sparse, stretch=(1.0, 1.0, 1.3))
    rep = st.run_ladder(sparse / "0", DIMS, {"retry": False}, log=lambda *_: None, out_dir=run)
    assert rep["final"] == "rescale_pending"
    assert (run / "grid_rescale.json").is_file()
    pts = st.load_model(sparse / "0")[2]
    ply = run / "raw.ply"
    write_synthetic_ply(ply, num_gaussians=len(pts))
    d = read_ply_gaussians_numpy(ply)
    data = np.array(d["data"], dtype=np.float32)
    names = d["property_names"]
    ix = {k: i for i, k in enumerate(names)}
    data[:, [ix["x"], ix["y"], ix["z"]]] = pts
    data[:, ix["opacity"]] = 3.0
    fl.write_ply(ply, run / "tmp.ply", data, np.ones(len(data), bool))
    (run / "tmp.ply").replace(ply)
    (run / "dp.json").write_text(json.dumps({"transform": np.eye(4)[:3].tolist(), "scale": 1.0}))
    info = st.apply_pending(run, ply, run / "dp.json", log=lambda *_: None)
    assert info and info["applied"] and info["frame"] in ("colmap_raw", "dataparser")
    new = np.array(read_ply_gaussians_numpy(ply)["data"])[:, [ix["x"], ix["y"], ix["z"]]]
    new_sparse = st.load_model(sparse / "0")[2]
    assert np.allclose(new, new_sparse, atol=1e-3)                       # ply and sparse stay in one frame
    assert not np.allclose(new, pts, atol=1e-3)                          # and they did move
    assert (run / "raw_prerescale.ply").is_file() and (sparse / "0_before_rescale").is_dir()
    assert st.apply_pending(run, ply, run / "dp.json", log=lambda *_: None) is None   # once only
    # the rebuilt grid of the stretched sparse model passes
    assert st.check_model(sparse / "0", DIMS, st.merged({}))["check"]["verdict"] == "pass"


def test_s06x_skips_when_splat_was_rescaled(tmp_path):
    from pipeline.stages.s06x_autofix import run_s06x_autofix
    (tmp_path / "clean.ply").write_bytes(b"x")
    (tmp_path / "navgrid.json").write_text("{}")
    (tmp_path / "grid_rescale_applied.json").write_text("{}")
    cfg = tmp_path / "c.yaml"
    cfg.write_text("autofix:\n  enabled: true\n")
    assert run_s06x_autofix(tmp_path, cfg)["status"] == "skipped"


def test_nearby_views_pick_photos_that_see_the_cluster():
    from pipeline import autofix as af
    cams = {"cams": {"a": {"c": np.array([0, 0, 0.0]), "R": np.eye(3)},
                     "b": {"c": np.array([0, 0, 5.0]), "R": np.eye(3)},       # behind the target: sees nothing
                     "c": {"c": np.array([0, 0, -1.0]), "R": np.eye(3)}}}
    intr = {"fx": 50.0, "fy": 50.0, "cx": 50.0, "cy": 50.0}
    out = af.nearby_views(np.array([0, 0, 3.0]), cams, ["a", "b", "c"], 5, 0.8, (100, 100), intr)
    assert out == ["a", "c"]
