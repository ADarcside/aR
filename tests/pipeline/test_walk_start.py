"""Walking-map start fix: the map search moves to the area the camera walked (grid.start_switch_ratio)."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fixtures"))
import make_tiered_hall as hall  # noqa: E402

from pipeline import grid as navgrid  # noqa: E402

TIERS = {"cell_m": 0.05, "agent_radius_m": 0.2, "height_band_m": [0.2, 1.7], "occupied_opacity_sum": 12.0,
         "min_opacity": 0.2, "min_obstacle_m2": 0.05, "layers": {}, "tiers": {"enabled": True, "max_step_m": 0.30,
                                                                              "outlier_m": 0.30}}
FRONT = (14.0, 1.5)


def hall_path():
    segs = [((19, 1.5), (13.5, 1.5)), ((13.5, 2.8), (1.5, 2.8)), ((1.5, 2.8), (1.5, 17.5)), ((18.5, 2.8), (18.5, 17.5))]
    pts = []
    for (x0, z0), (x1, z1) in segs:
        n = max(2, int(np.hypot(x1 - x0, z1 - z0) / 0.1))
        pts += [(x0 + (x1 - x0) * t, z0 + (z1 - z0) * t) for t in np.linspace(0, 1, n)]
    return np.asarray(pts)


@pytest.fixture(scope="module")
def hall_data():
    p, o = hall.make_hall()
    h5 = hall.row_height(5)
    posts = []
    for x0 in (8.85, 11.0):
        for x in np.arange(x0, x0 + 0.15, 0.025):
            for z in np.arange(7.85, 8.5, 0.025):
                for y in np.arange(h5 + 0.3, h5 + 1.0, 0.025):
                    posts.append((x, y, z))
    p2 = np.vstack([p, np.asarray(posts)])
    o2 = np.concatenate([o, np.ones(len(posts))])
    return p2, o2


@pytest.fixture(scope="module")
def front_ref(hall_data):
    return navgrid.build_free_mask(*hall_data, hall.BOUNDS, FRONT, TIERS, hall_path())


def test_start_between_rows_moves_to_walked_area(hall_data, front_ref):
    free_ref, _ = front_ref
    area_ref = free_ref.sum() * 0.05 ** 2
    start = (10.0, 8.15)
    bad, bmeta = navgrid.build_free_mask(*hall_data, hall.BOUNDS, start, TIERS, None)
    assert bad.sum() * 0.05 ** 2 < 1.0          # the bug: a pocket, no grid
    off, _ = navgrid.build_free_mask(*hall_data, hall.BOUNDS, start, {**TIERS, "start_switch_ratio": 0}, hall_path())
    assert off.sum() * 0.05 ** 2 < 1.0          # ratio 0 = old behaviour
    free, meta = navgrid.build_free_mask(*hall_data, hall.BOUNDS, start, TIERS, hall_path())
    assert free.sum() * 0.05 ** 2 >= 0.98 * area_ref
    assert meta["grid_start_moved"] is True


def test_start_on_high_row_matches_front_start(hall_data, front_ref):
    free_ref, _ = front_ref
    free, meta = navgrid.build_free_mask(*hall_data, hall.BOUNDS, (10.0, 14.2), TIERS, hall_path())
    assert np.array_equal(free, free_ref)
    assert meta["grid_path_free_pct"] > 60
    h = meta["floor_heights_m"]
    href = front_ref[1]["floor_heights_m"]
    assert np.nanmax(h[free]) == pytest.approx(np.nanmax(href[free_ref]), abs=0.02)  # not all set to 0
    assert meta["grid_start_moved"] is True


def test_raised_start_with_unknown_floor_still_anchors(hall_data, front_ref, monkeypatch):
    """Start on a raised row whose floor the layer search missed (h NaN): must not fall back to the back rows."""
    from pipeline import tiers
    free_ref, _ = front_ref
    start = (10.0, 14.2)
    real = tiers.floor_heights

    def sparse(world_xyz, opacity, origin, width, height, cell, s, min_op):
        h, st = real(world_xyz, opacity, origin, width, height, cell, s, min_op)
        h = h.copy()
        xs = origin[0] + (np.arange(width) + 0.5) * cell
        zs = origin[1] + (np.arange(height) + 0.5) * cell
        near = (np.abs(xs - start[0]) <= 0.5)[None, :] & (np.abs(zs - start[1]) <= 0.5)[:, None]
        h[near] = np.nan
        return h, st

    monkeypatch.setattr(tiers, "floor_heights", sparse)
    free, meta = navgrid.build_free_mask(*hall_data, hall.BOUNDS, start, TIERS, hall_path())
    assert free.sum() * 0.05 ** 2 == pytest.approx(free_ref.sum() * 0.05 ** 2, rel=0.02)
    assert meta["grid_path_free_pct"] > 60
    assert meta["grid_start_moved"] is True
    assert meta["grid_low_path_samples"] > 0


@pytest.mark.parametrize("tiers_on", [True, False])
def test_good_start_unchanged(hall_data, tiers_on):
    cfg = {**TIERS, "tiers": {**TIERS["tiers"], "enabled": tiers_on}}
    a, am = navgrid.build_free_mask(*hall_data, hall.BOUNDS, FRONT, cfg, None)
    b, bm = navgrid.build_free_mask(*hall_data, hall.BOUNDS, FRONT, cfg, hall_path())
    assert np.array_equal(a, b)
    assert am["grid_start_xz"] == bm["grid_start_xz"]
    assert bm["grid_start_moved"] is False


def pocket_room():
    """4 x 6 m room, floor-less (free means no obstacle); a fenced 1 m square around (1, 1)."""
    pts = []
    for t in np.arange(0, 1.0 + 1e-9, 0.025):
        for y in np.arange(0.2, 1.7, 0.05):
            for (x, z) in ((0.5 + t, 0.5), (0.5 + t, 1.5), (0.5, 0.5 + t), (1.5, 0.5 + t)):
                pts.append((x, y, z))
    p = np.asarray(pts)
    return p, np.ones(len(p))


ROOM_B = {"minX": 0.0, "maxX": 4.0, "minZ": 0.0, "maxZ": 6.0}
ROOM_CFG = {"cell_m": 0.05, "agent_radius_m": 0.1, "height_band_m": [0.2, 1.7], "occupied_opacity_sum": 6.0,
            "min_opacity": 0.2, "min_obstacle_m2": 0.05, "layers": {}}


def test_flat_pocket():
    p, o = pocket_room()
    path = np.array([(x, z) for x in (2.5, 3.5) for z in np.arange(0.5, 5.5, 0.1)])
    pocket, _ = navgrid.build_free_mask(p, o, ROOM_B, (1.0, 1.0), ROOM_CFG, None)
    assert pocket.sum() * 0.05 ** 2 < 1.0
    free, meta = navgrid.build_free_mask(p, o, ROOM_B, (1.0, 1.0), ROOM_CFG, path)
    assert free.sum() * 0.05 ** 2 > 10
    assert meta["grid_start_moved"] is True
    old, ometa = navgrid.build_free_mask(p, o, ROOM_B, (1.0, 1.0), {**ROOM_CFG, "start_switch_ratio": 0}, path)
    assert np.array_equal(old, pocket) and ometa["grid_start_moved"] is False


def test_area_check_keeps_start_when_walked_pocket_is_smaller():
    p, o = pocket_room()
    # start in the big area; the camera only walked inside the small fenced pocket
    path = np.array([(x, z) for x in np.arange(0.6, 1.4, 0.1) for z in np.arange(0.6, 1.4, 0.1)])
    free, meta = navgrid.build_free_mask(p, o, ROOM_B, (3.0, 4.0), ROOM_CFG, path)
    assert meta["grid_start_moved"] is False
    assert free.sum() * 0.05 ** 2 > 10


def test_s06_start_override(tmp_path):
    import test_s06 as t6
    from pipeline.stages.s06_normalize import run_s06_normalize
    pts, sizes = t6.measured_room_points_world(np.random.default_rng(2))
    run, _, _ = t6.build_run(tmp_path, pts, sizes, cam_radius=(0.4, 2.0))
    (run / "marks_2d.json").unlink()
    cap = json.loads((run / "capture.json").read_text())
    cap["room_dims_m"] = {"width": 4.0, "length": 6.0, "height": 2.8}
    (run / "capture.json").write_text(json.dumps(cap))
    room_cfg = Path(__file__).resolve().parents[2] / "pipeline" / "config" / "room.yaml"
    base = t6.quick_floor(room_cfg, tmp_path)
    tr0 = run_s06_normalize(run, run / "capture.json", config_path=base)
    sx, sz = tr0["start_pose_hint"]["x"], tr0["start_pose_hint"]["z"]
    tx, tz = sx + 0.6, sz + 0.4
    cfg2 = Path(tmp_path) / "override.yaml"
    cfg2.write_text(base.read_text() + f"\n\n# test override\nnormalize_override_marker: 1\n")
    import yaml
    d = yaml.safe_load(base.read_text())
    d.setdefault("normalize", {})["start_xz"] = [tx, tz]
    cfg2.write_text(yaml.safe_dump(d))
    tr1 = run_s06_normalize(run, run / "capture.json", config_path=cfg2)
    h = tr1["start_pose_hint"]
    assert abs(h["x"] - tx) < 0.15 and abs(h["z"] - tz) < 0.15
