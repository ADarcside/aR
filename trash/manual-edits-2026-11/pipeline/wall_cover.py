"""
Namma Space: close see-through walls, clear wall fog, and cover openings picked in the room config.

A wall corner the phone barely saw trains as a cloud of large, opaque, blurry Gaussians in front of a thin,
see-through wall (Room 3, 21 Nov: the door end, 1,305 of the room's 1,332 Gaussians larger than 8 cm sit there).
This module, run in S06 after the floor and ceiling sheets:

  1. Lays a flat sheet of small opaque Gaussians just behind each of the four walls of S06's room box, floor to
     ceiling, in one even colour per wall: the median photo colour of that wall (pipeline/floor_paint.py sampling,
     furniture in front masked out). A wall the photos barely saw takes the median of all walls. Without photos
     the splats' own colour is used (darker than the photos: wall splats carry part of their colour in SH). Where the wall is solid the sheet is hidden behind it; where it
     is thin or foggy the sheet shows as plain wall. Wall tiles with solid content behind the wall plane (windows,
     open doors, a corridor) or with detail in the photos (window bars, frames: luminance spread) get no sheet, so
     what is seen there stays.
  2. Removes "fog": Gaussians larger than fog_size_m (largest axis) centred inside the room within fog_band_m of a
     wall, above fog_min_y_m. Furniture and wall detail train as small Gaussians; the sheet closes what is behind.
  3. Covers: boxes listed in the config (`covers:`), e.g. an open loft gap or a vent opening that trained as spikes.
     Gaussians inside the box (all of them, only the fog, or only needle-like streaks) are removed and each listed
     face gets a flat panel, in colour_rgb (a clean patch of wall as the model shows it) or else the walls' colour.
     A box top of "ceiling" means up to the ceiling sheet. Steps 1 and 2 can be switched off (walls/fog: false) to
     touch only the covers.

Off by default. Every number comes from the room box and the room's own splats; covers are per room config.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from pipeline import floaters as fl
from pipeline import floor as fb

DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "walls": True,                # sheet behind the four walls
    "offset_m": 0.01,             # sheet this far outside the wall plane
    "step_m": 0.02,
    "sigma_m": 0.022,             # >= 1.1 x step: at 0.7 x step the 2 cm lattice showed as a faint grid on a plain sheet (K-720, 22 Nov)
    "thick_m": 0.002,
    "opacity": 0.99,
    "tile_m": 0.3,                # wall tiles for the opening check
    "opening_band_m": [0.08, 1.5],  # solid content this far behind the wall plane marks an opening
    "opening_min_per_m2": 300.0,  # opaque Gaussians per m2 of wall tile (Room 3 window tiles: 450-1100)
    "solid_opacity": 0.5,
    "colour_band_m": 0.05,        # wall surface: within this of the plane, for the colour
    "colour_heights": [0.3, 0.9],  # share of the wall height used for the colour (skirting and ceiling edge left out)
    "one_colour": False,          # true: every wall gets the median of all walls (one cream), not its own
    "colour_min_samples": 500,    # splat-colour fallback (no photos)
    "colour_step_m": 0.1,         # photo colour: sample the wall every 10 cm (one even colour needs no detail)
    "detail_spread": 0.2,         # wall tiles whose photo luminance spreads this much (p90-p10) are windows, bars or
    "detail_min_points": 4,       # pictures (from at least this many seen points): no sheet, no fog removal there
    "detail_bright_gap": 0.1,     # and their brightest points (p90) at least this far above the wall median (glass)
    "colour_min_seen": 50,        # sample points the photos must see, else the median of all walls
    "occluder_gap_m": 0.05,       # solid Gaussians this far in front of the wall hide it from a photo (furniture)
    "max_occlusion": 0.5,
    "min_cos": 0.2,
    "top_views": 6,
    "render_div": 4,
    "frame_every": 4,
    "workers": 0,
    "fog": True,
    "fog_size_m": 0.08,
    "fog_band_m": 1.2,
    "fog_min_y_m": 0.3,
    "fog_keep_plane_m": 0.05,     # Gaussians centred within this of a wall plane are the wall itself: kept
    "covers": [],                 # [{name, min: [x, y, z], max: [x, y|"ceiling", z], faces: ["-x", "+z", ...],
                                  #   remove: all | fog | needles | pale | all_but_objects (keep: [{min, max}]),
                                  #   clear_front_m;
                                  #   texture_from: {min, max} clean patch whose pattern fills only the holes; fog_size_m, fog_max_opacity,
                                  #   needle_min_m, needle_ratio override the defaults per cover}]
    "colour_rgb": None,           # fixed colour for cover panels (a clean wall as the model shows it); default: walls
    "fog_max_opacity": 0.0,       # remove: fog also takes Gaussians fainter than this (0 = size only); per cover too
    "needle_min_m": 0.04,         # remove: needles = Gaussians longer than this and needle_ratio x their middle axis
    "needle_ratio": 5.0,
    "speckle_cluster": 0,         # per cover: > 0 also removes loose specks in the box, i.e. Gaussians in 2 cm-voxel clusters
    "speckle_voxel_m": 0.02,      # with fewer than this many Gaussians (the ladder, bucket, broom are clusters of 100s);
    "speckle_plane_m": 0.03,      # Gaussians within this of a listed face plane are the wall itself and always stay
    "pale_min_lum": 0.45,         # remove: pale = light, unsaturated Gaussians (white blotches/haze); coloured or dark
    "pale_max_chroma": 0.25,      # things (a brown frame, a red bucket) stay
    "object_min_cluster": 40,     # remove: all_but_objects keeps 2 cm-voxel clusters of this many dark or coloured
    "object_keep_m": 0.015,       # solid Gaussians (a ladder, a bucket) plus anything this close to them
    "hole_m": 0.03,               # texture_from panels: points within this (in plane) of a solid Gaussian are not holes
    "clear_front_m": 0.1,
}

FACES = {"-x": (0, 0), "+x": (0, 1), "-y": (1, 0), "+y": (1, 1), "-z": (2, 0), "+z": (2, 1)}


def merged_config(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    out.update(cfg or {})
    return out


def sheet_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """floor.py backing parameters for the wall sheets and cover panels."""
    return fb.merged_config({"backing_step_m": cfg["step_m"], "backing_sigma_m": cfg["sigma_m"],
                             "backing_thick_m": cfg["thick_m"], "backing_opacity": cfg["opacity"]})


def walls(room_box: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The four walls of the room box: normal axis, plane coordinate, outward sign, along-wall axis and range."""
    (x0, _, z0), (x1, _, z1) = room_box["min"], room_box["max"]
    return [{"name": "x0", "axis": 0, "at": x0, "out": -1, "u": 2, "lo": z0, "hi": z1},
            {"name": "x1", "axis": 0, "at": x1, "out": 1, "u": 2, "lo": z0, "hi": z1},
            {"name": "z0", "axis": 2, "at": z0, "out": -1, "u": 0, "lo": x0, "hi": x1},
            {"name": "z1", "axis": 2, "at": z1, "out": 1, "u": 0, "lo": x0, "hi": x1}]


def inside_depth(w: np.ndarray, wall: Dict[str, Any]) -> np.ndarray:
    """Signed distance into the room from the wall plane (negative: behind the wall)."""
    return (wall["at"] - w[:, wall["axis"]]) * wall["out"]


def wall_tiles(scene: fl.Scene, keep: np.ndarray, wall: Dict[str, Any], top: float, cfg: Dict[str, Any]):
    """(opening mask per tile [ny, nu], tile size, surface colour samples) for one wall."""
    w = scene.w
    t = float(cfg["tile_m"])
    nu = max(1, int(np.ceil((wall["hi"] - wall["lo"]) / t)))
    ny = max(1, int(np.ceil(top / t)))
    d = inside_depth(w, wall)
    u = w[:, wall["u"]]
    on = keep & (u > wall["lo"]) & (u < wall["hi"]) & (w[:, 1] > 0) & (w[:, 1] < top)
    solid = scene.op > float(cfg["solid_opacity"])
    iu = np.clip(((u - wall["lo"]) / t).astype(np.int64), 0, nu - 1)
    iy = np.clip((w[:, 1] / t).astype(np.int64), 0, ny - 1)
    b0, b1 = (float(v) for v in cfg["opening_band_m"])
    behind = on & solid & (-d > b0) & (-d < b1)
    cnt = np.zeros((ny, nu))
    np.add.at(cnt, (iy[behind], iu[behind]), 1)
    opening = cnt >= float(cfg["opening_min_per_m2"]) * t * t
    h0, h1 = (float(v) * top for v in cfg["colour_heights"])
    surf = on & solid & (np.abs(d) < float(cfg["colour_band_m"])) & (w[:, 1] > h0) & (w[:, 1] < h1)
    surf &= ~opening[iy, iu]
    return opening, t, scene.col[surf]


def plane_grid(axis: int, at: float, ranges: Dict[int, Tuple[float, float]], step: float) -> Tuple[np.ndarray, Tuple[int, int]]:
    """Points on the plane world[axis] = at, over the two other axes' ranges, step apart. Shape (n_second, n_first)."""
    a, b = sorted(ranges)
    ua = np.arange(ranges[a][0] + step / 2, ranges[a][1], step)
    ub = np.arange(ranges[b][0] + step / 2, ranges[b][1], step)
    ga, gb = np.meshgrid(ua, ub)
    p = np.zeros((ga.size, 3))
    p[:, a], p[:, b], p[:, axis] = ga.ravel(), gb.ravel(), at
    return p, (len(ub), len(ua))


def photo_colour(scene: fl.Scene, keep: np.ndarray, wall: Dict[str, Any], opening: np.ndarray, t: float, top: float,
                 cams: Dict[str, Any], frames, cfg: Dict[str, Any], log=print) -> Tuple[np.ndarray, np.ndarray]:
    """Photo colour of one wall from coarse points on the wall plane (structural openings and furniture left out).
    Returns (colour samples [k, 3] within colour_heights, detail tiles [ny, nu]: tiles where the photos show detail
    (windows, bars, frames), which get no sheet and keep their Gaussians)."""
    from pipeline import floor_paint as fp
    h0, h1 = (float(v) * top for v in cfg["colour_heights"])
    p, _ = plane_grid(wall["axis"], wall["at"], {wall["u"]: (wall["lo"], wall["hi"]), 1: (0.0, top)},
                      float(cfg["colour_step_m"]))
    iu = np.clip(((p[:, wall["u"]] - wall["lo"]) / t).astype(np.int64), 0, opening.shape[1] - 1)
    iy = np.clip((p[:, 1] / t).astype(np.int64), 0, opening.shape[0] - 1)
    ok = ~opening[iy, iu]
    p, iu, iy = p[ok], iu[ok], iy[ok]
    bright = np.zeros_like(opening)
    if not len(p):
        return np.zeros((0, 3)), bright
    # furniture hides the wall; fog and window glare (large Gaussians) don't count
    occ = (keep & (scene.op > float(cfg["solid_opacity"])) & (inside_depth(scene.w, wall) > float(cfg["occluder_gap_m"]))
           & (scene.sc.max(1) <= float(cfg["fog_size_m"])))
    pcfg = fp.merged_config({**{k: cfg[k] for k in ("max_occlusion", "min_cos", "top_views", "render_div",
                                                    "frame_every", "workers")},
                             "occluder_opacity": cfg["solid_opacity"], "normal_axis": wall["axis"]})
    _, col, seen, _ = fp.paint_colours(scene, keep, None, cams, frames, pcfg, log, p=p, occ=occ, shape=(1, len(p)))
    band = seen & (p[:, 1] > h0) & (p[:, 1] < h1)
    if seen.any():
        # windows, bars, frames and pictures have detail in the photos (bright glass next to dark bars); a plain wall,
        # lit or not, is even. Room 3 (21 Nov): plain wall and the fogged door corner p90-p10 <= 0.06, windows
        # 0.25-0.88. Brightness alone does not work (the lit corner is as bright as a frosted window)
        lum = col @ np.array([0.299, 0.587, 0.114])
        ref = float(np.median(lum[band])) if band.any() else float(np.median(lum[seen]))
        key = iy * opening.shape[1] + iu
        textured = np.zeros_like(opening)
        for k in np.unique(key[seen]):
            sel = seen & (key == k)
            if sel.sum() < int(cfg["detail_min_points"]):
                continue
            lo_, hi_ = np.percentile(lum[sel], [10, 90])
            # and some bright glass: a duvet or clothes in front of the wall are textured but not bright
            if hi_ - lo_ >= float(cfg["detail_spread"]):
                textured[k // opening.shape[1], k % opening.shape[1]] = True
                if hi_ >= ref + float(cfg["detail_bright_gap"]):
                    bright[k // opening.shape[1], k % opening.shape[1]] = True
        # a textured tile right above or below a window tile is the same window (Room 3: the top half of the high
        # window is seen darker than the wall, with bars)
        near = np.zeros_like(bright)
        near[1:] |= bright[:-1]; near[:-1] |= bright[1:]
        bright |= textured & near
        grown = bright.copy()                                    # one tile of frame each side (not above/below:
        grown[:, 1:] |= bright[:, :-1]; grown[:, :-1] |= bright[:, 1:]   # a high window would spill onto the wall)
        bright = grown
        band &= ~bright[iy, iu]
    return col[band], bright


def wall_cover(scene: fl.Scene, keep: np.ndarray, room_box: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None,
               top_y: Optional[float] = None, cams: Optional[Dict[str, Any]] = None, frames=None, log=print) -> Tuple[np.ndarray, List[Tuple[np.ndarray, np.ndarray, int]], Dict[str, Any]]:
    """Returns (keep without the fog and cover contents, [(points, colours, thin axis)], stats).
    top_y: height the wall sheets reach (the ceiling sheet when there is one), default the room box top."""
    cfg = merged_config(cfg)
    top = float(top_y if top_y is not None else room_box["max"][1])
    st = float(cfg["step_m"])
    w = scene.w
    ws = walls(room_box)
    tiles = {wl["name"]: wall_tiles(scene, keep, wl, top, cfg) for wl in ws}
    detail_tiles: Dict[str, int] = {}
    use_photos = cams is not None and frames is not None and len(cams.get("cams", {}))
    need = 1 if use_photos else int(cfg["colour_min_samples"])
    if use_photos:
        painted = {}
        for wl in ws:
            o, t, _ = tiles[wl["name"]]
            col, bright = photo_colour(scene, keep, wl, o, t, top, cams, frames, cfg, log)
            painted[wl["name"]] = (o | bright, t, col)
            detail_tiles[wl["name"]] = int(bright.sum())
        tiles = painted
        need = int(cfg["colour_min_seen"])
    samples = [s for (_, _, s) in tiles.values() if len(s)]
    allcol = np.median(np.concatenate(samples), 0) if samples else np.array([0.8, 0.8, 0.8])
    stats: Dict[str, Any] = {"top_y_m": round(top, 3), "colour_from": "photos" if use_photos else "splats",
                             "rgb_all": [round(float(v), 3) for v in allcol], "walls": {}}
    sheets: List[Tuple[np.ndarray, np.ndarray, int]] = []
    if cfg["walls"]:
        for wl in ws:
            opening, t, s = tiles[wl["name"]]
            col = np.median(s, 0) if len(s) >= need and not cfg["one_colour"] else allcol
            at = wl["at"] + wl["out"] * float(cfg["offset_m"])
            p, _ = plane_grid(wl["axis"], at, {wl["u"]: (wl["lo"], wl["hi"]), 1: (0.0, top)}, st)
            iu = np.clip(((p[:, wl["u"]] - wl["lo"]) / t).astype(np.int64), 0, opening.shape[1] - 1)
            iy = np.clip((p[:, 1] / t).astype(np.int64), 0, opening.shape[0] - 1)
            p = p[~opening[iy, iu]]
            sheets.append((p, np.tile(col, (len(p), 1)), wl["axis"]))
            stats["walls"][wl["name"]] = {"rgb": [round(float(v), 3) for v in col], "samples": int(len(s)),
                                          "opening_tiles": int(opening.sum()),
                                          "detail_tiles": detail_tiles.get(wl["name"], 0), "sheet": int(len(p))}
    remove = np.zeros(len(keep), bool)
    (x0, _, z0), (x1, _, z1) = room_box["min"], room_box["max"]
    if cfg["fog"]:
        inside = (w[:, 0] > x0) & (w[:, 0] < x1) & (w[:, 2] > z0) & (w[:, 2] < z1)
        dist = np.min([inside_depth(w, wl) for wl in ws], axis=0)
        # flat Gaussians on the wall plane itself are the wall (plain walls train large, flat ones): kept
        near = (dist < float(cfg["fog_band_m"])) & (dist > float(cfg["fog_keep_plane_m"]))
        fog = keep & inside & near & (scene.sc.max(1) > float(cfg["fog_size_m"])) & (w[:, 1] > float(cfg["fog_min_y_m"])) & (w[:, 1] < top)
        # in front of windows and other openings the big Gaussians are the window (glass, glare, bars): kept
        nearest = np.argmin([inside_depth(w, wl) for wl in ws], axis=0)
        for k, wl in enumerate(ws):
            opening, t, _ = tiles[wl["name"]]
            sel = fog & (nearest == k)
            iu = np.clip(((w[:, wl["u"]] - wl["lo"]) / t).astype(np.int64), 0, opening.shape[1] - 1)
            iy = np.clip((w[:, 1] / t).astype(np.int64), 0, opening.shape[0] - 1)
            fog &= ~(sel & opening[iy, iu])
        remove |= fog
        stats["fog_removed"] = int(fog.sum())
    stats["covers"] = []
    fixed = cfg.get("colour_rgb")
    cover_col = np.asarray(fixed, float) if fixed is not None else allcol
    smax = scene.sc.max(1)
    smid = np.sort(scene.sc, axis=1)[:, 1]
    shade_jobs: List[Tuple[int, int, float, Dict[str, Any]]] = []
    for cv in cfg["covers"] or []:
        lo = np.array(cv["min"], float)
        hi = np.array([top if v == "ceiling" else v for v in cv["max"]], float)
        front = float(cv.get("clear_front_m", cfg["clear_front_m"]))
        what = str(cv.get("remove", "all"))
        inbox = keep & np.all((w > lo) & (w < hi), axis=1)
        get = lambda k: float(cv.get(k, cfg[k]))
        if what == "fog":          # only the fog: large or see-through Gaussians (solid small things in the box stay)
            inbox &= (smax > get("fog_size_m")) | (scene.op < get("fog_max_opacity"))
        elif what == "needles":    # only long thin streaks (a fan or mesh that trained as spikes)
            inbox &= (smax > get("needle_min_m")) & (smax > get("needle_ratio") * smid)
        elif what == "pale":       # only light, unsaturated Gaussians (white blotches seen through a hole)
            c = scene.col
            inbox &= (c.mean(1) > get("pale_min_lum")) & (c.max(1) - c.min(1) < get("pale_max_chroma"))
        elif what == "all_but_objects":   # everything except real objects and the listed keep boxes: only the
            inbox &= ~objects(scene, inbox, lo, get("object_min_cluster"), get("object_keep_m"))  # panel shows
            for kb in cv.get("keep", []) or []:
                inbox &= ~np.all((w > np.array(kb["min"], float)) & (w < np.array(kb["max"], float)), axis=1)
        elif what == "none":       # panels only (e.g. a wall panel continued down to the floor), nothing removed
            inbox &= False
        elif what != "all":
            raise ValueError(f"wall_cover cover {cv.get('name')!r}: remove must be all, fog, needles, pale, "
                             "all_but_objects or none")
        if cv.get("keep_objects") and what != "all_but_objects":   # spare real objects (dark/coloured clusters)
            inbox &= ~objects(scene, inbox, lo, get("object_min_cluster"), get("object_keep_m"))
        n_sp = 0
        if int(cv.get("speckle_cluster", cfg["speckle_cluster"])) > 0:
            sp = speckles(w, keep & ~inbox & np.all((w > lo) & (w < hi), axis=1), lo, hi, cv.get("faces", []),
                          int(cv.get("speckle_cluster", cfg["speckle_cluster"])), get("speckle_voxel_m"), get("speckle_plane_m"))
            n_sp = int(sp.sum())
            inbox |= sp
        n_in = int(inbox.sum())
        remove |= inbox
        panels = 0
        for f in cv.get("faces", []):
            axis, side = FACES[f]
            at = hi[axis] if side else lo[axis]
            others = [a for a in range(3) if a != axis]
            if what == "all":
                rect = np.all([(w[:, a] > lo[a]) & (w[:, a] < hi[a]) for a in others], axis=0)
                depth = (w[:, axis] - at) * (1 if side else -1)      # >0: in front of this face, outside the box
                remove |= keep & rect & (depth >= 0) & (depth < front)
            p, _ = plane_grid(axis, at, {a: (lo[a], hi[a]) for a in others}, st)
            if cv.get("texture_from"):   # copy a clean patch of the same surface: only into holes, its pattern tiled
                p, pc = texture_panel(scene, keep & ~remove, p, axis, others, lo, hi, cv["texture_from"], get("hole_m"),
                                      ref_keep=keep)   # reference read before this step removes anything
            else:   # per cover colour: one clean patch of the same surface (a cupboard side: the cupboard's white)
                own = cv.get("colour_rgb")
                pc = np.tile(np.asarray(own, float) if own is not None else cover_col, (len(p), 1))
            if not len(p):
                continue
            sheets.append((p, pc, axis))
            if cv.get("shade"):        # shaded after every cover: other panels count as occluders too
                shade_jobs.append((len(sheets) - 1, axis, -1.0 if side else 1.0, cv["shade"]))
            panels += len(p)
        stats["covers"].append({"name": cv.get("name", ""), "min": lo.round(3).tolist(), "max": hi.round(3).tolist(),
                                "remove": what, "faces": list(cv.get("faces", [])), "removed_inside": n_in, "speckles": n_sp,
                                "panel": panels})
    if shade_jobs:
        solid = keep & ~remove & (scene.op > 0.5)
        for k, axis, sign, sh in shade_jobs:
            p, pc, ax = sheets[k]
            near_plane = np.abs(w[:, axis] - p[0, axis]) < 2 * float(sh.get("hit_m", 0.03))
            occ_pts = np.concatenate([w[solid & ~near_plane]] + [q for i, (q, _, _) in enumerate(sheets) if i != k])
            sheets[k] = (p, shade_colours(p, pc, axis, sign, occ_pts, sh), ax)
    stats["cover_rgb"] = [round(float(v), 3) for v in cover_col]
    stats["removed"] = int(remove.sum())
    stats["sheet"] = int(sum(len(p) for p, _, _ in sheets))
    log(f"[wall_cover] walls {stats['walls']}, fog removed {stats.get('fog_removed', 0)}, covers {stats['covers']}, "
        f"{stats['sheet']} sheet points up to {top:.3f} m")
    return keep & ~remove, sheets, stats


def shade_colours(p: np.ndarray, col: np.ndarray, axis: int, sign: float, occ_pts: np.ndarray,
                  sh: Dict[str, Any]) -> np.ndarray:
    """Soft ambient shading for a flat panel, so it reads like the real wall under the room's lights instead of a flat
    sticker: each point looks out over the room side (hemisphere around the panel normal, `rays` directions) and
    darkens by `strength` x the share of rays that meet something solid within `radius_m` (a corner, a shelf above, a
    cupboard beside it). The base colour stays the clean reference; only the occluded parts get darker.
    Room 3 (22 Nov, user): "add shadows according to the light physics"."""
    from scipy.spatial import cKDTree
    radius, strength = float(sh.get("radius_m", 0.5)), float(sh.get("strength", 0.3))
    n_rays, hit_m, step = int(sh.get("rays", 24)), float(sh.get("hit_m", 0.03)), float(sh.get("step_m", 0.04))
    nrm = np.zeros(3)
    nrm[axis] = sign
    rng = np.random.default_rng(0)
    d = rng.normal(size=(n_rays, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    d[d @ nrm < 0] *= -1
    d = d[(d @ nrm) > 0.15]                       # skip grazing rays (they would hit the panel's own wall)
    tree = cKDTree(occ_pts)
    blocked = np.zeros((len(p), len(d)), bool)
    for t in np.arange(max(step, 2.5 * hit_m), radius + 1e-9, step):
        for j, dj in enumerate(d):
            todo = ~blocked[:, j]
            if todo.any():
                q = p[todo] + t * dj
                hit = np.isfinite(tree.query(q, distance_upper_bound=hit_m)[0])
                blocked[np.flatnonzero(todo)[hit], j] = True
    occ = blocked.mean(1) if len(d) else np.zeros(len(p))
    blur = float(sh.get("blur_m", 0.06))
    if blur > 0 and len(p) > 1:   # one ray set + sparse occluders gave a speckled shadow ("dots"): smooth it in plane
        pt = cKDTree(p)
        nb = pt.query_ball_point(p, 2 * blur)
        sm = np.empty(len(p))
        for i, ix in enumerate(nb):
            wgt = np.exp(-0.5 * (np.linalg.norm(p[ix] - p[i], axis=1) / blur) ** 2)
            sm[i] = float(wgt @ occ[ix]) / float(wgt.sum())
        occ = sm
    return np.clip(col * (1.0 - strength * occ)[:, None], 0, 1)


def objects(scene: fl.Scene, cand: np.ndarray, lo: np.ndarray, min_cluster: float, keep_m: float) -> np.ndarray:
    """Real objects among cand: dark (mean < 0.45) or coloured (chroma > 0.35) solid Gaussians in 26-connected
    2 cm-voxel clusters of at least min_cluster, plus every candidate within keep_m of them. Plain wall skin and
    the soft tinted blobs in front of it are light and unsaturated, so they are not objects.
    Room 3 corner (21 Nov): ladder and bucket stay, the tinted blobs (shifting circles) in front of the wall go."""
    from scipy import ndimage as ndi
    from scipy.spatial import cKDTree
    out = np.zeros(len(cand), bool)
    ci = np.flatnonzero(cand)
    c = scene.col[ci]
    lum, chroma = c.mean(1), c.max(1) - c.min(1)
    oi = ci[((lum < 0.45) | (chroma > 0.35)) & (scene.op[ci] > 0.5)]
    if not len(oi):
        return out
    k = np.floor((scene.w[oi] - lo) / 0.02).astype(np.int64)
    k -= k.min(0)
    occ = np.zeros(tuple(k.max(0) + 1), np.int32)
    np.add.at(occ, tuple(k.T), 1)
    lab, _ = ndi.label(occ > 0, structure=np.ones((3, 3, 3)))
    cl = lab[tuple(k.T)]
    obj = oi[np.bincount(cl)[cl] >= int(min_cluster)]
    if not len(obj):
        return out
    d, _ = cKDTree(scene.w[obj]).query(scene.w[ci], distance_upper_bound=float(keep_m))
    out[ci[np.isfinite(d)]] = True
    return out


def texture_panel(scene: fl.Scene, keep: np.ndarray, p: np.ndarray, axis: int, others, lo: np.ndarray,
                  hi: np.ndarray, ref: Dict[str, Any], hole: float,
                  ref_keep: Optional[np.ndarray] = None) -> Tuple[np.ndarray, np.ndarray]:
    """Panel points that fall in holes of the surface in the cover box, coloured from a clean reference patch.
    Holes: no solid Gaussian (opacity > 0.5) of the box within `hole` in plane. Colour: each point takes the colour of
    a random solid Gaussian of the reference box (seeded), so the patch's own mix of colours shows without visible
    repeats (one real patch, never an average). Room 3 (21 Nov): hole in the brown loft box underside above the door."""
    from scipy.spatial import cKDTree
    w, solid = scene.w, scene.op > 0.5
    a, b = others
    near = keep & solid & np.all((w > lo) & (w < hi), axis=1)
    if near.any():
        d, _ = cKDTree(w[near][:, [a, b]]).query(p[:, [a, b]], distance_upper_bound=hole)
        p = p[~np.isfinite(d)]
    rlo, rhi = np.array(ref["min"], float), np.array(ref["max"], float)
    rsel = (keep if ref_keep is None else ref_keep) & solid & np.all((w > rlo) & (w < rhi), axis=1)
    if not rsel.any():
        raise ValueError(f"wall_cover texture_from {ref}: no solid Gaussians in the reference box")
    if not len(p):
        return p, np.zeros((0, 3))
    rc = scene.col[rsel]
    j = np.random.default_rng(0).integers(0, len(rc), len(p))   # tiling showed repeats/arcs: random real splats
    return p, rc[j]


def speckles(w: np.ndarray, cand: np.ndarray, lo: np.ndarray, hi: np.ndarray, faces, min_cluster: int, voxel: float,
             plane: float) -> np.ndarray:
    """Loose specks among cand: Gaussians whose 26-connected cluster of occupied voxels holds fewer than min_cluster
    Gaussians. Gaussians within `plane` of a listed face plane (the wall the panel goes behind) are never specks.
    Room 3 corner (21 Nov): the colourful specks left in front of the covered wall; ladder/bucket/broom are 100s."""
    from scipy import ndimage as ndi
    out = np.zeros(len(w), bool)
    sel = cand.copy()
    for f in faces:
        axis, side = FACES[f]
        at = hi[axis] if side else lo[axis]
        sel &= np.abs(w[:, axis] - at) > plane
    ci = np.flatnonzero(sel)
    if not len(ci):
        return out
    k = np.floor((w[ci] - lo) / voxel).astype(np.int64)
    occ = np.zeros(tuple(k.max(0) + 1), np.int32)
    np.add.at(occ, tuple(k.T), 1)
    lab, n = ndi.label(occ > 0, structure=np.ones((3, 3, 3)))
    cl = lab[tuple(k.T)]
    size = np.bincount(cl, minlength=n + 1)
    out[ci[size[cl] < min_cluster]] = True
    return out


def sheets_scene(scene: fl.Scene, sheets: List[Tuple[np.ndarray, np.ndarray, int]], cfg: Dict[str, Any]) -> fl.Scene:
    """The scene followed by every sheet (for renders and tests)."""
    sc = sheet_config(merged_config(cfg))
    for p, col, axis in sheets:
        scene = fb.backing_scene(scene, p, col, sc, axis)
    return scene
