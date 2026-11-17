"""
Tests for pipeline.venue (two rooms joined through a generated corridor).
Covers:
  - stand-in second room: one grid where room A, both doors, the corridor and room B connect
  - the door lane is the door width minus the agent radius each side; walls stay solid elsewhere
  - tags of both rooms in the venue frame, with metadata.room; stand-in tags from the config
  - manifest validates, keeps the first room's splats, bounds cover both rooms; venue.json geometry
  - a scanned second room (the real model dropping in): splats copied, placement folded into world_from_splat
"""

from __future__ import annotations

import base64
import json
import math
from collections import deque
from pathlib import Path

import numpy as np
import pytest

from pipeline.validator import validate_manifest, validate_pois
from pipeline.venue import compose, decode_bits

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
CELL = 0.05
RADIUS = 0.25


def write_scene(folder: Path, scene_id: str, bounds: tuple, tags: list) -> None:
    """A small scanned room: rectangle `bounds` (minX, maxX, minZ, maxZ), grid with height layers."""
    folder.mkdir(parents=True)
    x0, x1, z0, z1 = bounds
    origin = (x0 - RADIUS, z0 - RADIUS)
    w = int(round((x1 - x0 + 2 * RADIUS) / CELL))
    h = int(round((z1 - z0 + 2 * RADIUS) / CELL))
    xs = origin[0] + (np.arange(w) + 0.5) * CELL
    zs = origin[1] + (np.arange(h) + 0.5) * CELL
    X, Z = np.meshgrid(xs, zs)
    inside = (X > x0) & (X < x1) & (Z > z0) & (Z < z1)
    free = (X > x0 + RADIUS) & (X < x1 - RADIUS) & (Z > z0 + RADIUS) & (Z < z1 - RADIUS)
    occ = np.repeat(~inside[None], 28, axis=0)
    pack = lambda m: base64.b64encode(np.packbits(m.astype(np.uint8).ravel(), bitorder="big").tobytes()).decode()
    grid = {
        "schema_version": 1, "nav_id": "nav_aaaaaaaaaaaa", "transform_scene": scene_id, "cell_m": CELL,
        "origin": [origin[0], origin[1]], "width": w, "height": h, "agent_radius_m": RADIUS,
        "free_bits_b64": pack(free),
        "layers": {"y0_m": 0.1, "dy_m": 0.1, "count": 28, "occupied_bits_b64": pack(occ)},
    }
    (folder / "grid.json").write_text(json.dumps(grid))
    (folder / "full.spz").write_bytes(b"\x1f\x8bfull-" + scene_id.encode())
    (folder / "lite.spz").write_bytes(b"\x1f\x8blite-" + scene_id.encode())
    pois = {"schema_version": 1, "scene_id": scene_id, "updated_at": "2026-11-17T00:00:00Z", "pois": [
        {"schema_version": 1, "poi_id": f"poi_{'abcdefghijkl'[:11]}{i}", "scene_id": scene_id, "name": name,
         "category": "furniture", "position": {"x": x, "y": 1.2, "z": z}, "yaw_deg": 90}
        for i, (name, x, z) in enumerate(tags, start=2)
    ]}
    validate_pois(pois)
    (folder / "pois.json").write_text(json.dumps(pois))
    m = json.loads((FIXTURES_DIR / "manifest_valid.json").read_text())
    m["scene_id"] = scene_id
    m["assets"] = {"full": "ast_fullfullfull", "lite": "ast_litelitelite", "grid": "ast_gridgridgrid", "pois": "ast_poispoispois"}
    m["asset_table"] = {
        aid: {"schema_version": 1, "asset_id": aid, "kind": kind, "format": fmt, "uri": uri,
              "sha256": "0" * 64, "bytes": (folder / uri).stat().st_size}
        for aid, kind, fmt, uri in (
            ("ast_fullfullfull", "splat_full", "spz", "full.spz"), ("ast_litelitelite", "splat_lite", "spz", "lite.spz"),
            ("ast_gridgridgrid", "grid", "json", "grid.json"), ("ast_poispoispois", "pois", "json", "pois.json"))
    }
    m["start_pose"] = {"x": (x0 + x1) / 2, "z": (z0 + z1) / 2, "yaw_deg": 0}
    m["bounds"] = {"minX": x0, "maxX": x1, "minZ": z0, "maxZ": z1}
    validate_manifest(m)
    (folder / "manifest.json").write_text(json.dumps(m))


def write_config(tmp: Path, second: dict, end: dict, via=None) -> Path:
    cfg = {
        "schema": "venue/1", "scene_id": "scn_tworoomtesta", "name": "Test venue", "wall_thickness_m": 0.23,
        "rooms": [
            {"key": "a", "label": "Room A", "scene_dir": "room_a",
             "door": {"x": -2.0, "z": 0.0, "out": [-1, 0], "width_m": 0.9, "height_m": 2.0},
             "pois": [{"name": "Room A", "category": "room", "x": 0.0, "z": 0.0}]},
            second,
        ],
        "corridor": {"width_m": 1.5, "height_m": 3.0, "via": via or [], "end": end},
    }
    path = tmp / "venue.config.json"
    path.write_text(json.dumps(cfg))
    return path


STAND_IN = {
    "key": "b", "label": "Room B", "stand_in": {"length_m": 4.76, "width_m": 1.8, "height_m": 3.04},
    "door": {"x": -2.38, "z": 0.0, "out": [-1, 0], "width_m": 0.88, "height_m": 2.0},
    "pois": [{"name": "Door", "category": "exit", "x": -2.1, "z": 0.0}],
}
# Straight 3 m corridor, the doors face each other
END_STRAIGHT = {"x": -2.0 - 0.23 - 3.0 - 0.23, "z": 0.0, "in": [-1, 0]}


@pytest.fixture
def venue_dir(tmp_path: Path) -> Path:
    write_scene(tmp_path / "room_a", "scn_roomaaaaaaaa", (-2.0, 2.0, -1.5, 1.5), [("Bed", 1.0, -1.0)])
    return tmp_path


def free_mask(grid: dict) -> np.ndarray:
    return decode_bits(grid["free_bits_b64"], (grid["height"], grid["width"]))


def cell_of(grid: dict, x: float, z: float):
    return int((z - grid["origin"][1]) / grid["cell_m"]), int((x - grid["origin"][0]) / grid["cell_m"])


def reachable(free: np.ndarray, a, b) -> bool:
    seen = np.zeros_like(free)
    q = deque([a])
    seen[a] = True
    while q:
        r, c = q.popleft()
        if (r, c) == b:
            return True
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (r + dr, c + dc)
            if 0 <= n[0] < free.shape[0] and 0 <= n[1] < free.shape[1] and free[n] and not seen[n]:
                seen[n] = True
                q.append(n)
    return False


def test_stand_in_rooms_connect_through_doors_and_corridor(venue_dir: Path):
    res = compose(write_config(venue_dir, STAND_IN, END_STRAIGHT), venue_dir / "out")
    grid = res["grid"]
    free = free_mask(grid)
    a = cell_of(grid, 0.0, 0.0)
    room_b_centre = (-2.0 - 0.23 - 3.0 - 0.23 - 2.38, 0.0)
    b = cell_of(grid, *room_b_centre)
    assert free[a] and free[b]
    assert reachable(free, a, b)
    # Corridor middle is walkable, and the corridor is 1.5 m wide: 1.5 - 2 * 0.25 = 1.0 m of walkable lane
    mid = cell_of(grid, -2.0 - 0.23 - 1.5, 0.0)
    assert free[mid]
    col = free[:, mid[1]]
    assert 0.9 <= col.sum() * CELL <= 1.1


def test_door_lane_is_door_minus_radius_and_walls_stay_solid(venue_dir: Path):
    res = compose(write_config(venue_dir, STAND_IN, END_STRAIGHT), venue_dir / "out")
    grid = res["grid"]
    free = free_mask(grid)
    # In the middle of room A's wall (x = -2.0 - 0.115) only the door lane is open: 0.9 - 0.5 = 0.4 m
    r, c = cell_of(grid, -2.115, 0.0)
    lane = free[:, c]
    assert 0.35 <= lane.sum() * CELL <= 0.45
    assert lane[r]
    assert not free[cell_of(grid, -2.115, 1.0)]
    # Height layers: the door is open below its height and closed above it
    L = grid["layers"]
    occ = decode_bits(L["occupied_bits_b64"], (L["count"], grid["height"], grid["width"]))
    assert not occ[5][r, c]                 # 0.6 m
    assert occ[25][r, c]                    # 2.6 m, over the 2.0 m door
    assert occ[5][cell_of(grid, -2.115, 1.0)]


def test_tags_moved_into_venue_frame_with_room(venue_dir: Path):
    res = compose(write_config(venue_dir, STAND_IN, END_STRAIGHT), venue_dir / "out")
    pois = {p["name"]: p for p in res["pois"]["pois"]}
    assert set(pois) == {"Bed", "Room A", "Door"}
    assert pois["Bed"]["metadata"]["room"] == "Room A"
    assert pois["Bed"]["position"]["x"] == pytest.approx(1.0)  # first room is the venue frame
    door = pois["Door"]
    assert door["metadata"]["room"] == "Room B"
    # Room B is turned half way round: its local x = -2.1 lands just inside its door, west of the corridor
    assert door["position"]["x"] == pytest.approx(END_STRAIGHT["x"] - 0.28, abs=1e-3)
    assert all(p["scene_id"] == "scn_tworoomtesta" for p in res["pois"]["pois"])
    validate_pois(res["pois"])


def test_manifest_and_venue_files(venue_dir: Path):
    out = venue_dir / "out"
    compose(write_config(venue_dir, STAND_IN, END_STRAIGHT), out)
    m = json.loads((out / "manifest.json").read_text())
    validate_manifest(m)
    assert m["scene_id"] == "scn_tworoomtesta"
    assert (out / "full.spz").read_bytes() == (venue_dir / "room_a" / "full.spz").read_bytes()
    assert m["bounds"]["maxX"] >= 2.0 and m["bounds"]["minX"] <= END_STRAIGHT["x"] - 4.76 + CELL
    v = json.loads((out / "venue.json").read_text())
    assert v["schema"] == "venue/1" and v["scene_id"] == m["scene_id"]
    kinds = [r["kind"] for r in v["rooms"]]
    assert kinds == ["scan", "stand_in"] and v["rooms"][0]["primary"]
    fp_b = v["rooms"][1]["footprint"]
    assert fp_b[2] == pytest.approx(END_STRAIGHT["x"]) and fp_b[2] - fp_b[0] == pytest.approx(4.76)
    corridor = v["geometry"]["corridor"]
    assert corridor["walls"] and corridor["floors"] and corridor["ceilings"]
    # A lintel over each door, seen from the corridor
    lintels = [w for w in corridor["walls"] if w[4] == pytest.approx(2.0) and w[5] == pytest.approx(3.0)]
    assert len(lintels) == 2
    assert len(v["geometry"]["stand_ins"]) == 1
    # Re-running gives the same ids
    again = compose(write_config(venue_dir, STAND_IN, END_STRAIGHT), venue_dir / "out2")
    assert again["manifest"]["assets"] == m["assets"]


def test_scanned_second_room_drops_in(venue_dir: Path):
    write_scene(venue_dir / "room_b", "scn_roombbbbbbbb", (-1.0, 1.0, -2.0, 2.0), [("Desk", 0.5, 1.5)])
    second = {"key": "b", "label": "Room B", "scene_dir": "room_b",
              "door": {"x": 0.0, "z": -2.0, "out": [0, -1], "width_m": 0.88, "height_m": 2.0}}
    out = venue_dir / "out"
    res = compose(write_config(venue_dir, second, END_STRAIGHT), out)
    v = res["venue"]
    room_b = v["rooms"][1]
    assert room_b["kind"] == "scan"
    assert (out / "b-full.spz").exists() and (out / "b-lite.spz").exists()
    assert room_b["splats"]["full"]["uri"] == "b-full.spz"
    # Door out -z must face +x (back along the corridor): a quarter turn
    P = np.array(room_b["placement"]).reshape(4, 4).T
    W = np.array(room_b["world_from_splat"]).reshape(4, 4).T
    assert np.allclose(W, P)  # fixture world_from_splat is identity
    assert math.isclose(abs(P[0, 0]), 0.0, abs_tol=1e-9)
    door = P @ np.array([0.0, 0.0, -2.0, 1.0])
    assert door[0] == pytest.approx(END_STRAIGHT["x"]) and door[2] == pytest.approx(0.0, abs=1e-9)
    grid = res["grid"]
    free = free_mask(grid)
    desk = next(p for p in res["pois"]["pois"] if p["name"] == "Desk")
    assert reachable(free, cell_of(grid, 0.0, 0.0), cell_of(grid, desk["position"]["x"], desk["position"]["z"]))
    assert v["geometry"]["stand_ins"] == []


BALCONY = {"leg": 0, "at": 0.5, "toward": [0, 1], "width_m": 2.0, "depth_m": 1.2, "rail_m": 1.0, "view": "jungle"}


def balcony_config(tmp: Path, **changes) -> Path:
    path = write_config(tmp, STAND_IN, END_STRAIGHT)
    cfg = json.loads(path.read_text())
    cfg["corridor"]["balcony"] = {**BALCONY, **changes}
    path.write_text(json.dumps(cfg))
    return path


def test_balcony_is_walkable_with_railing_view_and_tag(venue_dir: Path):
    res = compose(balcony_config(venue_dir), venue_dir / "out")
    grid, v = res["grid"], res["venue"]
    free = free_mask(grid)
    # Corridor runs x -2.23 .. -5.23 at z 0 (half width 0.75); the balcony juts out on +z past the 0.23 m wall
    mid_x = (-2.0 + END_STRAIGHT["x"]) / 2
    on_balcony = cell_of(grid, mid_x, 0.75 + 0.23 + 0.6)
    assert free[on_balcony]
    assert reachable(free, cell_of(grid, 0.0, 0.0), on_balcony)
    # Not walkable within the agent radius of the railing, nor past it
    assert not free[cell_of(grid, mid_x, 0.75 + 0.23 + 1.2 - 0.1)]
    past = cell_of(grid, mid_x, 0.75 + 0.23 + 1.2 + 0.3)
    assert past[0] >= grid["height"] or not free[past]  # off the grid counts as blocked
    b = v["geometry"]["balcony"]
    assert b["view"]["kind"] == "jungle" and b["view"]["facing"] == [0.0, 1.0]
    assert len(b["rails"]) == 3 and all(r[5] == 1.0 for r in b["rails"])
    tag = next(p for p in res["pois"]["pois"] if p["name"] == "Balcony")
    assert "metadata" not in tag  # belongs to no room, so its name never gets a room prefix
    decor = v["geometry"]["decor"]
    assert [p["kind"] for p in decor["posters"]] == ["namma-space", "map", "team"]
    assert len(decor["plants"]) == 4
    # Plants block walking where they stand
    plant = decor["plants"][0]
    assert not free[cell_of(grid, plant["x"], plant["z"])]


def test_balcony_rejects_unbuilt_view_and_rooms_in_the_way(venue_dir: Path):
    with pytest.raises(ValueError, match="not built yet"):
        compose(balcony_config(venue_dir, view="beach"), venue_dir / "out")
    with pytest.raises(ValueError, match="square"):
        compose(balcony_config(venue_dir, toward=[1, 1]), venue_dir / "out")
    with pytest.raises(ValueError, match="runs into a room"):
        compose(balcony_config(venue_dir, at=0.05, width_m=1.0), venue_dir / "out")
