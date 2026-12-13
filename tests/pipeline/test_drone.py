import numpy as np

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
    assert out["worst_thickness_m"] > 0.1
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
