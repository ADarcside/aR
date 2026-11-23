"""Wall cover (pipeline/wall_cover.py) on a small synthetic room.

The x1 wall is thin (most of it never trained) with large blurry fog blobs in front of it; the x0 wall has a window
with a solid view behind it; a cupboard of small opaque Gaussians stands against the z1 wall; a loft box near the
ceiling holds spikes. The "photos" are renders of the same room with every wall complete and light blue."""

import math

import numpy as np
import pytest
import cv2

from pipeline import floaters as fl
from pipeline import floor as fb
from pipeline import wall_cover as wc
from tests.pipeline.test_floaters import Builder

HALF, TOP = 1.5, 2.5
BOX = {"min": [-HALF, 0.0, -HALF], "max": [HALF, TOP, HALF]}
BLUE = (0.6, 0.7, 0.95)
W, H, F = 160, 120, 100.0
CFG = {"enabled": True, "render_div": 2, "workers": 2, "frame_every": 1, "step_m": 0.04, "sigma_m": 0.03}
LOFT = {"name": "loft", "min": [0.6, 2.0, -HALF], "max": [HALF, "ceiling", -0.6], "faces": ["-x", "+z"]}


def plane(axis, at, h_range, y_range, step, sigma, hole=None):
    """Flat Gaussians on world[axis] = at (a wall: axis 0 or 2, or the floor/ceiling: axis 1)."""
    other = [a for a in range(3) if a != axis]
    us = np.arange(h_range[0] + step / 2, h_range[1], step)
    vs = np.arange(y_range[0] + step / 2, y_range[1], step)
    uu, vv = (g.ravel() for g in np.meshgrid(us, vs))
    if hole is not None:
        ok = ~((uu > hole[0]) & (uu < hole[1]) & (vv > hole[2]) & (vv < hole[3]))
        uu, vv = uu[ok], vv[ok]
    p = np.zeros((len(uu), 3))
    p[:, axis] = at
    if axis == 1:
        p[:, 0], p[:, 2] = uu, vv
    else:
        p[:, other[1] if other[0] == 1 else other[0]], p[:, 1] = uu, vv
    s = np.full((len(p), 3), sigma)
    s[:, axis] = 0.005
    return p, s


def scenes():
    """(model, photo scene with complete blue walls, tags)."""
    out = []
    for model, wall_col in ((True, [0.9, 0.9, 0.85]), (False, list(BLUE))):
        b = Builder()
        win = (-0.4, 0.4, 0.8, 1.6)
        b.add(*plane(0, -HALF, (-HALF, HALF), (0, TOP), 0.06, 0.05, hole=win), 0.95, wall_col, "wall")
        # the view through the window: solid, 0.5 m behind the wall
        b.add(*plane(0, -HALF - 0.5, (-0.5, 0.5), (0.7, 1.7), 0.05, 0.04), 0.95, [0.2, 0.6, 0.2], "outside")
        if model:
            # x1: only the bottom metre trained; fog in front of the rest
            b.add(*plane(0, HALF, (-HALF, HALF), (0, 1.0), 0.06, 0.05), 0.95, wall_col, "wall")
            rng = np.random.default_rng(1)
            fog = rng.uniform([HALF - 0.8, 1.1, -0.15], [HALF - 0.2, 1.9, 1.2], (150, 3))
            b.add(fog, [0.15, 0.12, 0.15], 0.9, [0.95, 0.95, 0.95], "fog")
            # a backlit window in the x1 wall trained as large bright blobs: it stays, and gets no sheet
            glass = rng.uniform([HALF - 0.2, 1.65, -1.15], [HALF - 0.1, 1.95, -0.75], (40, 3))
            b.add(glass, [0.12, 0.12, 0.12], 0.9, [1.0, 1.0, 1.0], "glass")
            spikes = rng.uniform([0.7, 2.05, -1.4], [1.4, 2.45, -0.7], (200, 3))
            b.add(spikes, [0.01, 0.06, 0.01], 0.95, [0.3, 0.3, 0.3], "spikes")
        else:
            b.add(*plane(0, HALF, (-HALF, HALF), (0, TOP), 0.06, 0.05), 0.95, wall_col, "wall")
            # a window: bright glass with two thin dark bars
            b.add(*plane(0, HALF - 0.01, (-1.2, -0.7), (1.6, 2.0), 0.03, 0.025), 0.99, [1.0, 1.0, 1.0], "pane")
            for z in (-1.04, -0.87):
                b.add(*plane(0, HALF - 0.02, (z, z + 0.02), (1.6, 2.0), 0.01, 0.008), 0.99, [0.1, 0.1, 0.1], "pane")
        for sign in (-1, 1):
            b.add(*plane(2, sign * HALF, (-HALF, HALF), (0, TOP), 0.06, 0.05), 0.95, wall_col, "wall")
        b.add(*plane(1, 0.0, (-HALF, HALF), (-HALF, HALF), 0.06, 0.05), 0.95, [0.5, 0.4, 0.3], "floor")
        b.add(*plane(1, TOP, (-HALF, HALF), (-HALF, HALF), 0.06, 0.05), 0.95, [0.9, 0.9, 0.9], "ceiling")
        # cupboard: small opaque Gaussians, 0.5 m deep against the z1 wall
        rng = np.random.default_rng(2)
        cup = rng.uniform([-1.0, 0.0, HALF - 0.5], [0.0, 1.9, HALF - 0.05], (3000, 3))
        b.add(cup, [0.02, 0.02, 0.02], 0.98, [0.6, 0.4, 0.2], "cupboard")
        # loft slab (solid) at 1.9-2.0 m
        b.add(*plane(1, 2.0, (0.6, HALF), (-HALF, -0.6), 0.05, 0.04), 0.95, [0.5, 0.5, 0.5], "loft")
        out.append(b.scene())
    (model, tag), (photo, _) = out
    return model, photo, tag


def cameras(tmp_path, photo):
    cams = {"w": W, "h": H, "f": F, "cx": W / 2, "cy": H / 2, "k1": 0.0, "cams": {}, "frame": "synthetic"}
    fov = 2 * math.degrees(math.atan((H / 2) / F))
    k = 0
    for x in (-0.6, 0.0, 0.6):
        for z in (-0.6, 0.0, 0.6):
            e = np.array([x, 1.4, z])
            for yaw in (0, 90, 180, 270):
                d = np.array([math.sin(math.radians(yaw)), 0.1, math.cos(math.radians(yaw))])
                r = fl.camera(e, e + d)
                img, _ = fl.render(photo, e, e + d, (W, H), fov, rot=r)
                name = f"c{k:03d}.png"
                cv2.imwrite(str(tmp_path / name), (np.clip(img, 0, 1) * 255).astype(np.uint8)[..., ::-1])
                cams["cams"][name] = {"c": e, "R": r}
                k += 1
    return cams


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("walls")
    model, photo, tag = scenes()
    cams = cameras(tmp, photo)
    out = wc.wall_cover(model, np.ones(len(tag), bool), BOX, {**CFG, "covers": [LOFT]}, TOP + 0.05, cams, tmp,
                        log=lambda *a: None)
    return model, tag, out


def test_fog_and_cover_contents_removed_everything_else_kept(result):
    model, tag, (keep, sheets, stats) = result
    assert not keep[tag == "fog"].any() and not keep[tag == "spikes"].any()
    for k in ("wall", "outside", "floor", "cupboard", "loft", "glass"):
        assert keep[tag == k].all(), k
    w = model.w
    near_loft = (w[:, 0] > 0.5) & (w[:, 2] < -0.5) & (w[:, 1] > 2.0)   # cover box + clear_front_m
    assert keep[(tag == "ceiling") & ~near_loft].all()           # the ceiling over the loft is inside the cover box
    assert stats["fog_removed"] == int((tag == "fog").sum())


def test_walls_get_one_even_photo_colour_and_windows_stay_open(result):
    model, tag, (keep, sheets, stats) = result
    assert stats["colour_from"] == "photos"
    for name in ("x0", "x1", "z0", "z1"):
        assert np.abs(np.array(stats["walls"][name]["rgb"]) - BLUE).max() < 0.1, name
    p0, col0, axis0 = sheets[0]                                   # x0 wall: sheet just outside the plane
    assert axis0 == 0 and np.allclose(p0[:, 0], -HALF - wc.DEFAULTS["offset_m"])
    assert len(np.unique(col0, axis=0)) == 1
    in_window = (np.abs(p0[:, 2]) < 0.3) & (p0[:, 1] > 0.9) & (p0[:, 1] < 1.5)
    assert not in_window.any() and stats["walls"]["x0"]["opening_tiles"] > 0
    p1, _, _ = sheets[1]                                          # x1: no sheet over the window
    assert stats["walls"]["x1"]["detail_tiles"] > 0 and stats["walls"]["z0"]["detail_tiles"] == 0
    assert not ((p1[:, 2] > -1.1) & (p1[:, 2] < -0.8) & (p1[:, 1] > 1.7) & (p1[:, 1] < 1.9)).any()
    assert ((p1[:, 2] > 0.0) & (p1[:, 1] > 1.2) & (p1[:, 1] < 2.2)).sum() > 100     # but over the fog it does
    assert all(np.isclose(p[:, 1].max(), TOP + 0.05, atol=0.03) for p, _, a in sheets[:4])


def test_thin_wall_reads_as_wall_after(result):
    """Looking at the x1 wall above the trained metre: fog before, the even blue wall after."""
    model, tag, (keep, sheets, stats) = result
    kept = fl.Scene(model.w[keep], model.op[keep], model.sc[keep], model.cov[keep], model.col[keep])
    after = wc.sheets_scene(kept, sheets, CFG)
    e, t = (-0.5, 1.7, 0.3), (HALF, 1.7, 0.3)
    img0, _ = fl.render(model, e, t, (48, 48), 30.0)
    img1, a1 = fl.render(after, e, t, (48, 48), 30.0)
    assert np.abs(np.median(img0.reshape(-1, 3), 0) - BLUE).max() > 0.2
    assert a1.min() > 0.97 and np.abs(np.median(img1.reshape(-1, 3), 0) - BLUE).max() < 0.1


def test_cover_panels_on_the_listed_faces(result):
    model, tag, (keep, sheets, stats) = result
    (c,) = stats["covers"]
    w = model.w
    in_box = (w[:, 0] > 0.6) & (w[:, 2] < -0.6) & (w[:, 1] > 2.0)
    assert c["removed_inside"] == int((tag == "spikes").sum() + ((tag == "ceiling") & in_box).sum())
    assert c["max"][1] == pytest.approx(TOP + 0.05)
    px, _, ax = sheets[4]
    pz, _, az = sheets[5]
    assert ax == 0 and np.allclose(px[:, 0], 0.6) and px[:, 1].min() > 2.0 and px[:, 2].max() < -0.6
    assert az == 2 and np.allclose(pz[:, 2], -0.6) and px[:, 0].min() >= 0.6


def test_splat_colour_without_photos_and_off_by_default():
    model, photo, tag = scenes()
    keep, sheets, stats = wc.wall_cover(model, np.ones(len(tag), bool), BOX, {"enabled": True, "step_m": 0.05},
                                        log=lambda *a: None)
    assert stats["colour_from"] == "splats" and np.allclose(stats["walls"]["z0"]["rgb"], [0.9, 0.9, 0.85], atol=0.02)
    assert wc.DEFAULTS["enabled"] is False and wc.DEFAULTS["covers"] == []


def test_wall_sheet_rows_are_thin_along_the_wall_normal():
    p = np.array([[1.0, 1.0, 0.0], [1.1, 1.0, 0.0]])
    cfg = wc.sheet_config(wc.merged_config({}))
    names = ["x", "y", "z", "rot_0", "rot_1", "rot_2", "rot_3", "scale_0", "scale_1", "scale_2", "opacity",
             "f_dc_0", "f_dc_1", "f_dc_2"]
    rows = fb.backing_rows(p, np.full((2, 3), 0.5), names, np.eye(4), cfg, axis=0)
    assert np.allclose(np.exp(rows[0, 7:10]), [cfg["backing_thick_m"], cfg["backing_sigma_m"], cfg["backing_sigma_m"]])
    lite = fb.lite_backing_rows(p, np.full((2, 3), 0.5), names, np.eye(4), cfg, axis=0)
    assert len(lite) == 1                                         # thinned over (y, z), not (x, z)
    assert len(fb.lite_backing_rows(p, np.full((2, 3), 0.5), names, np.eye(4), cfg)) == 2
    empty = fl.Scene(np.zeros((0, 3)), np.zeros(0), np.zeros((0, 3)), fl.covariances(np.zeros((0, 4)), np.zeros((0, 3))), np.zeros((0, 3)))
    s = wc.sheets_scene(empty,
                        [(p, np.full((2, 3), 0.5), 2)], {})
    assert np.allclose(s.sc[0], [cfg["backing_sigma_m"], cfg["backing_sigma_m"], cfg["backing_thick_m"]])


def test_cover_modes_fog_and_needles_and_fixed_colour():
    """remove: fog keeps small things in the box; remove: needles keeps everything but long thin streaks;
    colour_rgb paints every panel that one colour."""
    b = Builder()
    b.add(np.array([[0.0, 1.0, 0.0]]), [0.15, 0.15, 0.15], 0.9, [1, 1, 1], "fog")
    b.add(np.array([[0.1, 1.0, 0.1]]), [0.02, 0.02, 0.02], 0.9, [1, 0, 0], "bucket")
    b.add(np.array([[0.0, 2.3, 0.0]]), [0.08, 0.005, 0.005], 0.9, [0, 0, 0], "needle")
    b.add(np.array([[0.1, 2.3, 0.1]]), [0.03, 0.02, 0.03], 0.9, [0, 0, 0], "blade")
    s, tag = b.scene()
    covers = [{"name": "corner", "min": [-0.5, 0.5, -0.5], "max": [0.5, 1.5, 0.5], "remove": "fog", "faces": ["+x"]},
              {"name": "fan", "min": [-0.5, 2.0, -0.5], "max": [0.5, 2.5, 0.5], "remove": "needles"}]
    keep, sheets, stats = wc.wall_cover(s, np.ones(len(tag), bool), BOX,
                                        {"enabled": True, "walls": False, "fog": False, "covers": covers,
                                         "colour_rgb": [0.82, 0.82, 0.8]}, log=lambda *a: None)
    assert list(keep) == [False, True, False, True]
    (p, col, axis), = sheets
    assert axis == 0 and np.allclose(p[:, 0], 0.5) and np.allclose(col, [0.82, 0.82, 0.8])
    assert stats["cover_rgb"] == [0.82, 0.82, 0.8] and [c["removed_inside"] for c in stats["covers"]] == [1, 1]


def test_speckles_removes_loose_specks_keeps_objects_and_wall():
    import numpy as np
    from pipeline import wall_cover as wc
    rng = np.random.default_rng(0)
    obj = rng.uniform([0.4, 0.4, 0.4], [0.5, 0.6, 0.5], (300, 3))          # a solid object: one big cluster
    specks = np.array([[0.2, 0.2, 0.2], [0.8, 0.9, 0.3], [0.3, 0.8, 0.7]])  # three loose specks
    wall = np.c_[rng.uniform(0, 1, 50), rng.uniform(0, 1, 50), np.full(50, 0.99)]  # on the +z face plane
    w = np.r_[obj, specks, wall]
    lo, hi = np.zeros(3), np.ones(3)
    sp = wc.speckles(w, np.ones(len(w), bool), lo, hi, ["+z"], 50, 0.02, 0.03)
    assert not sp[:300].any()
    assert sp[300:303].all()
    assert not sp[303:].any()


def test_pale_removal_and_texture_patch_fills_only_holes_from_the_reference():
    """remove: pale takes the white blotch but keeps the brown frame; a +y panel with texture_from goes only where
    the underside has a hole, and every panel colour is one of the reference patch's own splat colours."""
    b = Builder()
    xs = np.arange(0.01, 1.0, 0.02)
    gx, gz = (g.ravel() for g in np.meshgrid(xs, xs))
    hole = (gx > 0.4) & (gx < 0.8) & (gz > 0.4) & (gz < 0.8)
    under = np.c_[gx[~hole], np.full((~hole).sum(), 2.0), gz[~hole]]
    browns = np.array([[0.40, 0.33, 0.28], [0.30, 0.26, 0.22]])
    for i, p in enumerate(under):
        b.add(p, [0.012, 0.002, 0.012], 0.95, browns[i % 2], "under")
    b.add(np.array([[0.6, 1.98, 0.6]]), [0.05, 0.01, 0.05], 0.9, [0.95, 0.95, 0.93], "blotch")
    s, tag = b.scene()
    cover = {"name": "hole", "min": [0.0, 1.9, 0.0], "max": [1.0, 2.01, 1.0], "remove": "pale", "faces": ["+y"],
             "texture_from": {"min": [0.0, 1.9, 0.0], "max": [0.3, 2.1, 0.3]}}
    keep, sheets, stats = wc.wall_cover(s, np.ones(len(tag), bool), BOX,
                                        {"enabled": True, "walls": False, "fog": False, "covers": [cover]},
                                        log=lambda *a: None)
    assert keep[tag == "under"].all() and not keep[tag == "blotch"].any()
    (p, col, axis), = sheets
    assert axis == 1 and np.allclose(p[:, 1], 2.01) and len(p)
    assert np.all((p[:, 0] > 0.37) & (p[:, 0] < 0.83) & (p[:, 2] > 0.37) & (p[:, 2] < 0.83))   # only in the hole
    assert all(np.isclose(browns, c).all(1).any() for c in col)                                  # real colours only


def test_all_but_objects_keeps_objects_and_keep_boxes_only():
    """remove: all_but_objects clears light/tinted blobs in the box, keeps a dark solid object (a ladder rail) with
    the light splats touching it, and keeps anything in a listed keep box (a white broom handle)."""
    b = Builder()
    rng = np.random.default_rng(1)
    b.add(np.c_[np.full(80, 0.3), np.linspace(0.4, 1.2, 80), np.full(80, 0.3)], [0.01, 0.01, 0.01], 0.95,
          [0.15, 0.2, 0.15], "rail")
    b.add(np.array([[0.305, 0.8, 0.3]]), [0.01, 0.01, 0.01], 0.95, [0.9, 0.9, 0.9], "rail_highlight")
    b.add(rng.uniform([0.5, 0.5, 0.5], [0.9, 1.5, 0.9], (30, 3)), [0.06, 0.06, 0.06], 0.6, [0.9, 0.8, 0.75], "blob")
    b.add(np.c_[np.linspace(0.1, 0.9, 20), np.full(20, 0.7), np.full(20, 0.15)], [0.01, 0.01, 0.01], 0.95,
          [0.92, 0.92, 0.9], "broom")
    s, tag = b.scene()
    cover = {"name": "nook", "min": [0.0, 0.3, 0.0], "max": [1.0, 1.6, 1.0], "remove": "all_but_objects",
             "keep": [{"min": [0.05, 0.65, 0.1], "max": [0.95, 0.75, 0.2]}]}
    keep, sheets, stats = wc.wall_cover(s, np.ones(len(tag), bool), BOX,
                                        {"enabled": True, "walls": False, "fog": False, "covers": [cover]},
                                        log=lambda *a: None)
    for k in ("rail", "rail_highlight", "broom"):
        assert keep[tag == k].all(), k
    assert not keep[tag == "blob"].any() and not sheets


def test_shade_darkens_panel_into_a_corner_only():
    """shade: a panel point next to a perpendicular solid wall gets darker; one in the open keeps the reference."""
    ys, zs = np.meshgrid(np.arange(0.0, 2.0, 0.02), np.arange(-1.0, 1.0, 0.02))
    side = np.c_[np.full(ys.size, 0.0), ys.ravel(), zs.ravel()]           # solid wall on the x = 0 plane
    p = np.array([[0.05, 1.0, 1.0], [1.5, 1.0, 1.0]])                    # panel on z = 1 (room side: -z)
    col = np.tile([0.8, 0.8, 0.8], (2, 1))
    out = wc.shade_colours(p, col, 2, -1.0, side, {"radius_m": 0.5, "strength": 0.3, "rays": 48})
    assert out[0, 0] < 0.75 and np.allclose(out[1], 0.8)


def test_keep_objects_spares_dark_clusters_in_fog_mode():
    import numpy as np
    from pipeline import floaters as fl, wall_cover as wc
    rng = np.random.default_rng(1)
    obj = rng.uniform([0.4, 0.4, 0.4], [0.5, 0.5, 0.5], (200, 3))
    fog = rng.uniform([0.0, 0.0, 0.0], [1.0, 1.0, 1.0], (50, 3))
    w = np.r_[obj, fog]; n = len(w)
    col = np.r_[np.full((200, 3), 0.1), np.full((50, 3), 0.8)]
    sc = np.r_[np.full((200, 3), 0.06), np.full((50, 3), 0.06)]      # all "big": the fog rule alone takes all
    s = fl.Scene(w, np.full(n, 0.9), sc, np.tile(np.eye(3) * 3.6e-3, (n, 1, 1)), col)
    keep, _, st = wc.wall_cover(s, np.ones(n, bool), {"min": [-1, 0, -1], "max": [2, 2, 2]},
                                {"enabled": True, "walls": False, "fog": False,
                                 "covers": [{"name": "c", "min": [-0.1, -0.1, -0.1], "max": [1.1, 1.1, 1.1],
                                             "remove": "fog", "fog_size_m": 0.04, "keep_objects": True}]},
                                log=lambda *a: None)
    assert keep[:200].all() and not keep[200:].any()


def test_remove_none_adds_panel_and_keeps_everything():
    import numpy as np
    from pipeline import floaters as fl, wall_cover as wc
    w = np.array([[0.5, 0.1, 0.5], [0.6, 0.2, 0.4]]); n = len(w)
    s = fl.Scene(w, np.full(n, 0.9), np.full((n, 3), 0.1), np.tile(np.eye(3) * 1e-2, (n, 1, 1)), np.full((n, 3), 0.8))
    keep, sheets, st = wc.wall_cover(s, np.ones(n, bool), {"min": [0, 0, 0], "max": [1, 2, 1]},
                                     {"enabled": True, "walls": False, "fog": False, "colour_rgb": [0.8, 0.8, 0.8],
                                      "covers": [{"name": "c", "min": [0, 0, 0], "max": [1, 0.3, 1], "remove": "none",
                                                  "faces": ["+x"]}]}, log=lambda *a: None)
    assert keep.all() and len(sheets) == 1 and st["covers"][0]["removed_inside"] == 0


def test_shade_is_smooth_across_the_panel():
    """blur_m (22 Nov, "dots"): sparse occluders must not leave a speckled shadow; neighbouring points differ little."""
    rng = np.random.default_rng(4)
    occ = rng.uniform([-1, 0, 0.6], [1, 2, 1.0], (300, 3))                 # sparse junk in front of the panel
    ys, xs = np.meshgrid(np.arange(0.5, 1.5, 0.02), np.arange(-0.5, 0.5, 0.02))
    p = np.c_[xs.ravel(), ys.ravel(), np.full(xs.size, 1.0)]
    col = np.tile([0.8, 0.8, 0.8], (len(p), 1))
    sh = {"radius_m": 0.5, "strength": 0.3, "rays": 24}
    rough = wc.shade_colours(p, col, 2, -1.0, occ, {**sh, "blur_m": 0})
    smooth = wc.shade_colours(p, col, 2, -1.0, occ, sh)
    step = lambda c: np.abs(np.diff(c[:, 0].reshape(xs.shape), axis=1)).mean()
    assert step(smooth) < 0.5 * step(rough)
