"""
Namma Space: join rooms into one venue with a generated corridor.

Each room keeps its own scan (or a stand-in box until it is trained). A venue config says where each
room's door is, in that room's own world frame, and the corridor path between the doors in the venue
frame (the first room's frame). This tool writes one combined scene folder the viewer opens like any
other scene:

  manifest.json  first room's manifest with the combined grid, tags and bounds
  grid.json      one walk grid across room, door, corridor, room (with height layers)
  pois.json      every room's tags, moved into the venue frame, each with metadata.room
  venue.json     extra room splats and their placement, plus the corridor and stand-in geometry
  *.spz          the first room's splats as they are; other scanned rooms as <key>-full.spz / <key>-lite.spz

Splat files are never rewritten (Hard Rule 8): a room's placement goes in venue.json and the viewer
applies it at load time. Room placements are rigid moves on the floor (turn plus shift).

Usage:
  python -m pipeline.venue compose <venue-config.json> --out <scene folder>
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from pipeline.common import sha256_file
from pipeline.validator import validate_manifest, validate_pois

BASE32 = "abcdefghijklmnopqrstuvwxyz234567"
VENUE_SCHEMA = "venue/1"
DOOR_CARVE_EXTRA_M = 0.10  # how far past the agent radius the door lane is cut into a room


def stable_id(prefix: str, *parts: str) -> str:
    """Repeatable id (prefix + 12 base32 chars) from text, so re-running keeps the same ids."""
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).digest()
    return f"{prefix}_" + "".join(BASE32[b & 31] for b in digest[:12])


def encode_bits(mask: np.ndarray) -> str:
    return base64.b64encode(np.packbits(mask.astype(np.uint8).ravel(), bitorder="big").tobytes()).decode("ascii")


def decode_bits(b64: str, shape: Tuple[int, ...]) -> np.ndarray:
    n = int(np.prod(shape))
    bits = np.unpackbits(np.frombuffer(base64.b64decode(b64), dtype=np.uint8), bitorder="big")
    return bits[:n].reshape(shape).astype(bool)


# ---------------------------------------------------------------------------------------------------
# Placement: rigid 2D move on the floor, venue = R * local + t (x, z), y unchanged
# ---------------------------------------------------------------------------------------------------

@dataclass
class Placement:
    theta: float = 0.0  # radians, turn from room frame to venue frame (x towards z positive)
    tx: float = 0.0
    tz: float = 0.0

    def to_venue(self, x, z):
        c, s = math.cos(self.theta), math.sin(self.theta)
        return c * x - s * z + self.tx, s * x + c * z + self.tz

    def to_local(self, x, z):
        c, s = math.cos(self.theta), math.sin(self.theta)
        dx, dz = x - self.tx, z - self.tz
        return c * dx + s * dz, -s * dx + c * dz

    def rotate(self, x, z):
        c, s = math.cos(self.theta), math.sin(self.theta)
        return c * x - s * z, s * x + c * z

    def mat4(self) -> List[float]:
        """Column-major 4x4 of the move (x' = c x - s z, z' = s x + c z)."""
        c, s = math.cos(self.theta), math.sin(self.theta)
        return [c, 0.0, s, 0.0, 0.0, 1.0, 0.0, 0.0, -s, 0.0, c, 0.0, self.tx, 0.0, self.tz, 1.0]


def mat4_mul(a: List[float], b: List[float]) -> List[float]:
    """a * b for column-major 4x4 lists."""
    A = np.array(a, dtype=float).reshape(4, 4).T
    B = np.array(b, dtype=float).reshape(4, 4).T
    return [float(v) for v in (A @ B).T.ravel()]


def snap_quarter_turn(theta: float) -> float:
    """Rooms come out of the pipeline with walls on the axes, so turns are almost always quarter turns."""
    q = round(theta / (math.pi / 2)) * (math.pi / 2)
    return q if abs(theta - q) < math.radians(1.0) else theta


def unit(v) -> Tuple[float, float]:
    n = math.hypot(v[0], v[1])
    if n < 1e-9:
        raise ValueError(f"direction {v} has no length")
    return v[0] / n, v[1] / n


# ---------------------------------------------------------------------------------------------------
# Rooms
# ---------------------------------------------------------------------------------------------------

@dataclass
class Door:
    x: float
    z: float
    out: Tuple[float, float]
    width_m: float
    height_m: float


@dataclass
class Room:
    key: str
    label: str
    door: Door
    placement: Placement = field(default_factory=Placement)
    # scanned room
    scene_dir: Optional[Path] = None
    manifest: Optional[Dict[str, Any]] = None
    grid: Optional[Dict[str, Any]] = None
    pois: List[Dict[str, Any]] = field(default_factory=list)
    # stand-in box (local frame: centre at 0, x along the length, z along the width)
    box: Optional[Dict[str, float]] = None
    extra_pois: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def is_scan(self) -> bool:
        return self.scene_dir is not None

    def footprint(self) -> Tuple[float, float, float, float]:
        """Inner floor rectangle in the room frame: minX, maxX, minZ, maxZ."""
        if self.box:
            L, W = self.box["length_m"], self.box["width_m"]
            return -L / 2, L / 2, -W / 2, W / 2
        b = self.manifest["bounds"]
        return b["minX"], b["maxX"], b["minZ"], b["maxZ"]

    def height(self) -> float:
        return float(self.box["height_m"]) if self.box else 3.0


def load_room(spec: Dict[str, Any], base: Path) -> Room:
    d = spec["door"]
    door = Door(float(d["x"]), float(d["z"]), unit(d["out"]), float(d["width_m"]), float(d["height_m"]))
    room = Room(key=spec["key"], label=spec["label"], door=door, extra_pois=list(spec.get("pois", [])))
    if "scene_dir" in spec:
        scene_dir = (base / spec["scene_dir"]).resolve()
        manifest = json.loads((scene_dir / "manifest.json").read_text(encoding="utf-8"))
        validate_manifest(manifest)
        room.scene_dir, room.manifest = scene_dir, manifest
        grid_id = manifest["assets"].get("grid")
        if grid_id:
            room.grid = json.loads((scene_dir / manifest["asset_table"][grid_id]["uri"]).read_text(encoding="utf-8"))
        pois_id = manifest["assets"].get("pois")
        if pois_id:
            data = json.loads((scene_dir / manifest["asset_table"][pois_id]["uri"]).read_text(encoding="utf-8"))
            room.pois = list(data.get("pois", []))
    elif "stand_in" in spec:
        room.box = {k: float(spec["stand_in"][k]) for k in ("length_m", "width_m", "height_m")}
    else:
        raise ValueError(f"room {spec['key']}: needs scene_dir (a scan) or stand_in (a box)")
    return room


def place_room_at(room: Room, door_venue: Tuple[float, float], into: Tuple[float, float]) -> None:
    """Moves the room so its door centre lands on door_venue and its outward side faces against `into`."""
    want_out = (-into[0], -into[1])
    theta = math.atan2(want_out[1], want_out[0]) - math.atan2(room.door.out[1], room.door.out[0])
    theta = snap_quarter_turn(theta)
    p = Placement(theta=theta)
    rx, rz = p.rotate(room.door.x, room.door.z)
    room.placement = Placement(theta=theta, tx=door_venue[0] - rx, tz=door_venue[1] - rz)


def footprint_venue(room: Room) -> List[float]:
    """Room floor rectangle in the venue frame as [minX, minZ, maxX, maxZ] (exact for quarter turns)."""
    x0, x1, z0, z1 = room.footprint()
    pts = [room.placement.to_venue(x, z) for x, z in ((x0, z0), (x0, z1), (x1, z0), (x1, z1))]
    xs, zs = [p[0] for p in pts], [p[1] for p in pts]
    return [round(min(xs), 3), round(min(zs), 3), round(max(xs), 3), round(max(zs), 3)]


# ---------------------------------------------------------------------------------------------------
# Corridor balcony and decor
# ---------------------------------------------------------------------------------------------------

BALCONY_VIEWS = ("jungle",)  # future: "beach", "mountains", "prp" (see docs/two-room-venue.md)


def leg_frame(a, b, toward):
    """(along, side) of venue points relative to corridor leg a -> b; side grows towards `toward`."""
    u = unit((b[0] - a[0], b[1] - a[1]))
    t = unit(toward)
    if abs(u[0] * t[0] + u[1] * t[1]) > 1e-6:
        raise ValueError("balcony.toward must be square to its corridor leg")

    def frame(x, z):
        dx, dz = x - a[0], z - a[1]
        return dx * u[0] + dz * u[1], dx * t[0] + dz * t[1]

    def point(along, side):
        return (a[0] + u[0] * along + t[0] * side, a[1] + u[1] * along + t[1] * side)

    return frame, point, u, t


def balcony_layout(cfg: Optional[Dict[str, Any]], path, corr_w: float, wall_t: float) -> Optional[Dict[str, Any]]:
    """Where the balcony goes: on corridor leg `leg`, `at` (0..1) along it, on the `toward` side."""
    if not cfg:
        return None
    view = cfg.get("view", "jungle")
    if view not in BALCONY_VIEWS:
        raise ValueError(f"balcony.view {view!r} is not built yet (have: {', '.join(BALCONY_VIEWS)})")
    leg = int(cfg.get("leg", 0))
    a, b = path[leg], path[leg + 1]
    frame, point, u, t = leg_frame(a, b, cfg["toward"])
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    at_m = float(cfg.get("at", 0.5)) * length
    w, depth, rail = float(cfg.get("width_m", 2.0)), float(cfg.get("depth_m", 1.2)), float(cfg.get("rail_m", 1.0))
    half = corr_w / 2
    outer = half + wall_t + depth
    corners = [point(at_m + s * w / 2, side) for s in (-1, 1) for side in (half, outer)]
    edge = point(at_m, outer)
    return {
        "frame": frame, "point": point, "at_m": at_m, "width_m": w, "depth_m": depth, "rail_m": rail,
        "corners": corners, "centre": point(at_m, half + wall_t + depth / 2),
        "view": {
            "kind": view,
            "edge": [round(edge[0], 3), round(edge[1], 3)],   # middle of the railing
            "facing": [round(t[0], 6), round(t[1], 6)],      # looking out
            "ground_y": float(cfg.get("ground_y_m", -6.0)),  # the corridor is on an upper floor
        },
    }


def decor_layout(corr: Dict[str, Any], bal, path, corr_w: float, wall_t: float, wall_side: Optional[float] = None) -> Dict[str, Any]:
    """Posters on the wall facing the balcony, plants at its outer corners and by the doors."""
    cfg = corr.get("decor", {})
    out: Dict[str, Any] = {"posters": [], "plants": []}
    if not bal or cfg.get("off"):
        return out
    half = corr_w / 2
    point, t = bal["point"], bal["view"]["facing"]
    for k, kind in zip((-1, 0, 1), cfg.get("posters", ["namma-space", "map", "team"])):
        x, z = point(bal["at_m"] + k * 0.9, (wall_side if wall_side is not None else -half) + 0.01)
        out["posters"].append({"kind": kind, "x": round(x, 3), "y": 1.55, "z": round(z, 3), "w": 0.6, "h": 0.85,
                               "facing": [t[0], t[1]]})
    if cfg.get("plants", True):
        outer = half + wall_t + bal["depth_m"]
        spots = [(bal["at_m"] + s * (bal["width_m"] / 2 - 0.3), outer - 0.3) for s in (-1, 1)]
        a, b = path[0], path[1]
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        spots += [(wall_t + 0.35, -half + 0.3), (length - wall_t - 0.35, -half + 0.3)]
        for along, side in spots:
            x, z = point(along, side)
            out["plants"].append({"x": round(x, 3), "z": round(z, 3), "r": 0.2})
    return out


# ---------------------------------------------------------------------------------------------------
# Raster helpers (cell centres of the venue grid)
# ---------------------------------------------------------------------------------------------------

class Raster:
    def __init__(self, origin: Tuple[float, float], cell: float, width: int, height: int):
        self.origin, self.cell, self.width, self.height = origin, cell, width, height
        cols = np.arange(width)
        rows = np.arange(height)
        self.X = origin[0] + (cols[None, :] + 0.5) * cell + np.zeros((height, 1))
        self.Z = origin[1] + (rows[:, None] + 0.5) * cell + np.zeros((1, width))

    def local(self, room: Room) -> Tuple[np.ndarray, np.ndarray]:
        return room.placement.to_local(self.X, self.Z)

    def door_frame(self, room: Room) -> Tuple[np.ndarray, np.ndarray]:
        """(along, across) of every cell relative to the room's door; along > 0 is outside the room."""
        lx, lz = self.local(room)
        dx, dz = lx - room.door.x, lz - room.door.z
        ox, oz = room.door.out
        return dx * ox + dz * oz, -dx * oz + dz * ox


def rect_mask(lx: np.ndarray, lz: np.ndarray, rect: Tuple[float, float, float, float], grow: float = 0.0) -> np.ndarray:
    x0, x1, z0, z1 = rect
    return (lx >= x0 - grow) & (lx <= x1 + grow) & (lz >= z0 - grow) & (lz <= z1 + grow)


def segment_mask(R: Raster, a, b, half_w: float) -> np.ndarray:
    """Cells within a square-ended band of half width half_w around segment a-b (ends extended by half_w)."""
    ux, uz = unit((b[0] - a[0], b[1] - a[1]))
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    dx, dz = R.X - a[0], R.Z - a[1]
    along = dx * ux + dz * uz
    across = -dx * uz + dz * ux
    return (along >= -half_w) & (along <= length + half_w) & (np.abs(across) <= half_w)


def erode(free: np.ndarray, radius_cells: float) -> np.ndarray:
    """Cells that stay free when every cell within radius_cells of a blocked cell is blocked too."""
    out = free.copy()
    r = int(math.ceil(radius_cells))
    H, W = free.shape
    blocked = np.pad(~free, r, constant_values=True)
    for di in range(-r, r + 1):
        for dj in range(-r, r + 1):
            if math.hypot(di, dj) >= radius_cells or (di == 0 and dj == 0):
                continue
            out &= ~blocked[r + di:r + di + H, r + dj:r + dj + W]
    return out


def sample_grid(grid: Dict[str, Any], lx: np.ndarray, lz: np.ndarray, layers: Optional[Dict[str, Any]]):
    """Free bits (and occupied layers resampled to `layers`) of a room grid at local points; outside = blocked."""
    gw, gh, cell = grid["width"], grid["height"], grid["cell_m"]
    col = np.floor((lx - grid["origin"][0]) / cell).astype(int)
    row = np.floor((lz - grid["origin"][1]) / cell).astype(int)
    inside = (col >= 0) & (col < gw) & (row >= 0) & (row < gh)
    c, r = np.clip(col, 0, gw - 1), np.clip(row, 0, gh - 1)
    free_src = decode_bits(grid["free_bits_b64"], (gh, gw))
    free = inside & free_src[r, c]
    occ = None
    if layers is not None:
        occ = np.ones((layers["count"],) + lx.shape, dtype=bool)
        src = grid.get("layers")
        if src:
            src_occ = decode_bits(src["occupied_bits_b64"], (src["count"], gh, gw))
            for i in range(layers["count"]):
                y = layers["y0_m"] + (i + 0.5) * layers["dy_m"]
                j = int(math.floor((y - src["y0_m"]) / src["dy_m"]))
                j = min(max(j, 0), src["count"] - 1)
                occ[i] = ~inside | src_occ[j][r, c]
        else:
            occ[:] = ~free
    return free, occ


# ---------------------------------------------------------------------------------------------------
# Geometry from masks: wall quads along mask edges, floor/ceiling rectangles
# ---------------------------------------------------------------------------------------------------

def mask_rects(mask: np.ndarray, R: Raster) -> List[List[float]]:
    """Greedy rectangles covering the mask, as [x0, z0, x1, z1] in metres."""
    rects: List[List[float]] = []
    open_runs: Dict[Tuple[int, int], int] = {}  # (c0, c1) -> start row
    H, W = mask.shape

    def runs(row: np.ndarray):
        out, c = [], 0
        while c < W:
            if row[c]:
                s = c
                while c < W and row[c]:
                    c += 1
                out.append((s, c))
            else:
                c += 1
        return out

    def close(run, r0, r1):
        c0, c1 = run
        rects.append([R.origin[0] + c0 * R.cell, R.origin[1] + r0 * R.cell, R.origin[0] + c1 * R.cell, R.origin[1] + r1 * R.cell])

    for r in range(H + 1):
        now = set(runs(mask[r])) if r < H else set()
        for run in list(open_runs):
            if run not in now:
                close(run, open_runs.pop(run), r)
        for run in now:
            open_runs.setdefault(run, r)
    return [[round(v, 4) for v in rc] for rc in rects]


def edge_walls(R: Raster, inside: np.ndarray, wall_for) -> List[List[float]]:
    """
    Wall quads on every edge between an inside cell and its neighbour. wall_for(r, c, nr, nc) returns
    a list of (y0, y1) spans to build on that edge (empty for none). Runs of equal edges are merged.
    Each wall is [ax, az, bx, bz, y0, y1]; looking from inside, a is on the left.
    """
    H, W = inside.shape
    groups: Dict[Tuple, List[int]] = {}
    for r, c in zip(*np.nonzero(inside)):
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            for span in wall_for(r, c, nr, nc):
                if dr:  # edge along x at z boundary
                    line = r if dr < 0 else r + 1
                    groups.setdefault(("z", line, dr, span), []).append(c)
                else:
                    line = c if dc < 0 else c + 1
                    groups.setdefault(("x", line, dc, span), []).append(r)
    walls: List[List[float]] = []
    ox, oz, s = R.origin[0], R.origin[1], R.cell
    for (axis, line, d, (y0, y1)), idx in groups.items():
        idx = sorted(idx)
        start = prev = idx[0]
        for k in idx[1:] + [None]:
            if k is not None and k == prev + 1:
                prev = k
                continue
            if axis == "z":
                z = oz + line * s
                a, b = (ox + start * s, z), (ox + (prev + 1) * s, z)
                if d > 0:
                    a, b = b, a
            else:
                x = ox + line * s
                a, b = (x, oz + (prev + 1) * s), (x, oz + start * s)
                if d > 0:
                    a, b = b, a
            walls.append([round(a[0], 4), round(a[1], 4), round(b[0], 4), round(b[1], 4), round(y0, 3), round(y1, 3)])
            if k is not None:
                start = prev = k
    return walls


# ---------------------------------------------------------------------------------------------------
# Compose
# ---------------------------------------------------------------------------------------------------

def compose(config_path: Path, out_dir: Path) -> Dict[str, Any]:
    config_path = Path(config_path).resolve()
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    if cfg.get("schema") != VENUE_SCHEMA:
        raise ValueError(f"venue config schema must be {VENUE_SCHEMA}")
    base = config_path.parent
    rooms = [load_room(spec, base) for spec in cfg["rooms"]]
    if len(rooms) != 2:
        raise ValueError("a venue joins exactly two rooms for now (first room, corridor, second room)")
    first, second = rooms
    if not first.is_scan:
        raise ValueError("the first room must be a scan: its manifest is the venue's base")

    scene_id = cfg["scene_id"]
    wall_t = float(cfg.get("wall_thickness_m", 0.2))
    corr = cfg["corridor"]
    corr_w, corr_h = float(corr["width_m"]), float(corr["height_m"])
    end = corr["end"]
    door_a = (first.door.x, first.door.z)  # first room frame = venue frame
    door_b = (float(end["x"]), float(end["z"]))
    place_room_at(second, door_b, unit(end["in"]))
    path = [door_a] + [tuple(map(float, p)) for p in corr.get("via", [])] + [door_b]

    grid_a = first.grid
    if grid_a is None:
        raise ValueError("the first room needs a grid.json")
    cell = float(grid_a["cell_m"])
    radius = float(grid_a["agent_radius_m"])
    layers_a = grid_a.get("layers")
    layers = {k: layers_a[k] for k in ("y0_m", "dy_m", "count")} if layers_a else None

    # Venue extent: first room's grid, second room with its walls, corridor band
    xs: List[float] = [grid_a["origin"][0], grid_a["origin"][0] + grid_a["width"] * cell]
    zs: List[float] = [grid_a["origin"][1], grid_a["origin"][1] + grid_a["height"] * cell]
    x0, x1, z0, z1 = second.footprint()
    for lx, lz in ((x0 - wall_t, z0 - wall_t), (x0 - wall_t, z1 + wall_t), (x1 + wall_t, z0 - wall_t), (x1 + wall_t, z1 + wall_t)):
        vx, vz = second.placement.to_venue(lx, lz)
        xs.append(vx)
        zs.append(vz)
    for px, pz in path:
        xs += [px - corr_w, px + corr_w]
        zs += [pz - corr_w, pz + corr_w]
    bal = balcony_layout(corr.get("balcony"), path, corr_w, wall_t)
    if bal:
        for px, pz in bal["corners"]:
            xs.append(px)
            zs.append(pz)
    origin = (math.floor(min(xs) / cell) * cell, math.floor(min(zs) / cell) * cell)
    width = int(math.ceil((max(xs) - origin[0]) / cell))
    height = int(math.ceil((max(zs) - origin[1]) / cell))
    R = Raster(origin, cell, width, height)

    # Areas
    fp, ex, door, lane, carve = {}, {}, {}, {}, {}
    for room in rooms:
        lx, lz = R.local(room)
        fp[room.key] = rect_mask(lx, lz, room.footprint())
        ex[room.key] = rect_mask(lx, lz, room.footprint(), grow=wall_t)
        along, across = R.door_frame(room)
        half = room.door.width_m / 2
        # Door passage through the wall (a little past both faces so it touches the room and the corridor)
        door[room.key] = (along >= -cell) & (along <= wall_t + cell) & (np.abs(across) <= half)
        # Walking lane through the door: as wide as the door minus the agent radius each side
        lane[room.key] = (along >= -(radius + DOOR_CARVE_EXTRA_M)) & (along <= wall_t + radius + cell) & (np.abs(across) <= half - radius)
        # Cut the room's own wall band open for flying, up to the door height
        carve[room.key] = (along >= -(radius + DOOR_CARVE_EXTRA_M)) & (along <= wall_t + cell) & (np.abs(across) <= half)
        if half - radius <= 0:
            raise ValueError(f"{room.key}: door {room.door.width_m} m is too narrow for the {radius} m agent radius")

    corridor = np.zeros((height, width), dtype=bool)
    for a, b in zip(path[:-1], path[1:]):
        corridor |= segment_mask(R, a, b, corr_w / 2)
    any_room = np.zeros_like(corridor)
    for room in rooms:
        any_room |= ex[room.key]
    corridor &= ~any_room
    doors = np.zeros_like(corridor)
    for room in rooms:
        door[room.key] &= ~corridor & ~fp[room.key]
        doors |= door[room.key]
    # Balcony: an opening in the corridor wall (gap) and the floor outside it, with a railing round it
    bal_gap = np.zeros_like(corridor)
    bal_floor = np.zeros_like(corridor)
    if bal:
        along, side = bal["frame"](R.X, R.Z)
        inband = np.abs(along - bal["at_m"]) <= bal["width_m"] / 2
        half = corr_w / 2
        bal_gap = inband & (side > half) & (side <= half + wall_t) & ~corridor
        bal_floor = inband & (side > half + wall_t) & (side <= half + wall_t + bal["depth_m"])
        if (bal_floor | bal_gap)[any_room].any():
            raise ValueError("the balcony runs into a room: move it (corridor.balcony.at) or turn it (toward)")
    balcony = bal_gap | bal_floor
    open_area = corridor | doors | balcony
    # Decor that stands on the floor (plants) blocks walking like furniture
    # The far wall sits on a cell edge: hang posters on that edge, not on the ideal line
    wall_side = None
    if bal:
        _, side = bal["frame"](R.X, R.Z)
        if corridor.any():
            wall_side = float(side[corridor].min()) - cell / 2
    decor = decor_layout(corr, bal, path, corr_w, wall_t, wall_side)
    props = np.zeros_like(corridor)
    for plant in decor["plants"]:
        props |= np.hypot(R.X - plant["x"], R.Z - plant["z"]) <= plant["r"]

    # Walk grid
    free = np.zeros_like(corridor)
    occ = np.ones((layers["count"], height, width), dtype=bool) if layers else None
    for room in rooms:
        lx, lz = R.local(room)
        region = ex[room.key] & ~open_area
        if room.is_scan:
            if room.grid is None:
                raise ValueError(f"{room.key}: a scanned room needs a grid.json")
            rf, ro = sample_grid(room.grid, lx, lz, layers)
            free[region] = rf[region]
            if occ is not None:
                occ[:, region] = ro[:, region]
        else:
            x0, x1, z0, z1 = room.footprint()
            inner = rect_mask(lx, lz, (x0 + radius, x1 - radius, z0 + radius, z1 - radius))
            free[region & inner] = True
            if occ is not None:
                below = np.array([layers["y0_m"] + (i + 1) * layers["dy_m"] <= room.height() for i in range(layers["count"])])
                inside = region & fp[room.key]
                for i in range(layers["count"]):
                    occ[i][inside] = not below[i]
    room_open = np.zeros_like(corridor)
    for room in rooms:
        room_open |= fp[room.key]
    free |= (corridor | balcony) & erode((open_area | room_open) & ~props, radius / cell)
    for room in rooms:
        free |= lane[room.key]
    if occ is not None:
        for i in range(layers["count"]):
            top = layers["y0_m"] + (i + 1) * layers["dy_m"]
            occ[i][corridor | balcony] = top > corr_h
            occ[i][props & (top <= 1.0)] = True
            for room in rooms:
                passage = door[room.key] | carve[room.key]
                occ[i][passage & (top <= room.door.height_m)] = False
                occ[i][door[room.key] & (top > room.door.height_m)] = True

    nav = {
        "schema_version": 1,
        "nav_id": stable_id("nav", scene_id, "grid"),
        "transform_scene": scene_id,
        "cell_m": cell,
        "origin": [round(origin[0], 4), round(origin[1], 4)],
        "width": width,
        "height": height,
        "agent_radius_m": radius,
        "free_bits_b64": encode_bits(free),
    }
    if layers and occ is not None:
        nav["layers"] = {**layers, "occupied_bits_b64": encode_bits(occ)}

    # Geometry: corridor walls (with door openings and lintels), floor and ceiling
    def which_door(r, c) -> Optional[Room]:
        for room in rooms:
            if door[room.key][r, c]:
                return room
        return None

    def corridor_wall(r, c, nr, nc):
        if nr < 0 or nc < 0 or nr >= height or nc >= width:
            return [(0.0, corr_h)]
        if bal_floor[r, c]:
            return []  # railing, drawn separately
        here_door = which_door(r, c)
        if open_area[nr, nc]:
            there_door = which_door(nr, nc)
            if corridor[r, c] and there_door is not None:
                return [(there_door.door.height_m, corr_h)]  # lintel over a door, seen from the corridor
            return []
        if here_door is not None and fp[here_door.key][nr, nc]:
            return []  # the room itself is behind (its scan or stand-in draws it)
        return [(0.0, corr_h if here_door is None else here_door.door.height_m)]

    geometry: Dict[str, Any] = {
        "corridor": {
            "floors": mask_rects(corridor | doors | bal_gap, R),
            "ceilings": [rc + [corr_h] for rc in mask_rects(corridor | bal_gap, R)]
            + [rc + [room.door.height_m] for room in rooms for rc in mask_rects(door[room.key], R)],
            "walls": edge_walls(R, open_area, corridor_wall),
            "height_m": corr_h,
        }
    }

    stand_ins = []
    for room in rooms:
        if room.is_scan:
            continue
        mine = fp[room.key]
        h = room.height()
        dmask = door[room.key]

        def box_wall(r, c, nr, nc, mine=mine, dmask=dmask, h=h, room=room):
            if nr < 0 or nc < 0 or nr >= height or nc >= width:
                return [(0.0, h)]
            if mine[nr, nc]:
                return []
            if dmask[nr, nc]:
                return [(room.door.height_m, h)]
            return [(0.0, h)]

        cx, cz = room.placement.to_venue(sum(room.footprint()[:2]) / 2, sum(room.footprint()[2:]) / 2)
        stand_ins.append({
            "key": room.key,
            "label": room.label,
            "floors": mask_rects(mine, R),
            "walls": edge_walls(R, mine, box_wall),
            "height_m": h,
            "label_at": [round(cx, 3), round(min(h, 2.4), 3), round(cz, 3)],
        })
    geometry["stand_ins"] = stand_ins
    if bal:
        def rail(r, c, nr, nc):
            if nr < 0 or nc < 0 or nr >= height or nc >= width or not open_area[nr, nc]:
                return [(0.0, bal["rail_m"])]
            return []
        geometry["balcony"] = {
            "floors": mask_rects(bal_floor, R),
            "rails": edge_walls(R, bal_floor, rail),
            "rail_m": bal["rail_m"],
            "view": bal["view"],
        }
    geometry["decor"] = {"posters": decor["posters"], "plants": decor["plants"]}

    # Tags: every room's, in the venue frame, with the room name; stand-in tags from the config
    pois: List[Dict[str, Any]] = []
    deg = lambda t: math.degrees(t)
    for room in rooms:
        src = [dict(p) for p in room.pois]
        for extra in room.extra_pois:
            src.append({
                "schema_version": 1,
                "poi_id": stable_id("poi", scene_id, room.key, extra["name"]),
                "scene_id": scene_id,
                "name": extra["name"],
                "category": extra.get("category", "other"),
                "position": {"x": float(extra["x"]), "y": float(extra.get("y", 1.2)), "z": float(extra["z"])},
                **({"aliases": extra["aliases"]} if extra.get("aliases") else {}),
                **({"description": extra["description"]} if extra.get("description") else {}),
            })
        for p in src:
            q = json.loads(json.dumps(p))
            q["scene_id"] = scene_id
            vx, vz = room.placement.to_venue(q["position"]["x"], q["position"]["z"])
            q["position"]["x"], q["position"]["z"] = round(vx, 3), round(vz, 3)
            if "approach" in q:
                ax, az = room.placement.to_venue(q["approach"]["x"], q["approach"]["z"])
                q["approach"] = {"x": round(ax, 3), "z": round(az, 3)}
            if "yaw_deg" in q:
                q["yaw_deg"] = int(round((q["yaw_deg"] - deg(room.placement.theta)) % 360))
            q["metadata"] = {**q.get("metadata", {}), "room": room.label}
            pois.append(q)
    if bal:
        cx, cz = bal["centre"]
        pois.append({
            "schema_version": 1, "poi_id": stable_id("poi", scene_id, "balcony"), "scene_id": scene_id,
            "name": "Balcony", "category": "facility", "aliases": ["Corridor balcony", "View"],
            "description": f"Generated corridor balcony with a cartoon {bal['view']['kind']} view (decorative, not part of a scan).",
            "position": {"x": round(cx, 3), "y": 1.2, "z": round(cz, 3)},
        })
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    poi_set = {"schema_version": 1, "scene_id": scene_id, "updated_at": now, "pois": pois}
    validate_pois(poi_set)

    # Write the scene folder
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(json.dumps(first.manifest))
    manifest["scene_id"] = scene_id
    manifest["created_at"] = now
    for kind in ("full", "lite"):
        aid = manifest["assets"].get(kind)
        if aid:
            src = first.scene_dir / manifest["asset_table"][aid]["uri"]
            shutil.copyfile(src, out_dir / manifest["asset_table"][aid]["uri"])

    def add_asset(kind: str, fname: str, data: Dict[str, Any]) -> str:
        path = out_dir / fname
        path.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
        aid = stable_id("ast", scene_id, kind)
        old = manifest["assets"].get(kind)
        if old and old != aid:
            manifest["asset_table"].pop(old, None)
        manifest["assets"][kind] = aid
        manifest["asset_table"][aid] = {
            "schema_version": 1, "asset_id": aid, "kind": kind, "format": "json",
            "uri": fname, "sha256": sha256_file(path), "bytes": path.stat().st_size,
        }
        return aid

    add_asset("grid", "grid.json", nav)
    add_asset("pois", "pois.json", poi_set)
    union = open_area | room_open
    rr, cc = np.nonzero(union)
    manifest["bounds"] = {
        "minX": round(origin[0] + cc.min() * cell, 3), "maxX": round(origin[0] + (cc.max() + 1) * cell, 3),
        "minZ": round(origin[1] + rr.min() * cell, 3), "maxZ": round(origin[1] + (rr.max() + 1) * cell, 3),
    }
    validate_manifest(manifest)
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    venue_rooms = []
    for i, room in enumerate(rooms):
        entry: Dict[str, Any] = {
            "key": room.key,
            "label": room.label,
            "kind": "scan" if room.is_scan else "stand_in",
            "placement": [round(v, 6) for v in room.placement.mat4()],
            "footprint": footprint_venue(room),
            "door": {
                "x": round(room.placement.to_venue(room.door.x, room.door.z)[0], 3),
                "z": round(room.placement.to_venue(room.door.x, room.door.z)[1], 3),
                "width_m": room.door.width_m, "height_m": room.door.height_m,
            },
        }
        if i == 0:
            entry["primary"] = True  # its splats are the manifest's own full/lite
        elif room.is_scan:
            m = room.manifest
            entry["world_from_splat"] = [round(v, 9) for v in mat4_mul(room.placement.mat4(), m["transform"]["world_from_splat"])]
            entry["splats"] = {}
            for kind in ("full", "lite"):
                aid = m["assets"].get(kind)
                if not aid:
                    continue
                asset = dict(m["asset_table"][aid])
                fname = f"{room.key}-{kind}.spz"
                shutil.copyfile(room.scene_dir / asset["uri"], out_dir / fname)
                asset["uri"] = fname
                entry["splats"][kind] = asset
        venue_rooms.append(entry)

    venue = {
        "schema": VENUE_SCHEMA,
        "scene_id": scene_id,
        "name": cfg.get("name", scene_id),
        "created_at": now,
        "rooms": venue_rooms,
        "corridor": {"path": [[round(x, 3), round(z, 3)] for x, z in path], "width_m": corr_w, "height_m": corr_h},
        "geometry": geometry,
    }
    (out_dir / "venue.json").write_text(json.dumps(venue, indent=1) + "\n", encoding="utf-8")
    return {"manifest": manifest, "grid": nav, "pois": poi_set, "venue": venue, "free": free}


def main(argv: Optional[List[str]] = None) -> None:
    ap = argparse.ArgumentParser(description="Join two rooms through a generated corridor into one scene.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compose", help="write the combined scene folder")
    c.add_argument("config", type=Path)
    c.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    res = compose(args.config, args.out)
    g, v = res["grid"], res["venue"]
    print(f"Venue {v['name']} -> {args.out}")
    print(f"  grid {g['width']} x {g['height']} cells of {g['cell_m']} m, {int(res['free'].sum())} walkable")
    print(f"  tags {len(res['pois']['pois'])}, corridor walls {len(v['geometry']['corridor']['walls'])}")
    for r in v["rooms"]:
        print(f"  {r['label']}: {r['kind']}, door at ({r['door']['x']}, {r['door']['z']})")


if __name__ == "__main__":
    main()
