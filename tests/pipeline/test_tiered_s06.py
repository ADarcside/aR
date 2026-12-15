"""
S06 in a tiered hall (floor_mode marks_or_lowest, dims_with_marks, clip_bounds_to_dims, floaters.max_views) on the synthetic
hall of tests/pipeline/hall_run.py, and the guarantee that none of it changes a run with a shipped config.
"""

import json
from pathlib import Path

import numpy as np
import pytest

from pipeline import floaters as fl
from pipeline import normalize as nz
from pipeline.common import load_config
from pipeline.stages.s06_normalize import run_s06_normalize
from tests.fixtures import make_tiered_hall as mh
from tests.pipeline import hall_run as hr
from tests.pipeline.test_s06 import DEFAULT_CFG

CONFIG_DIR = Path(__file__).resolve().parents[2] / "pipeline" / "config"
PAD = 0.8     # finale_hall.yaml room_box_pad_m


def hall_config(tmp_path, floaters_on, max_views=24):
    text = (CONFIG_DIR / "finale_hall.yaml").read_text()
    a = text.index("\nfloaters:")
    b = text.index("\n\n", a)
    block = (f"\nfloaters:\n  enabled: {'true' if floaters_on else 'false'}\n  view_step_m: 0.6\n  max_views: {max_views}\n"
             "  heights_m: [1.5]\n  render_px: 32\n  workers: 2\n  refine: false")
    p = Path(tmp_path) / "hall_cfg.yaml"
    p.write_text(text[:a] + block + text[b:])
    return p


def world(tr):
    return np.asarray(tr["world_from_splat"]).reshape(4, 4).T


def check_hall(tr, run, pts, splat):
    m = world(tr)
    w = nz.apply(m, splat)
    front = (pts[:, 2] < 2.5) & (pts[:, 0] > 13.5) & (pts[:, 1] < 0.05)      # the front floor right of the stage, y = 0 in truth
    assert front.sum() > 1000
    assert np.abs(w[front, 1]).max() < 0.02                                     # on y = 0 +- 2 cm: not on the slope of seats
    back_rows = (pts[:, 2] > 16) & (pts[:, 1] > 3.5)
    assert w[back_rows, 1].mean() > 0.9 * mh.row_height(mh.ROWS - 1) * (m[0, 0] ** 2 + m[0, 1] ** 2 + m[0, 2] ** 2) ** 0.5 / hr.TRUE_SCALE
    # bounds inside the taped room (+ pad), and around the walk
    b = tr["bounds"]
    assert 0.8 * 20 < b["maxX"] - b["minX"] <= 20.0 + 2 * PAD and 0.8 * 18 < b["maxZ"] - b["minZ"] <= 18.0 + 2 * PAD
    s = np.load(run / "s06_sample.npz")
    cams = nz.apply(s["world_from_splat"], s["cameras"].astype(np.float64))
    assert (cams[:, 0] > b["minX"] - 0.3).all() and (cams[:, 0] < b["maxX"] + 0.3).all()
    assert (cams[:, 2] > b["minZ"] - 0.3).all() and (cams[:, 2] < b["maxZ"] + 0.3).all()
    assert tr["metrics"]["bounds_source"]["x"] in ("walls", "window")


def test_tiered_hall_with_marks(tmp_path):
    run, cap, pts, splat = hr.build_hall_run(tmp_path, splat=True)
    tr = run_s06_normalize(run, cap, hall_config(tmp_path, floaters_on=True, max_views=24))
    mt = tr["metrics"]
    assert tr["scale_method"] == "tape_pair" and tr["scale"] / nz.COLMAP_WORLD_FLIP[0, 0] == pytest.approx(hr.TRUE_SCALE, rel=0.01)
    assert mt["floor_method"] == "marks_strip" and mt["floor_tilt_vs_up_deg"] < 0.5
    assert max(mt["floor_mark_dist_m"]) < 0.03                                  # A and B within 3 cm of the floor
    assert mt["floor_rms_m"] < 0.01
    assert "room_dims_check_pct" in mt and max(mt["room_dims_check_pct"].values()) < 5   # checked, not used for the scale
    check_hall(tr, run, pts, splat)
    # the view cap held: raised step, planned views <= cap (was ~118k views in the real hall)
    fs = mt["floaters"]
    assert fs["views"] <= 24 and fs["view_step_used_m"] > 0.6 and fs["max_views"] == 24


def test_tiered_hall_without_marks_uses_lowest_cameras(tmp_path):
    run, cap, pts, splat = hr.build_hall_run(tmp_path, marks=False, splat=True)
    tr = run_s06_normalize(run, cap, hall_config(tmp_path, floaters_on=False))
    assert tr["metrics"]["floor_method"] == "lowest_cameras" and tr["metrics"]["floor_tilt_vs_up_deg"] < 0.5
    w = nz.apply(world(tr), splat)
    front = (pts[:, 2] < 2.5) & (pts[:, 0] > 13.5) & (pts[:, 1] < 0.05)
    assert np.abs(w[front, 1]).max() < 0.05                                     # still the front floor, not the slope
    b = tr["bounds"]
    assert b["maxX"] - b["minX"] <= 20.0 + 2 * PAD and b["maxZ"] - b["minZ"] <= 18.0 + 2 * PAD


# ------------------------------------------------------------------ helpers

def test_capped_step_and_views():
    free = np.ones((100, 100), bool)
    grid = {"cell_m": 0.05, "origin": [0.0, 0.0], "width": 100, "height": 100}
    with_free = {**grid, "free_bits_b64": __import__("pipeline.grid", fromlist=["x"]).encode_free_bits(free)}
    hs = (0.6, 1.5, 2.3)
    n0 = len(fl.viewpoints(with_free, 0.6, hs))
    assert fl.capped_step(with_free, 0.6, hs, 0) == 0.6                       # 0 = no cap
    assert fl.capped_step(with_free, 0.6, hs, n0 + 10) == 0.6                 # fits: unchanged
    step = fl.capped_step(with_free, 0.6, hs, n0 // 4, log=lambda *_: None)
    assert step > 0.6 and len(fl.viewpoints(with_free, step, hs)) <= n0 // 4


def test_window_bounds_and_sides():
    rng = np.random.default_rng(0)
    room = rng.uniform(0.0, 10.0, 20000)                                         # a 10 m room
    junk = rng.uniform(-30.0, -5.0, 300)                                         # far junk (a folded pass)
    path = np.linspace(1.0, 9.0, 50)
    lo, hi = nz.window_bounds(np.concatenate([room, junk]), path, 10.0)
    assert hi - lo == pytest.approx(10.0) and lo == pytest.approx(0.0, abs=0.3)
    assert nz.clip_axis_to_side((0.0, 10.4), room, path, 10.0, 8.0, 0.8)[2] == "walls"
    assert nz.clip_axis_to_side((-6.0, 10.0), room, path, 10.0, 8.0, 0.8)[2] == "window"     # walls 60% too wide
    assert nz.assign_sides(9.8, 16.2, 16.05, 9.72) == (9.72, 16.05)


def test_floor_from_two_marks_levels_a_sloped_scene():
    """A and B on a level floor; the bottom band here is a 15 degree slope that a band fit would take."""
    rng = np.random.default_rng(0)
    flat = np.c_[rng.uniform(0, 4, 4000), rng.normal(0, 0.002, 4000), rng.uniform(0, 2, 4000)]
    xs = rng.uniform(4, 12, 8000)
    slope = np.c_[xs, (xs - 4) * np.tan(np.radians(15)) + rng.normal(0, 0.002, 8000), rng.uniform(0, 8, 8000)]
    pts = np.vstack([flat, slope])
    marks = np.array([[0.5, 0.0, 1.0], [3.5, 0.0, 1.0]])
    floor, met = nz.floor_from_marks(pts, np.array([0.0, 1.0, 0.0]), marks, metres_per_unit=1.0)
    assert met["floor_method"] == "marks_strip" and met["floor_tilt_vs_up_deg"] < 0.5
    assert abs(floor["normal"][1]) > 0.999


# ------------------------------------------------------------------ nothing changes with the shipped configs

SHIPPED = sorted(p for p in CONFIG_DIR.glob("*.yaml") if p.name != "finale_hall.yaml")


def test_new_features_are_off_in_every_shipped_config():
    for cfg in SHIPPED:
        data, _ = load_config(cfg)
        assert data.get("pose_check", {}).get("gate", False) in (False, None, "off"), cfg.name
        n = data.get("normalize", {})
        assert n.get("floor_mode", "band") != "marks_or_lowest", cfg.name
        assert not n.get("dims_with_marks", False) and not n.get("clip_bounds_to_dims", False), cfg.name
        assert not data.get("floaters", {}).get("max_views", 0) and not data.get("autofix", {}).get("max_views", 0), cfg.name
        c = data.get("colmap", {})
        assert not c.get("far_match_enabled", False) and not c.get("reuse_matches", False), cfg.name


def test_finale_hall_is_finale_plus_the_hall_keys():
    base, _ = load_config(CONFIG_DIR / "finale.yaml")
    hall, _ = load_config(CONFIG_DIR / "finale_hall.yaml")
    assert hall["pose_check"]["gate"] == "fail" and hall["normalize"]["floor_mode"] == "marks_or_lowest"
    for sec in ("frames", "train", "compress", "grid", "validate"):
        assert hall[sec] == base[sec], sec           # the flat profile's numbers are untouched
