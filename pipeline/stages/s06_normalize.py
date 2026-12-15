"""
Namma Space: Pipeline Stage S06 - Normalize and clean (Gate G6)
SPEC Section 6 (S6):
- world_from_splat: right-handed, +Y up, metres, floor at y=0
- Floor RANSAC on the bottom height band; scale from the 2.000 m tape pair, checked by the 1.000 m pair,
  else from the measured ceiling height (capture room_dims_m), checked against the measured length/width
- With a measured room size the walls are found, yaw is snapped to them, and cleanup + viewer bounds
  stop at the walls
- Cleanup removes Gaussians only (opacity, scale outliers, outside room box + pad); never rotates the PLY
- Gate G6: floor RMS <= max_floor_rms_m and scale check error <= max_scale_error_pct; with a taped room
  size, the size estimates agree within room_dims_warn_pct (room_dims_gate) and the walked camera
  path fits inside the room (path_gate)
Inputs found in the run dir: newest exported PLY, colmap/sparse/0/*.txt,
Nerfstudio dataparser_transforms.json, optional marks_2d.json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional, Union

import numpy as np

from pipeline.common import fail_gate, load_config, record_stage_result, sha256_file
from pipeline import normalize as nz
from pipeline import grid as navgrid
from pipeline.stages.s03_poses import parse_cameras_txt, parse_images_txt, parse_points3D_txt
from pipeline.stages.s05_export import read_ply_gaussians_numpy
from pipeline.stages.s07_compress import write_ply_subset

# Typical chest-height hold for the capture SOP; only used when no tape pair or override exists.
CAMERA_HEIGHT_PRIOR_M = 1.35
CLEAN_PLY_NAME = "clean.ply"
NAVGRID_NAME = "navgrid.json"


def find_export_ply(run_dir: Path) -> Path:
    for name in ("raw.ply", "splat.ply"):
        if (run_dir / name).is_file():
            return run_dir / name
    found = sorted(
        (p for p in run_dir.glob("*.ply") if p.name != CLEAN_PLY_NAME),
        key=lambda p: p.stat().st_mtime,
    )
    if not found:
        raise FileNotFoundError(f"No exported PLY in {run_dir}")
    return found[-1]


def find_dataparser_transforms(run_dir: Path) -> Path:
    found = sorted(run_dir.glob("**/dataparser_transforms.json"), key=lambda p: p.stat().st_mtime)
    if not found:
        raise FileNotFoundError(f"No Nerfstudio dataparser_transforms.json under {run_dir}")
    return found[-1]


def metrics_scale_is_approx(scale_method: str) -> bool:
    return scale_method.startswith("camera_height_prior")


def run_s06_normalize(
    run_dir: Union[str, Path],
    capture_json_path: Optional[Union[str, Path]] = None,
    config_path: Optional[Union[str, Path]] = None,
    scale_override: Optional[float] = None,
    marks_path: Optional[Union[str, Path]] = None,
) -> Dict[str, Any]:
    start = time.time()
    r_dir = Path(run_dir)
    report_path = r_dir / "run_report.json"
    config, config_hash = load_config(config_path)
    n_cfg = config.get("normalize", {})
    band = float(n_cfg.get("floor_band_fraction", 0.25))
    max_rms = float(n_cfg.get("max_floor_rms_m", 0.03))
    max_scale_err = float(n_cfg.get("max_scale_error_pct", 2.0))
    require_tape = bool(n_cfg.get("require_tape", False))

    def fail(measured: Any, threshold: Any, message: str, metrics: Optional[Dict[str, Any]] = None) -> None:
        fail_gate(
            gate="G6", stage="s06_normalize", measured=measured, threshold=threshold,
            message=message, report_path=report_path, duration_s=time.time() - start,
            config_hash=config_hash, metrics=metrics,
        )

    # Inputs
    try:
        ply_path = find_export_ply(r_dir)
        dp_path = find_dataparser_transforms(r_dir)
    except FileNotFoundError as e:
        fail(str(e), "S05 PLY and Nerfstudio dataparser_transforms.json present", str(e))
    sparse = r_dir / "colmap" / "sparse" / "0"
    cameras = parse_cameras_txt(sparse / "cameras.txt")
    images = parse_images_txt(sparse / "images.txt")
    if not images:
        fail(f"no images.txt in {sparse}", "COLMAP TXT model from S03", "COLMAP poses not found")

    ply = read_ply_gaussians_numpy(ply_path)
    data, names = ply["data"], ply["property_names"]
    idx = {n: i for i, n in enumerate(names)}
    xyz = data[:, [idx["x"], idx["y"], idx["z"]]].astype(np.float64)
    opacity = nz.sigmoid(data[:, idx["opacity"]])

    sparse_xyz = np.asarray([p["xyz"] for p in parse_points3D_txt(sparse / "points3D.txt").values()])
    if len(sparse_xyz) < 100:
        fail(len(sparse_xyz), ">= 100 COLMAP points", "points3D.txt missing or too small")
    t_dp, s_dp, frame_name, frame_errs = nz.choose_colmap_frame(json.loads(dp_path.read_text()), sparse_xyz, xyz[opacity >= 0.5])
    frame_err = frame_errs[frame_name]
    other_err = min(v for k, v in frame_errs.items() if k != frame_name)
    if frame_err > 0.02 or frame_err > 0.5 * other_err:
        fail(frame_errs, "best <= 0.02 and clearly better than the alternative",
             "COLMAP points do not line up with the splat; cannot map poses into the splat frame")
    # 4x4 splat_from_colmap for the chosen frame (splat = s * (T @ [p;1])); transform.json keeps world_from_colmap
    splat_from_colmap = np.eye(4)
    splat_from_colmap[:3, :] = s_dp * np.asarray(t_dp, dtype=np.float64)
    centers_c, ups_c, _ = nz.camera_centers_and_ups(images)
    centers = nz.colmap_to_splat_points(centers_c, t_dp, s_dp)
    up = nz.colmap_to_splat_dirs(ups_c, t_dp).mean(axis=0)
    up /= np.linalg.norm(up)

    # Tape marks first (the tiered-hall floor mode needs them; triangulation does not use the floor)
    capture = json.loads(Path(capture_json_path).read_text()) if capture_json_path else {}
    pairs = capture.get("scale_pairs", [])
    marks_file = Path(marks_path) if marks_path else r_dir / "marks_2d.json"
    if (not marks_path and not marks_file.is_file() and (r_dir / "colmap").exists()
            and bool(n_cfg.get("marks_from_base_run", False))):
        # a variant run dir (finale preview/full) symlinks colmap from the base run, which holds the marks.
        # Off by default (only finale_hall.yaml): with the shipped configs S06 output stays as on main.
        marks_file = (r_dir / "colmap").resolve().parent / "marks_2d.json"
    if marks_file.is_file():
        print(f"[s06_normalize] tape marks: {marks_file}")
    marks_world: Dict[str, np.ndarray] = {}
    if marks_file.is_file():
        marks = json.loads(marks_file.read_text()).get("marks", {})
        by_name = {img["name"]: img for img in images.values()}
        for label, obs in marks.items():
            try:
                p = nz.triangulate_mark(obs, by_name, cameras)
            except ValueError as e:
                fail(str(e), "each mark clicked in >= 2 registered frames", f"Tape mark {label}: {e}")
            marks_world[label] = nz.colmap_to_splat_points(p.reshape(1, 3), t_dp, s_dp)[0]

    scale_pair = next((p for p in pairs if p.get("role") == "scale" and p["a"] in marks_world and p["b"] in marks_world), None)
    check_pair = next((p for p in pairs if p.get("role") == "check" and p["a"] in marks_world and p["b"] in marks_world), None)

    # Floor
    solid = xyz[opacity >= 0.5]
    floor_metrics: Dict[str, Any] = {}
    # Keep cameras near the walk (a few COLMAP outliers sit far away)
    cam_med = np.median(centers, axis=0)
    cam_spread = float(np.percentile(np.linalg.norm(centers - cam_med, axis=1), 90))
    path_cams = centers[np.linalg.norm(centers - cam_med, axis=1) <= 3 * cam_spread]
    floor_mode = str(n_cfg.get("floor_mode", "band"))
    try:
        if floor_mode == "marks_or_lowest":
            # Tiered hall (15 Dec): the bottom band is a slope of seat rows. Pitch-proof up (camera right vectors),
            # then the floor from the floor marks (A-B) or from under the lowest cameras, with a tight tilt limit.
            up_info: Dict[str, Any] = {}
            up_pp = nz.colmap_to_splat_dirs(nz.up_from_camera_right(images, up_info)[0].reshape(1, 3), t_dp)[0]
            surf_all = xyz[opacity >= 0.1]
            floor_labels = [str(x) for x in (n_cfg.get("floor_marks") or ([scale_pair["a"], scale_pair["b"]] if scale_pair else []))]
            fm = [marks_world[x] for x in floor_labels if x in marks_world]
            max_tilt = float(n_cfg.get("floor_max_tilt_deg", 8.0))
            if scale_pair and len(fm) >= 2:
                mpu = float(scale_pair["distance_m"]) / float(np.linalg.norm(marks_world[scale_pair["a"]] - marks_world[scale_pair["b"]]))
                floor, floor_metrics = nz.floor_from_marks(
                    surf_all, up_pp, np.asarray(fm), mpu, strip_radius_m=float(n_cfg.get("strip_radius_m", 1.5)),
                    max_tilt_deg=max_tilt, mark_tol_m=float(n_cfg.get("mark_floor_tol_m", 0.06)),
                    mark_height_max_m=float(n_cfg.get("mark_height_max_m", 0.12)))
            else:
                floor, floor_metrics = nz.floor_under_lowest_cameras(
                    surf_all, centers, up_pp, float(n_cfg.get("floor_path_quantile", 0.3)), max_tilt, band)
            floor_metrics = {**floor_metrics, "floor_mode": "marks_or_lowest", "up_source": up_info.get("up_source")}
        else:
            floor = nz.ransac_floor(solid, up, band)
    except ValueError as e:
        fail(str(e), "a floor plane in the bottom band", f"Floor fit failed: {e}")
    n, d = floor["normal"], floor["d"]
    if floor_mode == "camera_path":
        # The floor is the strongest layer directly under the walked path: bunks, tables and
        # their tile reflections sit off to the sides or below it.
        r0 = nz.rotation_to_y_up(n, floor["inliers"])
        surf_pts = xyz[opacity >= 0.1]
        h0 = surf_pts @ n + d
        cam_h0 = float(np.median(path_cams @ n + d))
        on_path = nz.path_mask(surf_pts @ r0[[0, 2]].T, path_cams @ r0[[0, 2]].T, 0.2 * abs(cam_h0))
        floor_h = nz.strongest_layer(h0[on_path], float(np.percentile(h0[on_path], 0.5)), 0.6 * cam_h0, 0.01 * abs(cam_h0), lowest_within=0.5)
        if floor_h is not None:
            near = on_path & (np.abs(h0 - floor_h) < 0.03 * abs(cam_h0))
            try:
                floor = nz.ransac_floor(surf_pts[near], n, band_fraction=1.0, thresh=0.01 * abs(cam_h0))
                n, d = floor["normal"], floor["d"]
                floor_metrics = {"floor_layer": "camera_path", "floor_shift_camera_heights": round(floor_h / cam_h0, 3)}
            except ValueError as e:
                floor_metrics = {"floor_layer": f"camera_path failed ({e}); band fit kept"}
    cam_heights = centers @ n + d
    if np.median(cam_heights) <= 0:
        fail(float(np.median(cam_heights)), "> 0", "Cameras are below the fitted floor; plane is not the floor")

    # Scale and origin
    # room_dims_mode: walls (room-size scale + wall crop/bounds), scale (scale only), off
    dims_mode = str(n_cfg.get("room_dims_mode", "walls"))
    dims = capture.get("room_dims_m") if dims_mode in ("walls", "scale") else None
    surface = opacity >= 0.1
    room_metrics: Dict[str, Any] = {}

    scale_check_error_pct: Optional[float] = None
    if scale_pair:
        dist = np.linalg.norm(marks_world[scale_pair["a"]] - marks_world[scale_pair["b"]])
        scale = float(scale_pair["distance_m"]) / dist
        scale_method = "tape_pair"
        if check_pair:
            measured = scale * np.linalg.norm(marks_world[check_pair["a"]] - marks_world[check_pair["b"]])
            scale_check_error_pct = float(abs(measured - check_pair["distance_m"]) / check_pair["distance_m"] * 100)
    elif scale_override:
        scale, scale_method = float(scale_override), "manual_override"
    else:
        if require_tape:
            fail("no tape marks", "marks_2d.json with the scale pair", "normalize.require_tape is set but no tape marks were given")
        scale = CAMERA_HEIGHT_PRIOR_M / float(np.median(cam_heights))
        scale_method = f"camera_height_prior_{CAMERA_HEIGHT_PRIOR_M}m (approximate)"

    r = nz.rotation_to_y_up(n, floor["inliers"])
    if scale_pair:
        a = marks_world[scale_pair["a"]]
        origin = a - (a @ n + d) * n
        origin_source = f"tape mark {scale_pair['a']} on floor"
    else:
        c = np.median(centers, axis=0)
        origin = c - (c @ n + d) * n
        origin_source = "median camera position on floor"
    m = nz.build_world_from_splat(r, scale, origin)
    world_cams = nz.apply(m, centers)

    # Measured room size: ceiling over the walked path and the two pairs of outermost walls give
    # three scale estimates (median wins); the walls bound cleanup and the viewer.
    room_box: Optional[Dict[str, Any]] = None
    walls_xz: Optional[Dict[int, List[float]]] = None
    # dims_with_marks: run the same walls/ceiling code when the scale came from tape marks, as a CHECK (k = 1, the marks
    # scale stays). Tiered hall: the ceiling is read over the lowest 30% of cameras (front floor) and the wall band reaches
    # the p90 camera height, so the back wall above the risers counts.
    marks_dims = bool(dims) and scale_method == "tape_pair" and bool(n_cfg.get("dims_with_marks", False))
    if dims and (scale_method.startswith("camera_height_prior") or marks_dims):
        world_xyz = nz.apply(m, xyz)
        wcams = nz.apply(m, path_cams)
        ref_cams = wcams[wcams[:, 1] <= np.percentile(wcams[:, 1], 30)] if marks_dims else wcams
        cam_y = float(np.median(ref_cams[:, 1]))
        on_path = surface & nz.path_mask(world_xyz[:, [0, 2]], ref_cams[:, [0, 2]], 0.2 * cam_y)
        ceiling = nz.strongest_layer(world_xyz[on_path, 1], 1.25 * cam_y, 4.0 * cam_y, 0.01 * cam_y)
        top = min(0.85 * ceiling, 1.8 * cam_y) if ceiling else 1.8 * cam_y
        reach = 6.0 * cam_y
        if marks_dims:
            top = max(top, float(np.percentile(wcams[:, 1], 90)))
            reach = max(reach, 0.75 * max(float(dims["length"]), float(dims["width"])))
        horiz = np.linalg.norm(world_xyz[:, [0, 2]] - np.median(wcams[:, [0, 2]], axis=0), axis=1)
        mid = np.flatnonzero(surface & (world_xyz[:, 1] > 0.25 * cam_y) & (world_xyz[:, 1] < top) & (horiz < reach))
        if len(mid) > 300_000:
            mid = np.random.default_rng(0).choice(mid, 300_000, replace=False)
        if len(mid) >= 1000:
            yaw = nz.wall_yaw(world_xyz[mid][:, [0, 2]], np.ones(len(mid)))
            r = nz.yaw_rotation(yaw) @ r
            m = nz.build_world_from_splat(r, scale, origin)
            wv = nz.apply(m, xyz[mid])
            # A wall inside the walked area is furniture (room 3: a cupboard front and a bed end were taken
            # for walls); outer_walls then looks beyond the walk on that side
            wcv = nz.apply(m, path_cams)
            walked = {ax: tuple(np.percentile(wcv[:, ax], [2, 98])) for ax in (0, 2)}
            walls_xz = {ax: list(nz.outer_walls(wv[:, ax], 0.02 * cam_y, walked=walked[ax], clearance=0.1 * cam_y))
                        for ax in (0, 2)}
            span = {ax: walls_xz[ax][1] - walls_xz[ax][0] for ax in (0, 2)}
            length_axis = 0 if span[0] >= span[2] else 2
            estimates = {
                "length": float(dims["length"]) / span[length_axis],
                "width": float(dims["width"]) / span[2 - length_axis],
            }
            if ceiling:
                estimates["ceiling"] = float(dims["height"]) / ceiling
            k = 1.0 if marks_dims else float(np.median(list(estimates.values())))
            room_metrics.update({
                "wall_yaw_deg": round(float(np.degrees(yaw)), 2),
                "length_axis": "x" if length_axis == 0 else "z",
                "room_scale_estimates": {key: round(v, 4) for key, v in estimates.items()},
                "room_dims_check_pct": {key: round(abs(v / k - 1) * 100, 2) for key, v in estimates.items()},
            })
            if marks_dims and any(not 0.5 <= v <= 2.0 for v in estimates.values()):
                room_metrics["room_dims_rejected"] = "walls or ceiling more than 2x off the taped size with the marks scale"
                walls_xz = None
            elif not 0.5 <= k <= 2.0:
                room_metrics["room_dims_rejected"] = f"scale correction {k:.3f} outside 0.5-2.0"
                walls_xz = None
            else:
                scale *= k
                if not marks_dims:
                    scale_method = "room_dims_median"
                m = nz.build_world_from_splat(r, scale, origin)
                walls_xz = {ax: [v * k for v in walls_xz[ax]] for ax in (0, 2)}
                height_m = float(dims["height"])
                if any(v > float(n_cfg.get("room_dims_warn_pct", 5.0)) for v in room_metrics["room_dims_check_pct"].values()):
                    room_metrics["room_dims_warning"] = ("tape scale kept; walls/ceiling sizes disagree with the tape beyond room_dims_warn_pct"
                                                         if marks_dims else
                                                         "ceiling/length/width disagree beyond room_dims_warn_pct; scale is their median")
                if dims_mode == "walls":
                    box_top = max(height_m, (ceiling or 0) * k)
                    if marks_dims:
                        box_top = max(box_top, float(np.percentile(wcams[:, 1], 99)) + 0.5)
                    room_box = {"min": [walls_xz[0][0], 0.0, walls_xz[2][0]],
                                "max": [walls_xz[0][1], box_top, walls_xz[2][1]]}
                else:
                    walls_xz = None
    if floor_mode == "marks_or_lowest":
        # floor inliers in marks modes are the A-B strip: without the walls the yaw follows A-B (diagonal A-B = tilted box)
        room_metrics["yaw_source"] = "walls" if "wall_yaw_deg" in room_metrics else "floor_inliers"
    world_cams = nz.apply(m, centers)

    # Pinned transform (finale: preview then full training on the same poses). The splat frame comes from the
    # COLMAP poses, which both trainings share, so the preview's world_from_splat places the full scene in the
    # same frame and every tag made on the preview stays valid. Sanity check: the cameras must still land at
    # a sensible height above the floor.
    pinned_bounds: Optional[Dict[str, float]] = None
    pin_cfg = n_cfg.get("pin_transform")
    if pin_cfg:
        pin_file = Path(str(pin_cfg)).expanduser()
        if not pin_file.is_file():
            fail(str(pin_file), "normalize.pin_transform points to a transform.json", f"Pinned transform not found: {pin_file}")
        pin = json.loads(pin_file.read_text())
        if pin.get("world_from_colmap"):
            # Pin through the COLMAP frame both trainings share: correct even if this training's splat frame
            # (Nerfstudio dataparser transform, or the frame the exporter wrote) differs from the preview's
            m = nz.from_column_major(pin["world_from_colmap"]) @ np.linalg.inv(splat_from_colmap)
        else:
            m = nz.from_column_major(pin["world_from_splat"])
        scale = float(np.cbrt(abs(np.linalg.det(m[:3, :3]))))
        scale_method = f"pinned:{pin.get('scale_method', 'unknown')}"
        origin_source = f"pinned from {pin_file}"
        world_cams = nz.apply(m, centers)
        walls_xz = None
        room_box = None
        pinned_bounds = pin.get("bounds")
        cam_y_pinned = float(np.median(world_cams[:, 1]))
        if not 0.8 <= cam_y_pinned <= 2.5:
            fail(cam_y_pinned, "median camera height 0.8-2.5 m with the pinned transform",
                 "The pinned transform does not fit these poses (different COLMAP run?); remove normalize.pin_transform")
        room_metrics["pinned_transform"] = str(pin_file)

    # Shape checks. A smooth stretch along one axis in the COLMAP poses keeps reprojection low,
    # so S03 cannot see it (room 2, 17 Nov: 1.8x along the length, width and height correct).
    # Both checks need the taped room size; "warn" lets a venue continue on purpose.
    shape_errors: List[str] = []
    shape_metrics: Dict[str, Any] = {}
    dims_gate = str(n_cfg.get("room_dims_gate", "fail")).lower()
    dims_limit = float(n_cfg.get("room_dims_warn_pct", 5.0))
    dims_pct = room_metrics.get("room_dims_check_pct")
    if dims_pct and max(dims_pct.values()) > dims_limit:
        msg = (f"Room sizes disagree: {', '.join(f'{k} {v:.1f}%' for k, v in dims_pct.items())} "
               f"from their median (limit {dims_limit}%); the model is stretched or the walls are wrong")
        shape_metrics["room_dims_gate"] = dims_gate
        if dims_gate == "fail":
            shape_errors.append(msg)
        else:
            print(f"[s06_normalize WARNING] {msg}; room_dims_gate is 'warn', continuing.")
    dims_all = capture.get("room_dims_m") or {}
    if all(k in dims_all for k in ("length", "width")) and len(path_cams) >= 10:
        path_gate = str(n_cfg.get("path_gate", "fail")).lower()
        span = nz.path_span_check(nz.apply(m, path_cams)[:, [0, 2]], dims_all, float(n_cfg.get("path_span_tol_pct", 5.0)))
        shape_metrics.update(span)
        shape_metrics["path_gate"] = path_gate
        if span["path_span_over"]:
            msg = (f"Camera path spans {span['path_span_m']['long']} x {span['path_span_m']['short']} m, more than the "
                   f"taped room allows ({span['path_span_limit_m']['long']} x {span['path_span_limit_m']['short']} m); "
                   f"the poses are stretched or the scale is wrong")
            if path_gate == "fail":
                shape_errors.append(msg)
            else:
                print(f"[s06_normalize WARNING] {msg}; path_gate is 'warn', continuing.")
    if pairs and not scale_pair:
        shape_metrics["tape_check"] = "not run: no marks_2d.json (python -m pipeline.tools.marks)"
    elif scale_pair:
        shape_metrics["tape_check"] = "scale pair used" + (", check pair measured" if check_pair else ", no check pair")

    floor_rms_m = floor["rms"] * scale
    world_xyz = nz.apply(m, xyz)
    # Bounds always inside the taped room (clip_bounds_to_dims; off by default). The walls when their span matches the
    # taped side, else the window of the taped side holding the most surface Gaussians, containing the walked path.
    # Bounds and the room box only steer the grid, floater views and autofix; cleanup stays whatever `cleanup` says.
    clip_bounds: Optional[Dict[str, Any]] = None
    if bool(n_cfg.get("clip_bounds_to_dims", False)) and not pinned_bounds and all(k in dims_all for k in ("length", "width")):
        pad = float(n_cfg.get("room_box_pad_m", 0.3))
        tol_pct = float(n_cfg.get("dims_tol_pct", 8.0))
        wc = nz.apply(m, path_cams)
        top_y = max(float(dims_all.get("height", 0.0)), float(np.percentile(wc[:, 1], 99)) + 0.5)
        if room_box:
            top_y = max(top_y, float(room_box["max"][1]))
        sw = world_xyz[(opacity >= 0.3) & (world_xyz[:, 1] > 0.0) & (world_xyz[:, 1] < top_y)]
        ext = {ax: (walls_xz[ax][1] - walls_xz[ax][0]) if walls_xz else float(np.percentile(sw[:, ax], 99) - np.percentile(sw[:, ax], 1))
               for ax in (0, 2)}
        sides = dict(zip((0, 2), nz.assign_sides(ext[0], ext[2], float(dims_all["length"]), float(dims_all["width"]))))
        axes: Dict[int, Any] = {}
        for ax in (0, 2):
            axes[ax] = nz.clip_axis_to_side(tuple(walls_xz[ax]) if walls_xz else None, sw[:, ax], wc[:, ax], sides[ax], tol_pct, pad)
        clip_bounds = {"x": axes[0][:2], "z": axes[2][:2]}
        room_metrics["bounds_source"] = {"x": axes[0][2], "z": axes[2][2]}
        room_metrics["bounds_taped_side_m"] = {"x": round(sides[0], 3), "z": round(sides[2], 3)}
        room_box = {"min": [axes[0][0], 0.0, axes[2][0]], "max": [axes[0][1], top_y, axes[2][1]]}
    keep, clean_stats = nz.cleanup_mask(
        data, names, world_xyz,
        min_opacity=float(n_cfg.get("min_opacity", 0.05)),
        scale_outlier_multiple=float(n_cfg.get("scale_outlier_multiple", 6.0)),
        room_box_pad_m=float(n_cfg.get("room_box_pad_m", 0.3)),
        room_box=room_box,
        room_height_m=room_box["max"][1] if room_box else None,
        world_scale=scale,
        scale_outlier_min_m=float(n_cfg.get("scale_outlier_min_m", 1.0)),
    )
    # cleanup: false keeps every Gaussian (removal counts are still reported). Walls in a splat
    # are partly see-through and Gaussians beyond them fill them in, so cropping opens black holes.
    clean_stats["cleanup_applied"] = bool(n_cfg.get("cleanup", True))
    if not clean_stats["cleanup_applied"]:
        keep = np.ones(len(data), dtype=bool)
        clean_stats["kept"] = int(len(data))
    clean_path = r_dir / CLEAN_PLY_NAME

    kept_world = world_xyz[keep]
    if pinned_bounds:
        bounds_xz = dict(pinned_bounds)
    elif clip_bounds:
        inset = float(config.get("grid", {}).get("agent_radius_m", 0.25))
        bounds_xz = {
            "minX": round(clip_bounds["x"][0] + inset, 3), "maxX": round(clip_bounds["x"][1] - inset, 3),
            "minZ": round(clip_bounds["z"][0] + inset, 3), "maxZ": round(clip_bounds["z"][1] - inset, 3),
        }
    elif walls_xz:
        inset = float(config.get("grid", {}).get("agent_radius_m", 0.25))
        bounds_xz = {
            "minX": round(walls_xz[0][0] + inset, 3), "maxX": round(walls_xz[0][1] - inset, 3),
            "minZ": round(walls_xz[2][0] + inset, 3), "maxZ": round(walls_xz[2][1] - inset, 3),
        }
    else:
        bounds_xz = {
            "minX": round(float(np.percentile(kept_world[:, 0], 1)), 3),
            "maxX": round(float(np.percentile(kept_world[:, 0], 99)), 3),
            "minZ": round(float(np.percentile(kept_world[:, 2], 1)), 3),
            "maxZ": round(float(np.percentile(kept_world[:, 2], 99)), 3),
        }
    # Walkable floor grid (S09 collision): obstacles from the Gaussians in the body height band
    grid_cfg = config.get("grid", {})
    start_xz = (float(np.median(world_cams[:, 0])), float(np.median(world_cams[:, 2])))
    grid_metrics: Dict[str, Any] = {}
    if grid_cfg.get("enabled", True):
        wpath = nz.apply(m, path_cams)[:, [0, 2]]
        free, grid_meta = navgrid.build_free_mask(world_xyz, opacity, bounds_xz, start_xz, grid_cfg, wpath)
        grid_metrics = {k: v for k, v in grid_meta.items() if k.startswith("grid_")}
        min_free = float(grid_cfg.get("min_free_m2", 1.0))
        if grid_meta["grid_free_m2"] >= min_free:
            doc = {k: grid_meta[k] for k in ("cell_m", "origin", "width", "height", "agent_radius_m")}
            doc["free_bits_b64"] = navgrid.encode_free_bits(free)
            layers_cfg = navgrid.layers_for_room(grid_cfg.get("layers", {}), room_box["max"][1] if room_box else None)
            if layers_cfg.get("enabled", True):
                occ, layer_meta = navgrid.build_layers(world_xyz, opacity, grid_meta, bounds_xz, layers_cfg)
                doc["layers"] = {k: layer_meta[k] for k in ("y0_m", "dy_m", "count")}
                doc["layers"]["occupied_bits_b64"] = navgrid.encode_free_bits(occ)
                grid_metrics.update({k: v for k, v in layer_meta.items() if k.startswith("grid_")})
                navgrid.write_layers_preview(r_dir / "navgrid_layers.png", occ, layer_meta["y0_m"], layer_meta["dy_m"])
            (r_dir / NAVGRID_NAME).write_text(json.dumps(doc))
            start_xz = tuple(grid_meta["grid_start_xz"])
            grid_metrics["grid_written"] = True
        else:
            (r_dir / NAVGRID_NAME).unlink(missing_ok=True)
            grid_metrics["grid_written"] = False
            grid_metrics["grid_warning"] = f"walkable area {grid_meta['grid_free_m2']} m2 < {min_free} m2: ghost mode only"
        o, c = grid_meta["origin"], grid_meta["cell_m"]
        pc = np.c_[np.floor((wpath[:, 1] - o[1]) / c), np.floor((wpath[:, 0] - o[0]) / c)].astype(np.int64)
        pc = pc[(pc[:, 0] >= 0) & (pc[:, 0] < free.shape[0]) & (pc[:, 1] >= 0) & (pc[:, 1] < free.shape[1])]
        navgrid.write_preview(r_dir / "navgrid.png", free, pc)

    # Floater filter: candidates by rule, put back any Gaussian whose removal opens a hole (pipeline/floaters.py).
    # Runs on the grid built from the unfiltered splats; that grid is the one published.
    floater_metrics: Dict[str, Any] = {}
    f_cfg = config.get("floaters", {})
    nav_doc = json.loads((r_dir / NAVGRID_NAME).read_text()) if (r_dir / NAVGRID_NAME).is_file() else None
    if f_cfg.get("enabled", False) and nav_doc is None:
        floater_metrics = {"floaters": {"enabled": True, "status": "skipped", "reason": "no walkable grid to place viewpoints"}}
    elif f_cfg.get("enabled", False):
        from pipeline import floaters as fl
        scene = fl.Scene.from_splat(data, names, m)
        f_keep, f_stats = fl.filter_floaters(scene, nav_doc, f_cfg, room_box["max"][1] if room_box else None)
        verify = f_stats.get("verify", {})
        f_stats["verify"] = {k: v for k, v in verify.items() if not k.startswith("per_view")}
        keep = keep & f_keep
        # Grid check: rebuild from the cleaned splats and count cells that differ from the published grid
        if f_stats.get("removed"):
            free2, meta2 = navgrid.build_free_mask(world_xyz[keep], opacity[keep], bounds_xz, start_xz, grid_cfg, None)
            free1 = navgrid.decode_free_bits(nav_doc["free_bits_b64"], nav_doc["width"], nav_doc["height"])
            f_stats["grid_free_cells_differing"] = int((free1 != free2).sum()) if free2.shape == free1.shape else -1
            if nav_doc.get("layers"):
                occ2, _ = navgrid.build_layers(world_xyz[keep], opacity[keep], meta2, bounds_xz,
                                                 navgrid.layers_for_room(grid_cfg.get("layers", {}), room_box["max"][1] if room_box else None))
                lay = nav_doc["layers"]
                occ1 = fl.decode_bits(lay["occupied_bits_b64"], lay["count"] * nav_doc["width"] * nav_doc["height"]).reshape(occ2.shape)
                f_stats["grid_layer_cells_differing"] = int((occ1 != occ2).sum())
        floater_metrics = {"floaters": f_stats}
        clean_stats["kept"] = int(keep.sum())
    # Floor backing (pipeline/floor.py): opaque sheet under the floor, below-floor blobs removed with the put-back check
    floor_rows = None
    floor_lite = None
    cams = None
    fb_cfg = config.get("floor", {})
    if fb_cfg.get("enabled", False) and nav_doc is not None:
        from pipeline import floaters as fl
        from pipeline import floor as fb
        kept_idx = np.flatnonzero(keep)
        scene = fl.Scene.from_splat(data[kept_idx], names, m)
        f_keep, f_p, f_col, fb_stats = fb.floor_backing(scene, nav_doc, fb_cfg, room_box["max"][1] if room_box else None)
        sheet_cfg = fb.merged_config(fb_cfg)
        fp_cfg = config.get("floor_paint", {})
        if fb_stats.get("status") == "PASS" and len(f_p) and fp_cfg.get("enabled", False) and (r_dir / "frames").is_dir():
            # Step 2 (pipeline/floor_paint.py): repaint the floor sheet from the photos, replace the thin floor skin
            from pipeline import floor_paint as fp
            cams = fp.world_cameras(r_dir, m, xyz[opacity >= 0.5])
            f_keep, f_p, f_col, fp_stats = fp.floor_paint(scene, f_keep, nav_doc, cams, r_dir / "frames", f_p, f_col, fp_cfg)
            sheet_cfg = fp.sheet_config(fp.merged_config(fp_cfg))
            floater_metrics["floor_paint"] = fp_stats
            if fp_stats.get("status") == "skipped_clean":
                # The splat floor already matches the photos: no sheet and no below-floor removals either
                # (removals without the sheet can open holes; floor.py step 1 alone adds dark smudges)
                f_keep = np.ones(len(kept_idx), dtype=bool)
                f_p, f_col = np.zeros((0, 3)), np.zeros((0, 3))
                fb_stats = {**fb_stats, "status": "skipped_clean", "removed": 0}
        keep = np.zeros(len(data), dtype=bool)
        keep[kept_idx[f_keep]] = True
        floor_rows = fb.backing_rows(f_p, f_col, names, m, sheet_cfg) if len(f_p) else None
        if floor_rows is not None:
            floor_lite = fb.lite_backing_rows(f_p, f_col, names, m, sheet_cfg)
        floater_metrics["floor"] = {k: v for k, v in fb_stats.items() if not k.startswith("per_view")}
        clean_stats["kept"] = int(keep.sum())
    if floor_rows is not None:
        # The sheets (floor, ceiling, walls) are the last rows of clean.ply. S07 keeps them out of the Lite ranking and
        # appends this coarser copy instead
        np.savez(r_dir / "floor_backing_lite.npz", full_rows=len(floor_rows), rows=floor_lite)
    elif (r_dir / "floor_backing_lite.npz").exists():
        (r_dir / "floor_backing_lite.npz").unlink()
    write_ply_subset(ply_path, clean_path, data, keep)
    if floor_rows is not None:
        from pipeline import floor as fb
        fb.append_rows(clean_path, floor_rows)

    metrics = {
        "input_ply": str(ply_path),
        "clean_ply": str(clean_path),
        "scale": scale,
        "scale_method": scale_method,
        "approximate_scale": metrics_scale_is_approx(scale_method),
        "floor_rms_m": round(floor_rms_m, 4),
        "floor_inliers": floor["inlier_count"],
        "floor_band_points": floor["band_count"],
        "scale_check_error_pct": None if scale_check_error_pct is None else round(scale_check_error_pct, 3),
        "origin": origin_source,
        "colmap_frame": frame_name,
        "colmap_to_splat_mismatch": {k: round(v, 5) for k, v in frame_errs.items()},
        "camera_height_median_m": round(float(np.median(world_cams[:, 1])), 3),
        "gaussians_in": int(len(data)),
        **clean_stats,
        **floor_metrics,
        **room_metrics,
        **shape_metrics,
        "bounds_xz": bounds_xz,
        **grid_metrics,
        **floater_metrics,
    }

    transform = {
        "schema_version": 1,
        "world_from_splat": nz.to_column_major(m),
        "world_from_colmap": nz.to_column_major(m @ splat_from_colmap),
        "scale": scale,
        "method": "floor_ransac+tape_pair",
        "scale_method": scale_method,
        "residuals": {
            "floor_rms_m": round(floor_rms_m, 4),
            "scale_check_error_pct": scale_check_error_pct,
        },
        "start_pose_hint": {"x": round(start_xz[0], 3), "z": round(start_xz[1], 3)},
        "bounds": metrics["bounds_xz"],
        "metrics": metrics,
    }
    (r_dir / "transform.json").write_text(json.dumps(transform, indent=2))

    # Small sample of the raw splat (splat frame) + cameras, so S06 can be tuned off the GPU machine
    rng = np.random.default_rng(0)
    pick = np.flatnonzero(opacity >= 0.05)
    pick = rng.choice(pick, min(400_000, len(pick)), replace=False)
    np.savez_compressed(
        r_dir / "s06_sample.npz",
        xyz=xyz[pick].astype(np.float32),
        opacity=opacity[pick].astype(np.float16),
        log_scales=data[pick][:, [idx["scale_0"], idx["scale_1"], idx["scale_2"]]].astype(np.float16),
        f_dc=data[pick][:, [idx["f_dc_0"], idx["f_dc_1"], idx["f_dc_2"]]].astype(np.float16),
        cameras=centers.astype(np.float32),
        up=up.astype(np.float32),
        world_from_splat=m.astype(np.float64),
    )

    errors: List[str] = []
    if floor_rms_m > max_rms:
        errors.append(f"Floor RMS {floor_rms_m:.4f} m > {max_rms} m")
    if scale_check_error_pct is not None and scale_check_error_pct > max_scale_err:
        errors.append(f"Scale check error {scale_check_error_pct:.2f}% > {max_scale_err}%")
    errors.extend(shape_errors)
    threshold = {"max_floor_rms_m": max_rms, "max_scale_error_pct": max_scale_err,
                 "room_dims_max_pct": dims_limit, "path_span_tol_pct": float(n_cfg.get("path_span_tol_pct", 5.0))}
    if errors:
        fail(metrics, threshold, "; ".join(errors), metrics)

    record_stage_result(
        report_path=report_path, stage_name="s06_normalize", gate="G6", status="passed",
        duration_s=time.time() - start, input_hash=sha256_file(ply_path), config_hash=config_hash,
        metrics=metrics,
        gate_result={"passed": True, "measured": {"floor_rms_m": metrics["floor_rms_m"],
                     "scale_check_error_pct": metrics["scale_check_error_pct"]}, "threshold": threshold},
    )
    print(f"[s06_normalize] floor RMS {floor_rms_m * 100:.2f} cm, scale {scale:.4f} ({scale_method}), "
          f"kept {clean_stats['kept']}/{len(data)} Gaussians -> {clean_path}")
    return transform


def main() -> int:
    parser = argparse.ArgumentParser(description="S06: floor alignment, scale and cleanup (Gate G6)")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--capture", default=None)
    parser.add_argument("--config", default=None)
    parser.add_argument("--scale", type=float, default=None, help="Manual scale override (metres per splat unit)")
    parser.add_argument("--marks", default=None, help="marks_2d.json (default: <run-dir>/marks_2d.json)")
    args = parser.parse_args()
    run_s06_normalize(args.run_dir, args.capture, args.config, args.scale, args.marks)
    return 0


if __name__ == "__main__":
    sys.exit(main())
