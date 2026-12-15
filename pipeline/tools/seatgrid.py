"""
Seat-grid tagger (offline). Fills in one POI per seat and one per row of a block of seats from
hand-tagged corner seats plus tape measures, and writes/merges a pois.json. No viewer change.

World frame is the viewer's (three.js): y up, x/z the floor plan, right-handed. "Left" of a
direction means left for a person standing on the floor and looking that way.

Per block you give:
  first        world {x,y,z} of seat 1 in the FRONT row (hand tag). first, front_last, back_first, last
               and away_from may instead be a tag NAME ("A1", "Stage") from the --merge file.
  front_last   {x,z} of the last seat of the FRONT row (hand tag). Gives the row direction exactly.
  last         {x,y,z} of the last seat of the BACK row (hand tag).
               Give at least one of front_last / last; both is best (rows and pitches then come
               from the tags, the tape only checks them).
  back_first   {x,y,z} of the FIRST seat of the BACK row (hand tag, SOP v0.5 third corner). With
               front_last it makes the block a quadrilateral, so blocks that fan out or curve
               land right: every seat is placed by interpolating between the corners (rows need
               not be at right angles to the seats). "last" is then optional; if given it is the
               4th corner, otherwise the block is a parallelogram. Back-row last also still works
               on its own (first + front_last + last, or first + last). fit_to_tags is ignored
               here: the corners always win, the tape only checks them.
  rows, seats_per_row
  seat_pitch   seat centre to centre along a row, metres (tape, M8)
  row_pitch    row to row, metres, horizontal as seen from above (tape, M8)
  Which side the back rows are on, when the tags alone can't tell (no last, or no front_last):
  rows_side    "left" | "right" of the row direction (standing at seat 1 looking toward the last
               seat of the row), or
  away_from    {x,z} of a point in front of the block, e.g. the stage tag: rows go away from it.
               With --merge, a hand tag named "Stage" is used when neither is given.
  fit_to_tags  default true: stretch seat/row pitch so the grid lands exactly on the corner
               tags (the model's scale is never exact). Each pitch more than 5% off the tape
               value gives a warning. false = use the tape pitches as they are.
  risers       OPTIONAL list of rise (m) from each row to the next (rows-1 numbers, M7). Without it
               the height difference first.y -> last.y is split evenly. Tag mode puts every new
               tag at the same label height (1.2 m), so with tag-mode corners give risers.
  row_labels   OPTIONAL list of labels front to back; otherwise row_start ("A") counting up.
  seat_start   OPTIONAL number of seat 1 of this block (default 1), for numbering that runs on
               across blocks.
  reverse_seats OPTIONAL true when seat numbers count the other way (seat 1 = last seat of row).
  label_y      OPTIONAL metres added to every label height (default 0: tag height + risers).
  name, prefix_block (put the block name in front of every name), category, row_category.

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
from typing import Any, Dict, List, Optional, Tuple

GEN = "seatgrid"
PITCH_WARN = 0.05   # tape vs tags
FLAT_TAGS_M = 0.05  # corner tags closer than this in height carry no height information
Vec = Tuple[float, float]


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


def _unit(vx: float, vz: float) -> Vec:
    n = math.hypot(vx, vz)
    if n < 1e-9:
        raise ValueError("two corner tags are on top of each other")
    return vx / n, vz / n


def _left(u: Vec) -> Vec:
    """Left of direction u on the floor plan, y up, right-handed (three.js): up x u."""
    return u[1], -u[0]


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _side_hint(b: Dict[str, Any], stage: Optional[Dict[str, float]]) -> Tuple[Optional[int], Optional[Dict[str, float]]]:
    """(+1 left / -1 right, or None) from rows_side, and a point the rows go away from."""
    side = None
    if "rows_side" in b:
        s = str(b["rows_side"]).lower()
        if s not in ("left", "right"):
            raise ValueError(f"block '{b.get('name', '?')}': rows_side must be left or right, got {b['rows_side']!r}")
        side = 1 if s == "left" else -1
    away = b.get("away_from") or stage
    return side, away


def _pick_side(name: str, f: Dict[str, float], u: Vec, side: Optional[int], away: Optional[Dict[str, float]]) -> Vec:
    left = _left(u)
    if side is not None:
        return (left[0] * side, left[1] * side)
    if away is not None:
        k = _dot(left, (f["x"] - away["x"], f["z"] - away["z"]))
        if abs(k) < 0.05:
            raise ValueError(f"block '{name}': away_from point is in line with the front row; give rows_side")
        return left if k > 0 else (-left[0], -left[1])
    raise ValueError(f"block '{name}': can't tell which side the back rows are on; "
                     "give 'last' with 'front_last', or rows_side, or away_from (stage tag)")


def block_frame(b: Dict[str, Any], warnings: List[str], stage: Optional[Dict[str, float]] = None
                ) -> Tuple[Vec, Vec, float, float]:
    """Unit vectors u (along a row, seat 1 -> last seat) and v (toward the back rows) on the
    floor plan, and the seat and row pitch to use."""
    name = b.get("name", "?")
    f, fl, l = b["first"], b.get("front_last"), b.get("last")
    n, r = int(b["seats_per_row"]), int(b["rows"])
    sp, rp = float(b["seat_pitch"]), float(b["row_pitch"])
    fit = bool(b.get("fit_to_tags", True))
    if fl is None and l is None:
        raise ValueError(f"block '{name}': give front_last and/or last")
    if b.get("back_first") is not None:
        raise ValueError("internal: back_first blocks use quad_frame")
    side, away = _side_hint(b, stage)
    d = (l["x"] - f["x"], l["z"] - f["z"]) if l else None

    if fl is not None and n > 1:
        u = _unit(fl["x"] - f["x"], fl["z"] - f["z"])
        if d is not None and r > 1 and abs(_dot(d, _left(u))) > 0.05:
            v = _left(u) if _dot(d, _left(u)) > 0 else (-_left(u)[0], -_left(u)[1])
        elif r > 1 or side is not None or away is not None:
            v = _pick_side(name, f, u, side, away)
        else:
            v = _left(u)  # one row: the back side does not matter
    elif n == 1 or r == 1:
        # one seat per row (or one row): the two tags give the only direction there is
        g = d if d is not None else (fl["x"] - f["x"], fl["z"] - f["z"])
        if r == 1:
            u = _unit(*g)
            v = _pick_side(name, f, u, side, away) if (side is not None or away is not None) else _left(u)
        else:
            v = _unit(*g)
            u = (-v[1], v[0])  # any; there is one seat per row
    else:
        # only first + last: solve d = A*u + C*v with u, v at right angles, A:C from the tape.
        # Two mirror answers; rows_side / away_from picks one.
        a, c = (n - 1) * sp, (r - 1) * rp
        phi = math.atan2(d[1], d[0])
        cands = []
        for s in (1, -1):  # s=+1: v = left(u)
            # v = s*left(u) = s*(uz, -ux)  ->  d = R(theta) * (a, -s*c) in (x, z)
            theta = phi - math.atan2(-s * c, a)
            u = (math.cos(theta), math.sin(theta))
            lv = _left(u)
            cands.append((s, u, (lv[0] * s, lv[1] * s)))
        if side is not None:
            _, u, v = next(cnd for cnd in cands if cnd[0] == side)
        elif away is not None:
            off = (f["x"] - away["x"], f["z"] - away["z"])
            _, u, v = max(cands, key=lambda cnd: _dot(cnd[2], off))
        else:
            _pick_side(name, f, (1.0, 0.0), None, None)  # raises the "which side" error

    sp_use, rp_use = sp, rp
    if fit:
        if fl is not None and n > 1:
            sp_use = math.hypot(fl["x"] - f["x"], fl["z"] - f["z"]) / (n - 1)
        elif d is not None and n > 1:
            sp_use = _dot(d, u) / (n - 1)
        if d is not None and r > 1:
            rp_use = _dot(d, v) / (r - 1)
    for what, tape, used in (("seat pitch", sp, sp_use), ("row pitch", rp, rp_use)):
        if tape > 0 and abs(used / tape - 1) > PITCH_WARN:
            warnings.append(f"block '{name}': {what} from the corner tags is {used:.3f} m vs tape {tape:.3f} m "
                            f"({(used / tape - 1) * 100:+.0f}%); check the tags, seat counts or tape")
    if fl is not None and d is not None and n > 1 and r > 1:
        along = _dot(d, u) - (n - 1) * sp_use
        if abs(along) > max(0.5 * sp_use, 0.1):
            warnings.append(f"block '{name}': back-row last seat is {along:+.2f} m along the row from where the "
                            "front row puts it; block not a rectangle (staggered or curved rows?)")
    return u, v, sp_use, rp_use


def quad_corners(b: Dict[str, Any], warnings: List[str], stage: Optional[Dict[str, float]] = None) -> Optional[Tuple[Vec, Vec, Vec, Vec, float, float]]:
    """For a block with back_first: corners (first, front_last, back_first, back_last) on the floor
    plan plus the seat and row pitch the corners imply (checked against the tape)."""
    bf = b.get("back_first")
    if bf is None:
        return None
    name = b.get("name", "?")
    f, fl, l = b["first"], b.get("front_last"), b.get("last")
    n, r = int(b["seats_per_row"]), int(b["rows"])
    if fl is None and l is None:
        raise ValueError(f"block '{name}': back_first needs front_last or last as well")
    P = lambda t: (float(t["x"]), float(t["z"]))
    A, C = P(f), P(bf)
    if fl is not None:
        B = P(fl)
        D = P(l) if l is not None else (B[0] + C[0] - A[0], B[1] + C[1] - A[1])
    else:
        D = P(l)
        B = (D[0] + A[0] - C[0], D[1] + A[1] - C[1])
    if n > 1 and math.hypot(B[0] - A[0], B[1] - A[1]) < 1e-6 or r > 1 and math.hypot(C[0] - A[0], C[1] - A[1]) < 1e-6:
        raise ValueError(f"block '{name}': two corner tags are on top of each other")
    if n > 1 and r > 1:
        # A-B-D-C must go round the block one way; a sign change means two tags are swapped
        ring = (A, B, D, C)
        cr = [(ring[(k + 1) % 4][0] - ring[k][0]) * (ring[(k + 2) % 4][1] - ring[(k + 1) % 4][1])
              - (ring[(k + 1) % 4][1] - ring[k][1]) * (ring[(k + 2) % 4][0] - ring[(k + 1) % 4][0]) for k in range(4)]
        if not (all(x > 0 for x in cr) or all(x < 0 for x in cr)):
            raise ValueError(f"block '{name}': corner tags cross over (block is twisted); check which tag is "
                             "front_last, back_first and last")
    if stage is not None and r > 1:
        dist = lambda p: math.hypot(p[0] - stage["x"], p[1] - stage["z"])
        if dist(C) < dist(A):
            warnings.append(f"block '{name}': back_first is nearer the stage than the first seat; front and back swapped?")
    u = _unit(B[0] - A[0], B[1] - A[1]) if n > 1 else (1.0, 0.0)
    w = (C[0] - A[0], C[1] - A[1])
    sp_use = math.hypot(B[0] - A[0], B[1] - A[1]) / max(n - 1, 1)
    rp_use = abs(w[0] * u[1] - w[1] * u[0]) / max(r - 1, 1)
    sp, rp = float(b["seat_pitch"]), float(b["row_pitch"])
    for what, tape, used, cnt in (("seat pitch", sp, sp_use, n), ("row pitch", rp, rp_use, r)):
        if cnt > 1 and tape > 0 and abs(used / tape - 1) > PITCH_WARN:
            warnings.append(f"block '{name}': {what} from the corner tags is {used:.3f} m vs tape {tape:.3f} m "
                            f"({(used / tape - 1) * 100:+.0f}%); check the tags, seat counts or tape")
    return A, B, C, D, sp_use, rp_use


def _check_block(b: Dict[str, Any]) -> None:
    name = b.get("name", "?")
    for k in ("first", "rows", "seats_per_row", "seat_pitch", "row_pitch"):
        if k not in b:
            raise ValueError(f"block '{name}': missing '{k}'")
    if int(b["rows"]) < 1 or int(b["seats_per_row"]) < 1:
        raise ValueError(f"block '{name}': rows and seats_per_row must be at least 1")
    if float(b["seat_pitch"]) <= 0 or float(b["row_pitch"]) <= 0:
        raise ValueError(f"block '{name}': seat_pitch and row_pitch must be more than 0")


def block_pois(scene_id: str, b: Dict[str, Any], warnings: List[str],
               stage: Optional[Dict[str, float]] = None) -> List[Dict[str, Any]]:
    _check_block(b)
    bname = b.get("name", "?")
    n, r = int(b["seats_per_row"]), int(b["rows"])
    f, l = b["first"], b.get("last")
    quad = quad_corners(b, warnings, stage) if b.get("back_first") is not None else None
    if quad is not None:
        A, B, C, D = quad[:4]
        bfv = b["back_first"]

        def at(i: int, j: int) -> Vec:
            t, q = i / max(r - 1, 1), j / max(n - 1, 1)
            return ((1 - t) * ((1 - q) * A[0] + q * B[0]) + t * ((1 - q) * C[0] + q * D[0]),
                    (1 - t) * ((1 - q) * A[1] + q * B[1]) + t * ((1 - q) * C[1] + q * D[1]))
        dy = (bfv["y"] - f["y"]) if "y" in bfv else None
    else:
        u, v, sp, rp = block_frame(b, warnings, stage)

        def at(i: int, j: int) -> Vec:
            return (f["x"] + v[0] * rp * i + u[0] * sp * j, f["z"] + v[1] * rp * i + u[1] * sp * j)
        dy = (l["y"] - f["y"]) if l is not None and "y" in l else None
    tags_flat = dy is None or abs(dy) <= FLAT_TAGS_M
    risers = b.get("risers")
    if risers is not None:
        if len(risers) != r - 1:
            raise ValueError(f"block '{bname}': risers needs {r - 1} numbers, got {len(risers)}")
        rise = [0.0]
        for x in risers:
            rise.append(rise[-1] + float(x))
        if not tags_flat and abs(rise[-1] - dy) > 0.15:
            warnings.append(f"block '{bname}': risers add to {rise[-1]:.2f} m but tags differ by {dy:.2f} m")
    else:
        if tags_flat and r > 1:
            warnings.append(f"block '{bname}': no risers and the corner tags are at the same height, so every row "
                            "label is at the same height; give risers (M7) for a tiered block")
        rise = [(0.0 if tags_flat else dy) * i / max(r - 1, 1) for i in range(r)]
    labels = b.get("row_labels") or row_label_list(r, b.get("row_start", "A"))
    if len(labels) != r:
        raise ValueError(f"block '{bname}': row_labels has {len(labels)}, rows is {r}")
    rev = bool(b.get("reverse_seats", False))
    s0 = int(b.get("seat_start", 1))
    ly = float(b.get("label_y", 0.0))
    cat = b.get("category", "furniture")
    rcat = b.get("row_category", "other")
    prefix = (b.get("name") + " ") if b.get("name") and b.get("prefix_block", False) else ""
    out: List[Dict[str, Any]] = []
    for i in range(r):
        y = f["y"] + rise[i] + ly
        for j in range(n):
            num = s0 + ((n - 1 - j) if rev else j)
            name = f"{prefix}Row {labels[i]} Seat {num}"
            out.append({
                "schema_version": 1, "poi_id": poi_id(scene_id, name), "scene_id": scene_id, "name": name,
                "category": cat, "aliases": [f"{prefix}{labels[i]}{num}"],
                "position": {"x": round(at(i, j)[0], 3), "y": round(y, 3), "z": round(at(i, j)[1], 3)},
                "metadata": {"generated": GEN, "kind": "seat", "row": labels[i], "seat": num, "block": b.get("name", "")},
            })
        name = f"{prefix}Row {labels[i]}"
        out.append({
            "schema_version": 1, "poi_id": poi_id(scene_id, name), "scene_id": scene_id, "name": name,
            "category": rcat, "aliases": [f"{prefix}Row{labels[i]}"],
            "position": {"x": round(_mid(at, i, n)[0], 3), "y": round(y, 3), "z": round(_mid(at, i, n)[1], 3)},
            "metadata": {"generated": GEN, "kind": "row", "row": labels[i], "block": b.get("name", "")},
        })
    return out


def _mid(at, i: int, n: int) -> Vec:
    a, b = at(i, (n - 1) // 2), at(i, n // 2)
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def _dedupe(pois: List[Dict[str, Any]], scene_id: str, warnings: List[str]) -> List[Dict[str, Any]]:
    """Same seat name from two blocks is a config mistake; the same row across blocks is normal
    (row A runs through every block) and gets the block name in brackets."""
    count: Dict[str, int] = {}
    for p in pois:
        count[p["name"].lower()] = count.get(p["name"].lower(), 0) + 1
    seats = sorted({p["name"] for p in pois if count[p["name"].lower()] > 1 and p["metadata"]["kind"] == "seat"})
    if seats:
        raise ValueError(f"same seat name in two blocks: {', '.join(seats[:5])}{'...' if len(seats) > 5 else ''}; "
                         "set seat_start (numbers run on across blocks) or prefix_block")
    for p in pois:
        if count[p["name"].lower()] > 1:
            blk = p["metadata"].get("block") or "?"
            p["name"] = f"{p['name']} ({blk})"
            p["poi_id"] = poi_id(scene_id, p["name"])
            p["aliases"] = [f"{a} {blk}" for a in p.get("aliases", [])]
    return pois


def _find_stage(pois: List[Dict[str, Any]]) -> Optional[Dict[str, float]]:
    for p in pois:
        if p.get("name", "").strip().lower() == "stage":
            return p["position"]
    return None


def _resolve_tags(b: Dict[str, Any], kept: List[Dict[str, Any]]) -> Dict[str, Any]:
    """first / front_last / last / away_from may name a hand tag of the --merge file ("A1")
    instead of giving numbers, so nobody copies coordinates by hand on the day."""
    by_name: Dict[str, Dict[str, Any]] = {}
    for p in kept:
        for k in [p["name"]] + list(p.get("aliases", []) or []):
            by_name.setdefault(k.strip().lower(), p)
    out = dict(b)
    for k in ("first", "front_last", "back_first", "last", "away_from"):
        if isinstance(out.get(k), str):
            p = by_name.get(out[k].strip().lower())
            if p is None:
                raise ValueError(f"block '{b.get('name', '?')}': {k} names tag '{out[k]}', not found in the --merge file")
            out[k] = dict(p["position"])
    return out


def build(cfg: Dict[str, Any], existing: Dict[str, Any] | None = None) -> Tuple[Dict[str, Any], List[str]]:
    scene_id = cfg["scene_id"]
    warnings: List[str] = []
    kept: List[Dict[str, Any]] = []
    if existing:
        if existing.get("scene_id") not in (None, scene_id):
            raise ValueError(f"--merge file is for {existing.get('scene_id')}, grid is for {scene_id}")
        # drop earlier generated seats; keep every hand tag (corner seats stay as tagged)
        kept = [p for p in existing.get("pois", []) if p.get("metadata", {}).get("generated") != GEN]
    stage = cfg.get("away_from") or _find_stage(kept)
    new: List[Dict[str, Any]] = []
    for b in cfg["blocks"]:
        new.extend(block_pois(scene_id, _resolve_tags(b, kept), warnings, stage))
    new = _dedupe(new, scene_id, warnings)
    if kept:
        # a hand tag wins over a generated one with the same name or alias ("A1" = "Row A Seat 1")
        hand = set()
        for p in kept:
            hand.add(p["name"].strip().lower())
            hand.update(a.strip().lower() for a in p.get("aliases", []) or [])
        def clash(p: Dict[str, Any]) -> bool:
            return p["name"].lower() in hand or any(a.lower() in hand for a in p.get("aliases", []))
        skipped = [p["name"] for p in new if clash(p)]
        if skipped:
            warnings.append(f"kept hand tags, did not generate: {', '.join(skipped[:10])}{'...' if len(skipped) > 10 else ''}")
        new = [p for p in new if not clash(p)]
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
    try:
        data, warns = build(cfg, existing)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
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
