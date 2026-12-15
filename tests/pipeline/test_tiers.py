"""Stair-aware walkable map (pipeline/tiers.py) on a synthetic tiered hall (tests/fixtures/make_tiered_hall.py)."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fixtures"))
import make_tiered_hall as hall  # noqa: E402

from pipeline import grid as navgrid  # noqa: E402
from pipeline import tiers  # noqa: E402

CFG = {"cell_m": 0.05, "agent_radius_m": 0.25, "height_band_m": [0.2, 1.7], "occupied_opacity_sum": 6.0,
       "min_opacity": 0.2, "min_obstacle_m2": 0.05, "layers": {}}
START = (14.0, 1.5)


@pytest.fixture(scope="module")
def built():
    p, o = hall.make_hall()
    flat, fmeta = navgrid.build_free_mask(p, o, hall.BOUNDS, START, CFG)
    free, meta = navgrid.build_free_mask(p, o, hall.BOUNDS, START, {**CFG, "tiers": {"enabled": True}})
    return p, o, flat, fmeta, free, meta


def at(meta, grid, x, z):
    c = int(np.floor((x - meta["origin"][0]) / 0.05))
    r = int(np.floor((z - meta["origin"][1]) / 0.05))
    return bool(grid[r, c])


def test_flat_map_stops_at_the_first_rows(built):
    _, _, flat, fmeta, free, meta = built
    assert not at(fmeta, flat, 1.5, 17.0)      # top row aisle reads as a wall on the flat map
    assert at(meta, free, 1.5, 17.0)           # reachable on the tiered map


def test_every_row_reachable_via_aisle_but_no_seat_cell_is_free(built):
    _, _, _, _, free, meta = built
    for k in range(hall.ROWS):
        z = hall.Z0 + k * hall.PITCH + 0.5
        assert at(meta, free, 1.5, z), f"left aisle row {k}"
        assert at(meta, free, 18.5, z), f"right aisle row {k}"
        assert not at(meta, free, 10.0, z + 0.2), f"seat row {k} must stay blocked"


def test_stage_only_by_its_steps(built):
    _, _, _, _, free, meta = built
    assert at(meta, free, 7.0, 1.0)            # stage top reached via the side steps
    assert at(meta, free, 12.3, 1.0)           # on the steps
    # the 1 m front edge is never crossed: without the steps (cells x >= 12 removed) the stage is cut off
    sr, sc = navgrid.to_cell(14.0, 2.8, meta["origin"], 0.05)
    no_steps = free.copy()
    no_steps[:int(2.6 / 0.05) + 1, int((12.0 - meta["origin"][0]) / 0.05):] = False
    reach = tiers.step_reachable(no_steps, meta["floor_heights_m"], (sr, sc), 0.45)
    assert not at(meta, reach, 7.0, 1.0)
    assert at(meta, reach, 7.0, 2.8)           # the floor in front of the stage is still walkable


def test_heights_follow_the_tiers(built):
    _, _, _, _, free, meta = built
    h = meta["floor_heights_m"]
    for k in (0, 5, 14):
        z = hall.Z0 + k * hall.PITCH + 0.5
        c = int(np.floor((1.5 - meta["origin"][0]) / 0.05))
        r = int(np.floor((z - meta["origin"][1]) / 0.05))
        assert abs(float(h[r, c]) - hall.row_height(k)) < 0.04, k
    assert abs(float(h[int((1.0 - meta["origin"][1]) / 0.05), int((7.0 - meta["origin"][0]) / 0.05)]) - 1.0) < 0.04


def test_step_limit_cuts_the_steep_rows(built):
    _, _, _, _, free, meta = built
    sr, sc = navgrid.to_cell(*meta["grid_start_xz"], meta["origin"], 0.05)
    low = tiers.step_reachable(free, meta["floor_heights_m"], (sr, sc), 0.25)
    assert at(meta, low, 1.5, hall.Z0 + 2.5)        # early rows (risers ~0.14) still climbable
    assert not at(meta, low, 1.5, hall.Z0 + 14.5)   # top rows (riser 0.40) are not
    assert not at(meta, low, 12.3, 1.0)             # nor the 0.33 m stage step


def test_flat_parts_unchanged(built):
    _, _, flat, fmeta, free, meta = built
    # front floor strip right of the stage steps: same free cells on both maps
    a = flat[int((2.8 - fmeta["origin"][1]) / 0.05), int((14.0 - fmeta["origin"][0]) / 0.05): int((19.0 - fmeta["origin"][0]) / 0.05)]
    b = free[int((2.8 - meta["origin"][1]) / 0.05), int((14.0 - meta["origin"][0]) / 0.05): int((19.0 - meta["origin"][0]) / 0.05)]
    assert (a == b).mean() > 0.99


def test_off_by_default_is_identical(built):
    p, o, flat, fmeta, _, _ = built
    for cfg in ({**CFG, "tiers": {"enabled": False}}, {**CFG, "tiers": {}}):
        f2, m2 = navgrid.build_free_mask(p, o, hall.BOUNDS, START, cfg)
        assert navgrid.encode_free_bits(f2) == navgrid.encode_free_bits(flat)
        assert m2 == fmeta
        assert "floor_heights_m" not in m2


def test_heights_roundtrip(built):
    _, _, _, _, _, meta = built
    s = tiers.settings(CFG)
    doc = tiers.encode_heights(meta["floor_heights_m"], s)
    back = tiers.decode_heights(doc, meta["width"], meta["height"])
    h = meta["floor_heights_m"]
    both = np.isfinite(h)
    assert np.abs(back[both] - h[both]).max() <= 0.006
    assert (np.isfinite(back) == both).all()


def test_no_free_cliffs(built):
    _, _, _, _, free, meta = built
    h = np.where(np.isfinite(meta["floor_heights_m"]), meta["floor_heights_m"], 0.0)
    for dr, dc in ((1, 0), (0, 1)):
        a, b = free[:free.shape[0] - dr, :free.shape[1] - dc], free[dr:, dc:]
        d = np.abs(h[:free.shape[0] - dr, :free.shape[1] - dc] - h[dr:, dc:])
        assert not (a & b & (d > 0.45 + 1e-6)).any()


# ---- review 15 Dec: the finale settings on a realistic hall, a sparse flat room, and the floater filter

def finale_tiers_cfg():
    import yaml
    cfg = yaml.safe_load((Path(__file__).resolve().parents[2] / "pipeline" / "config" / "finale_tiers.yaml").read_text())
    return {**CFG, "tiers": cfg["grid"]["tiers"]}


@pytest.mark.parametrize("cushion", [0.45, 0.38])
def test_finale_settings_realistic_hall_rows_reachable_and_low_seats_blocked(cushion):
    """Two aisle steps per row with riser faces (most halls); a low seat cushion must not read as floor."""
    p, o = hall.make_hall(cushion=cushion, aisle_steps=2, riser_faces=True)
    free, meta = navgrid.build_free_mask(p, o, hall.BOUNDS, START, finale_tiers_cfg())
    for k in range(hall.ROWS):
        for dz in (0.25, 0.65):  # both half steps of the row
            z = hall.Z0 + k * hall.PITCH + dz
            assert at(meta, free, 1.5, z) and at(meta, free, 18.5, z), f"row {k} aisles at +{dz}"
    seat_free = [(x, k) for k in range(hall.ROWS) for x in np.arange(4.0, 16.0, 0.5)
                 for dz in (0.45, 0.55, 0.65, 0.75, 0.85) if at(meta, free, x, hall.Z0 + k + dz)]
    assert not seat_free, seat_free[:5]


def test_sparse_flat_room_same_as_flat_map():
    """A plain floor drawn by a few big Gaussians gives no floor layer per 5 cm cell; a bunk mattress at 0.45 m and
    the ceiling then were the 'lowest layers' and the tiered map lost most of the room. It must match the flat map."""
    rng = np.random.default_rng(3)
    n = 1500
    floor = np.c_[rng.uniform(0, 4, n), rng.normal(0, 0.004, n), rng.uniform(0, 6, n)]
    ceil = np.c_[rng.uniform(0, 4, 40000), np.full(40000, 2.8), rng.uniform(0, 6, 40000)]
    bunk = np.c_[rng.uniform(0.2, 1.1, 20000), rng.uniform(0.42, 0.5, 20000), rng.uniform(0.5, 2.5, 20000)]
    walls = [np.c_[np.full(8000, x), rng.uniform(0, 2.8, 8000), rng.uniform(0, 6, 8000)] for x in (0.0, 4.0)]
    walls += [np.c_[rng.uniform(0, 4, 8000), rng.uniform(0, 2.8, 8000), np.full(8000, z)] for z in (0.0, 6.0)]
    p = np.vstack([floor, ceil, bunk] + walls)
    o = np.ones(len(p))
    b = {"minX": 0.25, "maxX": 3.75, "minZ": 0.25, "maxZ": 5.75}
    flat, _ = navgrid.build_free_mask(p, o, b, (2.5, 4.0), CFG)
    free, meta = navgrid.build_free_mask(p, o, b, (2.5, 4.0), finale_tiers_cfg())
    assert flat.sum() > 1000
    assert (flat != free).sum() <= 0.01 * flat.sum()
    assert meta["tiers_flat_floor_cells"] > 0


def test_floaters_views_and_walk_fog_follow_the_tiers(built):
    """With floor_heights in grid.json the floater filter's eyes stand on each row and its walk-fog band is
    measured from each row's floor; a flat grid is unchanged."""
    from pipeline import floaters as fl
    _, _, _, _, free, meta = built
    doc = {k: meta[k] for k in ("cell_m", "origin", "width", "height", "agent_radius_m")}
    doc["free_bits_b64"] = navgrid.encode_free_bits(free)
    flat_views = fl.viewpoints(doc, 0.6, (0.6, 1.5, 6.0))
    doc["floor_heights"] = tiers.encode_heights(meta["floor_heights_m"], tiers.settings(CFG))
    views = fl.viewpoints(doc, 0.6, (0.6, 1.5, 6.0))
    assert len(views) == len(flat_views)
    lifted = [(e, f) for (e, _), (f, _) in zip(views, flat_views) if e[1] != f[1]]
    assert lifted and all(e[1] <= 6.0 for e, _ in lifted)
    # an eye over the top row (floor ~3.9 m) stands 0.6 m above that floor, not under it
    top = [e for e, _ in views if e[2] > hall.Z0 + 14.2 and abs(e[1] - (hall.row_height(14) + 0.6)) < 0.06]
    assert top
    # walk fog: a floor splat on row 5 (y = floor) is not fog; a speck 1 m above it is
    x, z = 1.5, hall.Z0 + 5.5
    hk = hall.row_height(5)

    class S:
        w = np.array([[x, hk + 0.01, z], [x, hk + 1.0, z]])
        op = np.ones(2)
        sc = np.full((2, 3), 0.01)
    rules = fl.rule_masks(S, doc, 8.0, fl.merged_config({}))
    assert list(rules["walk_fog"]) == [False, True]
