"""
Namma Space: give a plain ceiling a solid surface, coloured from the capture photos (the floor repaint, upside down).

A plain white ceiling has almost no texture and the phone rarely points at it, so training leaves it as a thin,
patchy layer of faint splats: from a high or upward view there are holes, dark patches and haze up there
(Room 3, 21 Nov: between the fan grills almost no opaque splats sit at the ceiling at all). This module:

  1. Lays a flat sheet of small opaque Gaussians just above the measured ceiling (S06's room box top, from the
     taped height and the measured ceiling layer), wall to wall, step_m apart. A blurry ceiling trains too high and
     takes the fans with it, so the sheet is lifted behind most of the opaque splats found up to lift_max_m above
     the measured ceiling (lift_pct): fans stay in front, holes and gaps further back are closed.
  2. Colours it from the photos the same way pipeline/floor_paint.py colours the floor: each photo that sees a
     sheet point (not hidden by opaque splats below the ceiling, ray steep enough) gives a sample, the best
     top_views are kept and their median is the colour. Unseen parts are filled from nearby painted colour,
     then from the ceiling's own median colour.
  3. Removes splats centred above the sheet inside the room footprint (they can only poke through it), keeping a
     margin to the walls so the wall tops stay.

Things hanging from the ceiling (fans, fan grills, lights) sit in front of the sheet and stay. Nothing is
painted when the photos saw too little of the ceiling (min_painted_pct): a guessed ceiling is worse than none.
Off by default; every number comes from the room's own photos and the room box.

Command for a finished run (writes a sheet file and before/after renders, does not touch publish/):
  python -m pipeline.ceiling_paint --run-dir runs/<run> --config <yaml> --out <dir>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

from pipeline import floaters as fl
from pipeline import floor as fb
from pipeline import floor_paint as fp

DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "offset_m": 0.01,            # sheet this far above the room box top (the measured ceiling), or above the lift
    "lift_pct": 90.0,            # a blurry ceiling trains too high, and fans with it (Room 3: fan blades 5-20 cm above
                                 # the measured ceiling): the sheet goes behind this share of the opaque splats found
    "lift_max_m": 0.4,           # up to this far above the measured ceiling, so fans and lights stay in front
    "lift_min_per_m2": 20.0,     # fewer opaque splats up there than this per m2 of ceiling: no lift (Room 3 v4: 1725)
    "planar_tile_m": 0.5,        # flat-ceiling check: per 0.5 m tile, the highest dense layer of opaque splats
    "planar_band_m": [0.25, 0.6],  # must lie within this far below / above the measured ceiling
    "min_planar_share": 0.6,     # in at least this share of the tiles that see a ceiling, else nothing is painted
                                 # (sloped, vaulted or stepped ceilings, atriums). Room 3 (flat, messy): 0.93
    "step_m": 0.02,              # a plain ceiling needs no 7 mm detail: 2 cm keeps it closed at a quarter of the count
    "sigma_m": 0.022,             # >= 1.1 x step: at 0.7 x step the 2 cm lattice showed as a faint grid on a plain sheet (K-720, 22 Nov)
    "thick_m": 0.002,
    "opacity": 0.99,
    "occluder_gap_m": 0.05,      # splats more than this below the sheet and more opaque than occluder_opacity hide it
    "occluder_opacity": 0.5,
    "max_occlusion": 0.5,
    "min_cos": 0.2,              # the phone looks along the room: ceiling rays are shallow, so accept flatter views
    "top_views": 6,
    "render_div": 4,
    "frame_every": 2,
    "workers": 0,
    "min_painted_pct": 20.0,     # the photos must see at least this share of the ceiling, else nothing is painted
    "remove_above": True,        # remove splats centred above the sheet inside the room footprint
    "remove_above_m": 0.03,      # starting this far above the sheet
    "remove_wall_margin_m": 0.15,  # and this far inside the walls (wall tops are drawn by splats near the wall plane)
    "clear_below_m": 0.0,        # >0: also remove the old ceiling skin this far under the sheet (inside the walls by
                                 # remove_wall_margin_m), except real objects (fans, rods, fittings: dark/coloured
                                 # clusters). Left there it fights the sheet for the same depth and shows as shifting
                                 # dots/rings (K-720 and Room 3, 22 Nov)
    "flatten": "off",            # off | on: even out big brightness patches (exposure changes) like the floor option
    "flatten_sigma_m": 0.3,
    "flatten_clip": 0.06,
    "flatten_chroma_gap": 0.04,
    "flatten_colour": "even",
    "unseen_rgb": None,          # parts no photo saw: this colour, read from one clean patch of the ceiling as the
                                 # model shows it (never an average). Default: nearby painted colour, then the median
    "uniform_rgb": None,         # set: the whole sheet in this one colour (one clean patch), no photo patches (K-720, 22 Nov)
}


def merged_config(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    out.update(cfg or {})
    return out


def footprint(w: np.ndarray, room_box: Dict[str, Any], margin_m: float) -> np.ndarray:
    """Points inside the walls by margin_m (top view)."""
    (x0, _, z0), (x1, _, z1) = room_box["min"], room_box["max"]
    return (w[:, 0] > x0 + margin_m) & (w[:, 0] < x1 - margin_m) & (w[:, 2] > z0 + margin_m) & (w[:, 2] < z1 - margin_m)


def ceiling_lift(scene: fl.Scene, keep: np.ndarray, room_box: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """How far above the measured ceiling the sheet goes: behind lift_pct of the opaque splats the model put between
    the measured ceiling and lift_max_m above it (inside the walls). 0 when there are too few per m2."""
    top = float(room_box["max"][1])
    y = scene.w[:, 1]
    up = (keep & footprint(scene.w, room_box, float(cfg["remove_wall_margin_m"])) & (scene.op > float(cfg["occluder_opacity"]))
          & (y > top) & (y < top + float(cfg["lift_max_m"])))
    (x0, _, z0), (x1, _, z1) = room_box["min"], room_box["max"]
    area = max((x1 - x0) * (z1 - z0), 1e-6)
    out: Dict[str, Any] = {"lift_m": 0.0, "lift_splats": int(up.sum()), "lift_per_m2": round(float(up.sum()) / area, 1)}
    if up.sum() < float(cfg["lift_min_per_m2"]) * area:
        return out
    p50, p90 = np.percentile(y[up], [50, float(cfg["lift_pct"])]) - top
    out.update({"lift_m": round(float(p90), 3), "lift_p50_m": round(float(p50), 3),
                "lift_at_max": bool(p90 >= float(cfg["lift_max_m"]) - 0.02)})
    return out


def planar_share(scene: fl.Scene, keep: np.ndarray, room_box: Dict[str, Any], cfg: Dict[str, Any]) -> Optional[float]:
    """Share of the ceiling tiles whose highest dense layer of opaque splats lies near the measured ceiling.
    Tiles whose highest layer is below 0.8 x the ceiling saw no ceiling and don't count. None: no tile counts."""
    top = float(room_box["max"][1])
    lo_b, hi_b = (float(v) for v in cfg["planar_band_m"])
    w = scene.w
    m = (keep & footprint(w, room_box, float(cfg["remove_wall_margin_m"])) & (scene.op > float(cfg["occluder_opacity"]))
         & (w[:, 1] > 0.6 * top) & (w[:, 1] < top + 2 * hi_b + 0.5))
    if not m.any():
        return None
    t = float(cfg["planar_tile_m"])
    ix = np.floor((w[m, 0] - room_box["min"][0]) / t).astype(np.int64)
    iz = np.floor((w[m, 2] - room_box["min"][2]) / t).astype(np.int64)
    yy = w[m, 1]
    key = ix * 100003 + iz
    bins = np.arange(0.6 * top, top + 2 * hi_b + 0.55, 0.05)
    near = total = 0
    for k in np.unique(key):
        s = key == k
        if s.sum() < 20:
            continue
        h, e = np.histogram(yy[s], bins=bins)
        ok = np.flatnonzero(h >= max(5, 0.05 * s.sum()))
        if not len(ok) or e[ok.max()] < 0.8 * top:
            continue
        total += 1
        near += int(top - lo_b <= e[ok.max()] <= top + hi_b)
    return round(near / total, 3) if total else None


def sheet_points(room_box: Dict[str, Any], cfg: Dict[str, Any], lift: float = 0.0) -> Tuple[np.ndarray, Tuple[int, int], float]:
    """Grid of sheet points over the room footprint (walls), at the ceiling + lift + offset_m."""
    (x0, _, z0), (x1, top, z1) = room_box["min"], room_box["max"]
    st = float(cfg["step_m"])
    xs = np.arange(x0 + st / 2, x1, st)
    zs = np.arange(z0 + st / 2, z1, st)
    xx, zz = np.meshgrid(xs, zs)
    y = float(top) + lift + float(cfg["offset_m"])
    return np.c_[xx.ravel(), np.full(xx.size, y), zz.ravel()], (len(zs), len(xs)), y


def paint_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """floor_paint parameters for painting the ceiling sheet."""
    return fp.merged_config({k: cfg[k] for k in ("max_occlusion", "min_cos", "top_views", "render_div", "frame_every",
                                                 "workers", "occluder_opacity")})


def sheet_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """floor.py backing parameters for the ceiling sheet (backing_rows / lite_backing_rows)."""
    return fb.merged_config({"backing_step_m": cfg["step_m"], "backing_sigma_m": cfg["sigma_m"],
                             "backing_thick_m": cfg["thick_m"], "backing_opacity": cfg["opacity"]})


def ceiling_paint(scene: fl.Scene, keep: np.ndarray, room_box: Dict[str, Any], cams: Dict[str, Any], frames: Path,
                  cfg: Optional[Dict[str, Any]] = None, log=print) -> Tuple[np.ndarray, np.ndarray, np.ndarray, Dict[str, Any]]:
    """Returns (keep without the splats above the sheet, sheet points, sheet colours, stats).
    No sheet (empty arrays, keep unchanged) when the ceiling isn't flat or the photos saw too little of it."""
    cfg = merged_config(cfg)
    planar = planar_share(scene, keep, room_box, cfg)
    lift = ceiling_lift(scene, keep, room_box, cfg)
    p, shape, y = sheet_points(room_box, cfg, lift["lift_m"])
    stats: Dict[str, Any] = {"sheet_y_m": round(y, 3), **lift, "planar_share": planar, "sheet": int(len(p)),
                             "camera_frame": cams.get("frame")}
    log(f"[ceiling_paint] measured ceiling {room_box['max'][1]:.3f} m, flat share {planar}, lift {lift}")
    if planar is None or planar < float(cfg["min_planar_share"]):
        log(f"[ceiling_paint] ceiling not flat enough for one sheet (share {planar} < {cfg['min_planar_share']}): left as it is")
        return keep, np.zeros((0, 3)), np.zeros((0, 3)), {**stats, "status": "not_planar"}
    # occluders: solid splats in front of the sheet. Fans trained above the measured ceiling must count, or their
    # blades get painted onto the ceiling (seen on the v4 try-out with the sheet at the measured ceiling)
    occ = keep & (scene.w[:, 1] < y - float(cfg["occluder_gap_m"])) & (scene.op > float(cfg["occluder_opacity"]))
    pcfg = paint_config(cfg)
    _, col, seen, _ = fp.paint_colours(scene, keep, None, cams, frames, pcfg, log, p=p, occ=occ, shape=shape)
    seen_pct = round(100 * float(seen.mean()), 1)
    stats["seen_pct"] = seen_pct
    if seen_pct < float(cfg["min_painted_pct"]):
        log(f"[ceiling_paint] photos saw only {seen_pct}% of the ceiling (< {cfg['min_painted_pct']}%): left as it is")
        return keep, np.zeros((0, 3)), np.zeros((0, 3)), {**stats, "status": "skipped_unseen"}
    final, painted = fp.finish_colours(p, col, seen, shape, np.zeros((0, 3)), np.zeros((0, 3)))
    flat = str(cfg["flatten"]).lower() == "on"
    if flat:
        final = fp.flatten_colours(final, shape, {**cfg, "paint_step_m": cfg["step_m"]})
    if cfg.get("unseen_rgb") is not None:
        final = final.copy()
        final[~np.asarray(seen, bool).ravel()] = np.asarray(cfg["unseen_rgb"], float)
    if cfg.get("uniform_rgb") is not None:   # one colour for the whole sheet, read from one clean ceiling patch (not an
        final = np.tile(np.asarray(cfg["uniform_rgb"], float), (len(final), 1))   # average); photo patches looked blotchy
    above = np.zeros(len(keep), bool)
    if cfg["remove_above"]:
        above = (keep & (scene.w[:, 1] > y + float(cfg["remove_above_m"]))
                 & footprint(scene.w, room_box, float(cfg["remove_wall_margin_m"])))
    below = np.zeros(len(keep), bool)
    clear = float(cfg.get("clear_below_m") or 0.0)
    if clear > 0:
        from pipeline import wall_cover as wc
        fpm = keep & footprint(scene.w, room_box, float(cfg["remove_wall_margin_m"]))
        near = fpm & (scene.w[:, 1] > y - 0.5)          # fans hang lower: their whole cluster decides what is an object
        obj = wc.objects(scene, near, np.asarray(room_box["min"], float), 40, 0.015)
        below = near & (scene.w[:, 1] > y - clear) & ~obj & ~above
    stats.update({"status": "painted", "painted_pct": round(100 * float(painted.mean()), 1),
                  "rgb": [round(float(v), 3) for v in np.median(final, 0)], "flattened": flat,
                  "unseen_rgb": cfg.get("unseen_rgb"), "uniform_rgb": cfg.get("uniform_rgb"),
                  "removed_above": int(above.sum()), "cleared_below": int(below.sum())})
    log(f"[ceiling_paint] sheet {len(p)} points at y {y:.3f} m, {stats['painted_pct']}% painted from photos, "
        f"colour {stats['rgb']}, {stats['removed_above']} Gaussians above it removed, {stats['cleared_below']} old skin under it")
    return keep & ~above & ~below, p, final, stats


# ---------------------------------------------------------------- finished run (try-out without a rerun)

def room_box_from_metrics(metrics: Dict[str, Any], pad_m: float) -> Dict[str, Any]:
    """S06 records the crop box (room box + pad); take the pad back off. Floor at 0."""
    lo = [v + pad_m for v in metrics["room_box_min"]]
    hi = [v - pad_m for v in metrics["room_box_max"]]
    return {"min": [lo[0], 0.0, lo[2]], "max": hi}


def main(argv: Optional[Sequence[str]] = None) -> int:
    import cv2
    ap = argparse.ArgumentParser(description="Try the ceiling repaint on a finished run (clean.ply)")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--config", default=None, help="pipeline config yaml (ceiling_paint: block, normalize.room_box_pad_m)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--set", action="append", default=[], help="override a ceiling_paint key, e.g. flatten=on")
    a = ap.parse_args(argv)
    run, out = Path(a.run_dir), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cfg: Dict[str, Any] = {}
    pad = 0.3
    if a.config:
        from pipeline.common import load_config
        conf = load_config(a.config)[0]
        cfg = dict(conf.get("ceiling_paint", {}))
        pad = float(conf.get("normalize", {}).get("room_box_pad_m", pad))
    for kv in a.set:
        k, v = kv.split("=", 1)
        cfg[k] = json.loads(v) if v[:1] in "0123456789-[{tf" and v not in ("off", "on") else v
    t = json.loads((run / "transform.json").read_text())
    m = np.array(t["world_from_splat"], float).reshape(4, 4).T
    box = room_box_from_metrics(t["metrics"], pad)
    data, names = fl.read_ply(run / "clean.ply")
    scene = fl.Scene.from_splat(data, names, m)
    ix = {n: i for i, n in enumerate(names)}
    xyz = data[:, [ix["x"], ix["y"], ix["z"]]].astype(np.float64)
    op = 1 / (1 + np.exp(-data[:, ix["opacity"]]))
    cams = fp.world_cameras(run, m, xyz[op >= 0.5])
    keep = np.ones(len(data), bool)
    keep2, p, col, stats = ceiling_paint(scene, keep, box, cams, run / "frames", cfg)
    np.savez_compressed(out / "ceiling_sheet.npz", p=p.astype(np.float32), col=col.astype(np.float32),
                        removed=np.flatnonzero(~keep2).astype(np.int32), room_box=json.dumps(box))
    (out / "ceiling_stats.json").write_text(json.dumps(stats, indent=1))
    if len(p):
        kept = fl.Scene(scene.w[keep2], scene.op[keep2], scene.sc[keep2], scene.cov[keep2], scene.col[keep2])
        after = fb.backing_scene(kept, p, col, sheet_config(merged_config(cfg)))
        (x0, _, z0), (x1, top, z1) = box["min"], box["max"]
        cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
        views = [((cx, 1.5, cz), (x0, top, cz)), ((cx, 1.5, cz), (x1, top, cz)),
                 ((x0 + 1.0, 2.2, cz), (x0 + 1.01, top + 1, cz)), ((x1 - 1.0, 2.2, z1 - 0.8), (x1, top, z1))]
        rows = []
        for e, tg in views:
            tiles = []
            for s in (scene, after):
                img, _ = fl.render(s, e, tg, (480, 360), 80.0)
                tiles.append((np.clip(img, 0, 1)[..., ::-1] * 255).astype(np.uint8))
            rows.append(np.hstack(tiles))
        cv2.imwrite(str(out / "ceiling_before_after.png"), np.vstack(rows))
    print(json.dumps(stats, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
