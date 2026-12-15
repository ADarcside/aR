"""
Seat-grid tagger (offline). Fills in one POI per seat and one per row of a block of seats from
two hand-tagged corner seats plus tape measures, and writes/merges a pois.json. No viewer change.

Per block you give:
  first        world {x,y,z} of seat 1 in the FRONT row (hand tag)
  last         world {x,y,z} of the last seat in the BACK row (hand tag)
  rows, seats_per_row
  seat_pitch   seat centre to centre along a row, metres
  row_pitch    row to row, metres (horizontal, as seen from above)
  front_last   OPTIONAL {x,z}: tag of the last seat of the front row. Gives the row direction
               exactly. Without it the row direction is solved from first->last and the
               seat/row pitches, and "rows_side" (left|right of the row direction, looking from
               seat 1 toward the last seat of the row) picks which of two mirror answers is used.
  risers       OPTIONAL list of rise (m) from each row to the next (rows-1 numbers); otherwise
               the height difference first.y -> last.y is split evenly.
  row_labels   OPTIONAL list of labels front to back; otherwise row_start ("A") counting up.
  reverse_seats OPTIONAL true when seat numbers count the other way (seat 1 = last seat of row).
  label_y      OPTIONAL label height above the floor tag; default: use the tag's y.

Usage:
  python -m pipeline.tools.seatgrid grid.json -o pois.json [--merge existing_pois.json]
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

GEN = "seatgrid"


def row_label_list(n: int, start: str = "A") -> List[str]:
    def to_n(s: str) -> int:
        v = 0
        for ch in s.upper():
            v = v * 26 + (ord(ch) - 64)
        return v - 1

    def to_s(v: int) -> str:
        out = ""
        v += 1
        while v:
            v, r = divmod(v - 1, 26)
            out = chr(65 + r) + out
        return out

    s0 = to_n(start)
    return [to_s(s0 + i) for i in range(n)]


def poi_id(scene_id: str, name: str) -> str:
    h = hashlib.sha256(f"{scene_id}|{name}".encode()).digest()
    return "poi_" + base64.b32encode(h).decode().lower()[:12]


def _unit(vx: float, vz: float) -> Tuple[float, float]:
    n = math.hypot(vx, vz)
    if n < 1e-9:
        raise ValueError("two corner tags are on top of each other")
    return vx / n, vz / n


def block_directions(b: Dict[str, Any], warnings: List[str]) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Returns unit vectors (u along a row, v toward the back rows) on the floor plan."""
    f, l = b["first"], b["last"]
    n, r = int(b["seats_per_row"]), int(b["rows"])
    sp, rp = float(b["seat_pitch"]), float(b["row_pitch"])
    a, c = (n - 1) * sp, (r - 1) * rp
    dx, dz = l["x"] - f["x"], l["z"] - f["z"]
    dist = math.hypot(dx, dz)
    expect = math.hypot(a, c)
    if expect > 0 and abs(dist - expect) / expect > 0.05:
        warnings.append(f"block '{b.get('name','?')}': corner distance {dist:.2f} m vs {expect:.2f} m expected from pitches "
                        f"({(dist/expect-1)*100:+.0f}%); check pitches or tags")
    if "front_last" in b:
        fl = b["front_last"]
        u = _unit(fl["x"] - f["x"], fl["z"] - f["z"])
        v = (-u[1], u[0])
        if v[0] * dx + v[1] * dz < 0:
            v = (-v[0], -v[1])
        return u, v
    if r == 1 or c == 0:
        return _unit(dx, dz), (-_unit(dx, dz)[1], _unit(dx, dz)[0])
    if n == 1 or a == 0:
        v = _unit(dx, dz)
        return (v[1], -v[0]), v
    # solve d = a*u + c*v with u,v orthonormal: v is u rotated by +90 (side=left) or -90 (side=right)
    side = 1 if str(b.get("rows_side", "left")).lower() == "left" else -1
    phi = math.atan2(dz, dx)
    # d = R(theta) * (a, side*c)
    base = math.atan2(side * c, a)
    theta = phi - base
    u = (math.cos(theta), math.sin(theta))
    v = (-side * u[1], side * u[0])
    return u, v


def block_pois(scene_id: str, b: Dict[str, Any], warnings: List[str]) -> List[Dict[str, Any]]:
    n, r = int(b["seats_per_row"]), int(b["rows"])
    sp, rp = float(b["seat_pitch"]), float(b["row_pitch"])
    f, l = b["first"], b["last"]
    u, v = block_directions(b, warnings)
    risers = b.get("risers")
    if risers is not None:
        if len(risers) != r - 1:
            raise ValueError(f"block '{b.get('name','?')}': risers needs {r - 1} numbers, got {len(risers)}")
        rise = [0.0]
        for x in risers:
            rise.append(rise[-1] + float(x))
        if abs(rise[-1] - (l["y"] - f["y"])) > 0.15:
            warnings.append(f"block '{b.get('name','?')}': risers add to {rise[-1]:.2f} m but tags differ by {l['y']-f['y']:.2f} m")
    else:
        rise = [(l["y"] - f["y"]) * i / max(r - 1, 1) for i in range(r)]
    labels = b.get("row_labels") or row_label_list(r, b.get("row_start", "A"))
    if len(labels) != r:
        raise ValueError(f"block '{b.get('name','?')}': row_labels has {len(labels)}, rows is {r}")
    rev = bool(b.get("reverse_seats", False))
    ly = float(b.get("label_y", 0.0))
    cat = b.get("category", "seat")
    prefix = (b.get("name") + " ") if b.get("name") and b.get("prefix_block", False) else ""
    out: List[Dict[str, Any]] = []
    for i in range(r):
        base_x, base_z = f["x"] + v[0] * rp * i, f["z"] + v[1] * rp * i
        y = f["y"] + rise[i] + ly
        for j in range(n):
            num = (n - j) if rev else (j + 1)
            name = f"{prefix}Row {labels[i]} Seat {num}"
            out.append({
                "schema_version": 1, "poi_id": poi_id(scene_id, name), "scene_id": scene_id, "name": name,
                "category": cat, "aliases": [f"{prefix}{labels[i]}{num}"],
                "position": {"x": round(base_x + u[0] * sp * j, 3), "y": round(y, 3), "z": round(base_z + u[1] * sp * j, 3)},
                "metadata": {"generated": GEN, "row": labels[i], "seat": num, "block": b.get("name", "")},
            })
        mid = (n - 1) / 2
        name = f"{prefix}Row {labels[i]}"
        out.append({
            "schema_version": 1, "poi_id": poi_id(scene_id, name), "scene_id": scene_id, "name": name,
            "category": "row", "aliases": [f"{prefix}Row{labels[i]}"],
            "position": {"x": round(base_x + u[0] * sp * mid, 3), "y": round(y, 3), "z": round(base_z + u[1] * sp * mid, 3)},
            "metadata": {"generated": GEN, "row": labels[i], "block": b.get("name", "")},
        })
    return out


def build(cfg: Dict[str, Any], existing: Dict[str, Any] | None = None) -> Tuple[Dict[str, Any], List[str]]:
    scene_id = cfg["scene_id"]
    warnings: List[str] = []
    new: List[Dict[str, Any]] = []
    for b in cfg["blocks"]:
        new.extend(block_pois(scene_id, b, warnings))
    kept: List[Dict[str, Any]] = []
    if existing:
        # drop earlier generated seats; keep every hand tag (corner seats stay as tagged)
        kept = [p for p in existing.get("pois", []) if p.get("metadata", {}).get("generated") != GEN]
        hand = {p["name"].lower() for p in kept}
        skipped = [p["name"] for p in new if p["name"].lower() in hand]
        if skipped:
            warnings.append(f"kept hand tags, did not generate: {', '.join(skipped[:10])}{'...' if len(skipped) > 10 else ''}")
        new = [p for p in new if p["name"].lower() not in hand]
    return {
        "schema_version": 1, "scene_id": scene_id,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pois": kept + new,
    }, warnings


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fill seat and row tags from corner seats and measures.")
    ap.add_argument("config", help="grid.json (scene_id + blocks)")
    ap.add_argument("-o", "--out", default="pois.json")
    ap.add_argument("--merge", help="existing pois.json: keep its hand tags, replace earlier generated seats")
    a = ap.parse_args(argv)
    with open(a.config, encoding="utf-8") as fh:
        cfg = json.load(fh)
    existing = None
    if a.merge:
        with open(a.merge, encoding="utf-8") as fh:
            existing = json.load(fh)
    data, warns = build(cfg, existing)
    from pipeline.validator import validate_pois
    validate_pois(data)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    for w in warns:
        print("WARN:", w, file=sys.stderr)
    print(f"wrote {a.out}: {len(data['pois'])} POIs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
