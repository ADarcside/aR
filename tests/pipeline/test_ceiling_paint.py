"""Ceiling repaint (pipeline/ceiling_paint.py) on the synthetic room from test_floaters.py.

The splat ceiling has holes (a plain ceiling barely trains). The "photos" are renders of the room with a complete,
light-blue ceiling. The sheet must close the holes in the photo colour, sit above a lamp hanging from the ceiling
(which stays), and remove only the junk above the ceiling inside the room."""

import math

import numpy as np
import pytest
import cv2

from pipeline import ceiling_paint as cp
from pipeline import floaters as fl
from pipeline import floor as fb
from tests.pipeline.test_floaters import HALF, TOP, Builder, disc_grid

W, H, F = 160, 120, 100.0
BLUE = (0.6, 0.7, 0.95)
CFG = {"step_m": 0.05, "sigma_m": 0.035, "render_div": 2, "workers": 2, "frame_every": 1}
BOX = {"min": [-HALF, 0.0, -HALF], "max": [HALF, TOP, HALF]}


def scenes():
    """(model with a holey ceiling, photo scene with a full blue ceiling, tags of the model)."""
    out = []
    for holes, ceil_col in ((True, [0.9, 0.9, 0.9]), (False, list(BLUE))):
        b = Builder()
        for sign in (-1, 1):
            p, s = disc_grid(0, sign * (HALF + 0.4), (-HALF - 0.4, HALF + 0.4), (-0.4, TOP + 0.4), 0.12, 0.09)
            b.add(p[:, [0, 2, 1]], s[:, [0, 2, 1]], 0.95, [0.8, 0.7, 0.6], "wall")
            p, s = disc_grid(2, sign * (HALF + 0.4), (-HALF - 0.4, HALF + 0.4), (-0.4, TOP + 0.4), 0.12, 0.09)
            b.add(p, s, 0.95, [0.6, 0.7, 0.8], "wall")
        p, s = disc_grid(1, 0.0, (-HALF - 0.4, HALF + 0.4), (-HALF - 0.4, HALF + 0.4), 0.12, 0.09)
        b.add(p, s, 0.95, [0.5, 0.4, 0.3], "floor")
        p, s = disc_grid(1, TOP, (-HALF - 0.4, HALF + 0.4), (-HALF - 0.4, HALF + 0.4), 0.12, 0.09)
        if holes:
            ok = ~((np.abs(p[:, 0]) < 0.6) & (np.abs(p[:, 2]) < 0.6))   # a 1.2 m hole in the middle
            p, s = p[ok], s[ok]
        b.add(p, s, 0.95, ceil_col, "ceiling")
        # a lamp hanging 20 cm under the ceiling: must stay, in front of the sheet
        b.add(np.random.default_rng(2).normal([0.8, TOP - 0.2, -0.8], [0.08, 0.03, 0.08], (200, 3)),
              [0.02, 0.02, 0.02], 0.98, [1.0, 0.9, 0.2], "lamp")
        if holes:
            # dark junk above the ceiling inside the room (seen through the hole): must go
            b.add(np.random.default_rng(3).normal([0.0, TOP + 0.4, 0.0], 0.1, (60, 3)), [0.05, 0.05, 0.05], 0.9,
                  [0.05, 0.05, 0.05], "junk")
        out.append(b.scene())
    (model, tag), (photo, _) = out
    return model, photo, tag


def cameras(tmp_path, photo, up=True):
    cams = {"w": W, "h": H, "f": F, "cx": W / 2, "cy": H / 2, "k1": 0.0, "cams": {}, "frame": "synthetic"}
    fov = 2 * math.degrees(math.atan((H / 2) / F))
    k = 0
    for x in (-0.8, 0.0, 0.8):
        for z in (-0.8, 0.0, 0.8):
            e = np.array([x, 1.4, z])
            for yaw in (0, 90, 180, 270):
                d = np.array([math.sin(math.radians(yaw)), 0.9 if up else -1.2, math.cos(math.radians(yaw))])
                r = fl.camera(e, e + d)
                img, _ = fl.render(photo, e, e + d, (W, H), fov, rot=r)
                name = f"c{k:03d}.png"
                cv2.imwrite(str(tmp_path / name), (np.clip(img, 0, 1) * 255).astype(np.uint8)[..., ::-1])
                cams["cams"][name] = {"c": e, "R": r}
                k += 1
    return cams


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("ceiling")
    model, photo, tag = scenes()
    cams = cameras(tmp, photo)
    keep = np.ones(len(model.w), bool)
    out = cp.ceiling_paint(model, keep, BOX, cams, tmp, CFG, log=lambda *a: None)
    return model, tag, out


def test_sheet_closes_the_ceiling_in_the_photo_colour(result):
    model, tag, (keep, p, col, stats) = result
    assert stats["status"] == "painted" and stats["painted_pct"] > 50
    assert stats["lift_m"] == 0.0                                  # 60 junk splats up there: too few to lift
    assert stats["planar_share"] >= 0.9
    assert np.allclose(p[:, 1], TOP + cp.DEFAULTS["offset_m"])
    assert np.abs(np.median(col, axis=0) - BLUE).max() < 0.1
    # looking straight up through the old hole: closed and blue after, not before
    kept = fl.Scene(model.w[keep], model.op[keep], model.sc[keep], model.cov[keep], model.col[keep])
    after = fb.backing_scene(kept, p, col, cp.sheet_config(cp.merged_config(CFG)))
    e, t = (0.0, 1.5, 0.0), (0.001, 3.0, 0.0)
    img0, _ = fl.render(model, e, t, (64, 64), 40.0)
    img1, a1 = fl.render(after, e, t, (64, 64), 40.0)
    assert np.median(img0.reshape(-1, 3), 0).max() < 0.3          # the dark junk shows through the hole
    assert a1.min() > 0.97 and np.abs(np.median(img1.reshape(-1, 3), 0) - BLUE).max() < 0.1


def test_only_junk_above_the_ceiling_removed(result):
    model, tag, (keep, p, col, stats) = result
    assert not keep[tag == "junk"].any()
    for k in ("wall", "floor", "ceiling", "lamp"):
        assert keep[tag == k].all(), k
    assert stats["removed_above"] == int((tag == "junk").sum())
    assert (model.w[tag == "lamp", 1] < p[0, 1]).all()            # the lamp hangs in front of the sheet


def test_unseen_ceiling_is_left_alone(tmp_path):
    model, photo, tag = scenes()
    cams = cameras(tmp_path, photo, up=False)                     # every photo looks down
    keep = np.ones(len(model.w), bool)
    keep2, p, col, stats = cp.ceiling_paint(model, keep, BOX, cams, tmp_path, {**CFG, "min_cos": 0.9},
                                            log=lambda *a: None)
    assert stats["status"] == "skipped_unseen" and len(p) == 0 and keep2.all()


def test_sheet_lifts_behind_a_fan_trained_above_the_ceiling(tmp_path):
    """Room 3: the blurry ceiling and the fan blades trained 5-20 cm above the measured ceiling. The sheet must go
    behind the fan (which stays and stays visible), not cut through it."""
    model, photo, tag = scenes()
    rng = np.random.default_rng(4)
    fan = rng.uniform([-0.2, TOP + 0.05, -0.2], [0.2, TOP + 0.2, 0.2], (400, 3))    # seen through the ceiling hole
    b = Builder()
    b.add(fan, [0.03, 0.03, 0.03], 0.98, [0.1, 0.1, 0.1], "fan")
    f, ftag = b.scene()
    both = fl.Scene(np.r_[model.w, f.w], np.r_[model.op, f.op], np.r_[model.sc, f.sc], np.r_[model.cov, f.cov],
                    np.r_[model.col, f.col])
    tags = np.r_[tag, ftag]
    cams = cameras(tmp_path, photo)
    keep, p, col, stats = cp.ceiling_paint(both, np.ones(len(tags), bool), BOX, cams, tmp_path, CFG, log=lambda *a: None)
    assert 0.15 < stats["lift_m"] <= 0.2 and (p[:, 1] > both.w[tags == "fan", 1].max() - 0.02).all()
    hi = both.w[:, 1] > p[0, 1] + cp.DEFAULTS["remove_above_m"]
    assert keep[tags == "fan"].all() and not keep[(tags == "junk") & hi].any() and keep[(tags == "junk") & ~hi].all()
    kept = fl.Scene(both.w[keep], both.op[keep], both.sc[keep], both.cov[keep], both.col[keep])
    after = fb.backing_scene(kept, p, col, cp.sheet_config(cp.merged_config(CFG)))
    img, _ = fl.render(after, (0.0, 1.5, 0.0), (0.001, 3.0, 0.0), (32, 32), 10.0)
    assert np.median(img.reshape(-1, 3), 0).max() < 0.3              # looking up at the fan: still the dark fan


def test_sloped_ceiling_is_left_alone(tmp_path):
    """A ceiling rising 1.2 m across the room (attic, atrium): one flat sheet would be a false ceiling."""
    b = Builder()
    xs = np.arange(-HALF, HALF, 0.06)
    zs = np.arange(-HALF, HALF, 0.06)
    xx, zz = np.meshgrid(xs, zs)
    pts = np.c_[xx.ravel(), TOP + 1.2 * (xx.ravel() + HALF) / (2 * HALF), zz.ravel()]
    b.add(pts, [0.04, 0.005, 0.04], 0.95, [0.9, 0.9, 0.9], "slope")
    b.add(np.c_[xx.ravel(), np.zeros(xx.size), zz.ravel()], [0.04, 0.005, 0.04], 0.95, [0.5, 0.4, 0.3], "floor")
    scene, tag = b.scene()
    keep, p, col, stats = cp.ceiling_paint(scene, np.ones(len(tag), bool), BOX, {"cams": {}}, tmp_path, CFG,
                                           log=lambda *a: None)
    assert stats["status"] == "not_planar" and stats["planar_share"] < 0.6 and len(p) == 0 and keep.all()


def test_off_by_default():
    assert cp.DEFAULTS["enabled"] is False


def test_unseen_part_takes_the_clean_patch_colour(tmp_path):
    """K-720 (21 Nov): photos see only ~12% of the ceiling. With unseen_rgb, every point no photo saw takes exactly
    that colour (one clean patch, not a blend); points the photos saw keep their photo colour."""
    model, photo, tag = scenes()
    cams = cameras(tmp_path, photo)
    cams["cams"] = dict(list(cams["cams"].items())[:1])            # one photo: most of the ceiling unseen
    ref = [0.82, 0.83, 0.81]
    keep, p, col, stats = cp.ceiling_paint(model, np.ones(len(tag), bool), BOX, cams, tmp_path,
                                           {**CFG, "min_painted_pct": 0, "unseen_rgb": ref}, log=lambda *a: None)
    assert stats["status"] == "painted" and 0 < stats["painted_pct"] < 60 and stats["unseen_rgb"] == ref
    is_ref = np.isclose(col, ref).all(1)
    assert 0.4 < is_ref.mean() < 1.0
    assert np.abs(np.median(col[~is_ref], 0) - BLUE).max() < 0.1


def test_uniform_rgb_is_a_known_option():
    from pipeline import ceiling_paint as cp
    assert "uniform_rgb" in cp.merged_config({}) and cp.merged_config({"uniform_rgb": [0.8, 0.8, 0.8]})["uniform_rgb"] == [0.8, 0.8, 0.8]


def test_clear_below_takes_the_old_skin_but_not_objects(tmp_path):
    """clear_below_m (22 Nov, K-720/Room 3 dots): the old ceiling skin just under the sheet goes (inside the walls),
    the lamp hanging under it (a real object) and the walls stay."""
    model, photo, tag = scenes()
    cams = cameras(tmp_path, photo)
    keep, p, col, stats = cp.ceiling_paint(model, np.ones(len(tag), bool), BOX, cams, tmp_path,
                                           {**CFG, "clear_below_m": 0.06}, log=lambda *a: None)
    inner = cp.footprint(model.w, BOX, 0.15)
    assert stats["cleared_below"] > 0
    assert not keep[(tag == "ceiling") & inner].any()
    for k in ("wall", "floor", "lamp"):
        assert keep[tag == k].all(), k
    assert keep[(tag == "ceiling") & ~inner].all()
