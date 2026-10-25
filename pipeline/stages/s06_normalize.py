"""
Namma Space: Pipeline Stage S06 - Normalize and clean (Gate G6)
SPEC Section 6 (S6):
- world_from_splat: right-handed, +Y up, metres, floor at y=0
- Floor RANSAC on the bottom height band; scale from the 2.000 m tape pair, checked by the 1.000 m pair
- Cleanup removes Gaussians only (opacity, scale outliers, outside room box + pad); never rotates the PLY
- Gate G6: floor RMS <= max_floor_rms_m and scale check error <= max_scale_error_pct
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
from pipeline.stages.s03_poses import parse_cameras_txt, parse_images_txt, parse_points3D_txt
from pipeline.stages.s05_export import read_ply_gaussians_numpy

# Typical chest-height hold for the capture SOP; only used when no tape pair or override exists.
CAMERA_HEIGHT_PRIOR_M = 1.35
CLEAN_PLY_NAME = "clean.ply"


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


def write_ply_subset(src_ply: Path, dst_ply: Path, data: np.ndarray, keep: np.ndarray) -> None:
    """Copies the PLY header with a new vertex count and writes the kept rows unchanged."""
    raw = src_ply.read_bytes()
    end = raw.index(b"end_header") + len(b"end_header")
    end = raw.index(b"\n", end) + 1
    header_lines = raw[:end].decode("ascii").splitlines(keepends=True)
    kept = np.ascontiguousarray(data[keep]).astype("<f4")
    out_lines = []
    for line in header_lines:
        if line.startswith("element vertex"):
            line = f"element vertex {kept.shape[0]}\n"
        out_lines.append(line)
    with open(dst_ply, "wb") as f:
        f.write("".join(out_lines).encode("ascii"))
        f.write(kept.tobytes())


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
    centers_c, ups_c, _ = nz.camera_centers_and_ups(images)
    centers = nz.colmap_to_splat_points(centers_c, t_dp, s_dp)
    up = nz.colmap_to_splat_dirs(ups_c, t_dp).mean(axis=0)
    up /= np.linalg.norm(up)

    # Floor
    solid = xyz[opacity >= 0.5]
    try:
        floor = nz.ransac_floor(solid, up, band)
    except ValueError as e:
        fail(str(e), "a floor plane in the bottom band", f"Floor fit failed: {e}")
    n, d = floor["normal"], floor["d"]
    cam_heights = centers @ n + d
    if np.median(cam_heights) <= 0:
        fail(float(np.median(cam_heights)), "> 0", "Cameras are below the fitted floor; plane is not the floor")

    # Scale and origin
    capture = json.loads(Path(capture_json_path).read_text()) if capture_json_path else {}
    pairs = capture.get("scale_pairs", [])
    marks_file = Path(marks_path) if marks_path else r_dir / "marks_2d.json"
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

    floor_rms_m = floor["rms"] * scale
    world_xyz = nz.apply(m, xyz)
    keep, clean_stats = nz.cleanup_mask(
        data, names, world_xyz,
        min_opacity=float(n_cfg.get("min_opacity", 0.05)),
        scale_outlier_multiple=float(n_cfg.get("scale_outlier_multiple", 6.0)),
        room_box_pad_m=float(n_cfg.get("room_box_pad_m", 0.3)),
        room_height_m=(capture.get("room_dims_m") or {}).get("height") if not metrics_scale_is_approx(scale_method) else None,
    )
    clean_path = r_dir / CLEAN_PLY_NAME
    write_ply_subset(ply_path, clean_path, data, keep)

    world_cams = nz.apply(m, centers)
    kept_world = world_xyz[keep]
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
        "bounds_xz": {
            "minX": round(float(np.percentile(kept_world[:, 0], 1)), 3),
            "maxX": round(float(np.percentile(kept_world[:, 0], 99)), 3),
            "minZ": round(float(np.percentile(kept_world[:, 2], 1)), 3),
            "maxZ": round(float(np.percentile(kept_world[:, 2], 99)), 3),
        },
    }

    transform = {
        "schema_version": 1,
        "world_from_splat": nz.to_column_major(m),
        "scale": scale,
        "method": "floor_ransac+tape_pair",
        "scale_method": scale_method,
        "residuals": {
            "floor_rms_m": round(floor_rms_m, 4),
            "scale_check_error_pct": scale_check_error_pct,
        },
        "start_pose_hint": {
            "x": round(float(np.median(world_cams[:, 0])), 3),
            "z": round(float(np.median(world_cams[:, 2])), 3),
        },
        "bounds": metrics["bounds_xz"],
        "metrics": metrics,
    }
    (r_dir / "transform.json").write_text(json.dumps(transform, indent=2))

    errors: List[str] = []
    if floor_rms_m > max_rms:
        errors.append(f"Floor RMS {floor_rms_m:.4f} m > {max_rms} m")
    if scale_check_error_pct is not None and scale_check_error_pct > max_scale_err:
        errors.append(f"Scale check error {scale_check_error_pct:.2f}% > {max_scale_err}%")
    threshold = {"max_floor_rms_m": max_rms, "max_scale_error_pct": max_scale_err}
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
