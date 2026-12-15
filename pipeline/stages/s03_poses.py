"""
Namma Space: Pipeline Stage S03 - COLMAP Camera Poses & Sparse Reconstruction (Gate G3)
SPEC Section 8:
- Builds COLMAP CLI command lines (feature_extractor, matcher, mapper, global_mapper)
- Real executor: executes COLMAP via subprocess with logging to runs/<id>/logs when installed
- Text parsers for cameras.txt, images.txt, points3D.txt across single or multiple components
- Gate G3: keeps largest component; fails only if largest component holds < min_largest_component_ratio (80%),
  and reprojection error <= 1.0 px. Records discarded frames.
- Marks unverified CLI flags as [U]
"""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np

from pipeline.common import (
    load_config,
    record_stage_result,
    fail_gate,
    GateFailure,
)


def build_colmap_commands(
    database_path: Union[str, Path],
    image_path: Union[str, Path],
    output_path: Union[str, Path],
    camera_model: str = "SIMPLE_RADIAL",
    matcher: str = "exhaustive",
    use_global_mapper: bool = False,
    sequential_overlap: int = 10,
    use_gpu: bool = False,
    gpu_option_prefixes: tuple = ("FeatureExtraction", "FeatureMatching"),
    loop_detection: bool = False,
    loop_detection_period: Optional[int] = None,
    vocab_tree_num_images: int = 50,
    vocab_tree_path: Optional[Union[str, Path]] = None,
) -> Dict[str, List[str]]:
    """
    Builds the complete set of COLMAP CLI commands.
    Flags are marked with comments # [U] until verified on the GPU machine.
    """
    db = str(Path(database_path).resolve())
    img = str(Path(image_path).resolve())
    out = str(Path(output_path).resolve())

    # 1. Feature extraction
    # # [U] COLMAP 4.x feature_extractor flags
    feature_cmd = [
        "colmap",
        "feature_extractor",
        "--database_path",
        db,
        "--image_path",
        img,
        "--ImageReader.camera_model",
        camera_model,
        "--ImageReader.single_camera",
        "1",
        f"--{gpu_option_prefixes[0]}.use_gpu",
        "1" if use_gpu else "0",
    ]

    # 2. Matching
    # # [U] COLMAP matcher flags
    if matcher == "sequential":
        match_cmd = [
            "colmap",
            "sequential_matcher",
            "--database_path",
            db,
            "--SequentialMatching.overlap",
            str(sequential_overlap),
            f"--{gpu_option_prefixes[1]}.use_gpu",
            "1" if use_gpu else "0",
        ]
        # Loop detection re-matches frames that look alike far apart in the video (the walk coming back to a
        # wall it saw earlier). It needs COLMAP's vocabulary tree file; without the file the matcher stays plain.
        # COLMAP 3.12+ (FeatureExtraction.* options; the finale's 4.x) reads only FAISS vocab trees
        # (vocab_tree_faiss_*.bin) and aborts on the old FLANN files; older builds are the other way round.
        tree_ok = True
        if loop_detection and vocab_tree_path:
            new_colmap = gpu_option_prefixes[0] == "FeatureExtraction"
            is_faiss = "faiss" in Path(vocab_tree_path).name.lower()
            if new_colmap != is_faiss:
                tree_ok = False
                print(f"[s03_poses WARNING] vocab tree {Path(vocab_tree_path).name} does not match this COLMAP "
                      f"({'FAISS' if new_colmap else 'FLANN'} format needed; scripts/finale.sh --setup fetches the "
                      f"right one); sequential matching without loop detection")
        if loop_detection and vocab_tree_path and tree_ok and Path(vocab_tree_path).is_file():
            match_cmd += [
                "--SequentialMatching.loop_detection", "1",
                "--SequentialMatching.vocab_tree_path", str(Path(vocab_tree_path).resolve()),
            ]
            if loop_detection_period:   # COLMAP default 10: check every Nth frame; 5 found more loops on Room 3
                match_cmd += ["--SequentialMatching.loop_detection_period", str(int(loop_detection_period))]
        elif loop_detection and tree_ok:
            print(f"[s03_poses WARNING] colmap.loop_detection is on but vocab tree file not found "
                  f"({vocab_tree_path}); sequential matching without loop detection")
    elif matcher == "vocab_tree":
        # Retrieval matching: each frame is matched with its 50 most similar frames (found with the vocabulary tree)
        # instead of every other frame. Room 3 (9-10 Dec): CPU SIFT, 1,000 frames, matching 46 min vs 3.6 h exhaustive,
        # poses as good as SiftGPU exhaustive and the room size check passed. Needs the FAISS tree on COLMAP 4.x.
        if not vocab_tree_path or not Path(vocab_tree_path).is_file():
            raise FileNotFoundError(
                f"colmap.matcher: vocab_tree needs the vocabulary tree file ({vocab_tree_path}); "
                f"run scripts/finale.sh --setup once with internet")
        match_cmd = [
            "colmap",
            "vocab_tree_matcher",
            "--database_path",
            db,
            "--VocabTreeMatching.vocab_tree_path",
            str(Path(vocab_tree_path).resolve()),
            "--VocabTreeMatching.num_images",
            str(int(vocab_tree_num_images)),
            f"--{gpu_option_prefixes[1]}.use_gpu",
            "1" if use_gpu else "0",
        ]
    else:
        match_cmd = [
            "colmap",
            "exhaustive_matcher",
            "--database_path",
            db,
            f"--{gpu_option_prefixes[1]}.use_gpu",
            "1" if use_gpu else "0",
        ]

    # 3. Mapper (incremental or global retry)
    # # [U] COLMAP mapper/global_mapper flags
    mapper_executable = "global_mapper" if use_global_mapper else "mapper"
    mapper_cmd = [
        "colmap",
        mapper_executable,
        "--database_path",
        db,
        "--image_path",
        img,
        "--output_path",
        out,
    ]

    # 4. Model converter (binary to text)
    submodel_dir = str(Path(out) / "0")
    convert_cmd = [
        "colmap",
        "model_converter",
        "--input_path",
        submodel_dir,
        "--output_path",
        submodel_dir,
        "--output_type",
        "TXT",
    ]

    return {
        "feature_extractor": feature_cmd,
        "matcher": match_cmd,
        "mapper": mapper_cmd,
        "model_converter": convert_cmd,
    }


def colmap_gpu_option_prefixes(colmap_bin: str = "colmap") -> tuple:
    """Option names for the use_gpu switch: COLMAP 3.12+ uses FeatureExtraction/FeatureMatching,
    older builds SiftExtraction/SiftMatching. Read from `colmap feature_extractor -h`."""
    try:
        out = subprocess.run([colmap_bin, "feature_extractor", "-h"], capture_output=True, text=True, timeout=60)
        text = (out.stdout or "") + (out.stderr or "")
    except Exception:
        text = ""
    if "SiftExtraction.use_gpu" in text and "FeatureExtraction.use_gpu" not in text:
        return ("SiftExtraction", "SiftMatching")
    return ("FeatureExtraction", "FeatureMatching")


def execute_colmap(
    commands: Dict[str, List[str]],
    log_dir: Path,
    timeout_s: int = 1800,
    skip: Sequence[str] = (),
    before: Optional[Dict[str, Callable[[], None]]] = None,
) -> bool:
    """
    Executes COLMAP CLI commands sequentially, logging stdout and stderr to log_dir.
    skip: stages not to run (colmap.reuse_matches skips feature_extractor and matcher).
    before: callables run just before a stage (the far-match filter runs before the mapper).
    """
    log_dir.mkdir(parents=True, exist_ok=True)

    for stage_key in ["feature_extractor", "matcher", "mapper", "model_converter"]:
        if before and stage_key in before:
            before[stage_key]()
        cmd = commands.get(stage_key)
        if not cmd or stage_key in skip:
            continue

        log_file = log_dir / f"colmap_{stage_key}.log"
        print(f"[s03_poses] Running {stage_key}: {' '.join(cmd)}")

        with open(log_file, "w", encoding="utf-8") as lf:
            res = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, text=True, timeout=timeout_s, check=False)
            if res.returncode != 0:
                print(f"[s03_poses] COLMAP {stage_key} failed with return code {res.returncode}. See {log_file}")
                return False

    return True


def parse_cameras_txt(file_path: Union[str, Path]) -> Dict[int, Dict[str, Any]]:
    """
    Parses COLMAP cameras.txt.
    Format: CAMERA_ID, MODEL, WIDTH, HEIGHT, PARAMS[]
    """
    cameras: Dict[int, Dict[str, Any]] = {}
    path = Path(file_path)
    if not path.is_file():
        return cameras

    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        camera_id = int(parts[0])
        model = parts[1]
        width = int(parts[2])
        height = int(parts[3])
        params = [float(p) for p in parts[4:]]
        cameras[camera_id] = {
            "camera_id": camera_id,
            "model": model,
            "width": width,
            "height": height,
            "params": params,
        }
    return cameras


def parse_images_txt(file_path: Union[str, Path]) -> Dict[int, Dict[str, Any]]:
    """
    Parses COLMAP images.txt.
    Format:
      Line 1: IMAGE_ID, QW, QX, QY, QZ, TX, TY, TZ, CAMERA_ID, NAME
      Line 2: POINTS2D[] as (X, Y, POINT3D_ID)
    """
    images: Dict[int, Dict[str, Any]] = {}
    path = Path(file_path)
    if not path.is_file():
        return images

    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
    i = 0
    while i < len(lines):
        line1_parts = lines[i].split()
        if len(line1_parts) < 10:
            i += 1
            continue

        image_id = int(line1_parts[0])
        qw, qx, qy, qz = float(line1_parts[1]), float(line1_parts[2]), float(line1_parts[3]), float(line1_parts[4])
        tx, ty, tz = float(line1_parts[5]), float(line1_parts[6]), float(line1_parts[7])
        camera_id = int(line1_parts[8])
        name = line1_parts[9]

        points2d: List[Tuple[float, float, int]] = []
        if i + 1 < len(lines):
            line2_parts = lines[i + 1].split()
            for p_idx in range(0, len(line2_parts) - 2, 3):
                try:
                    px = float(line2_parts[p_idx])
                    py = float(line2_parts[p_idx + 1])
                    p3d_id = int(line2_parts[p_idx + 2])
                    points2d.append((px, py, p3d_id))
                except (ValueError, IndexError):
                    break
            i += 2
        else:
            i += 1

        images[image_id] = {
            "image_id": image_id,
            "qvec": [qw, qx, qy, qz],
            "tvec": [tx, ty, tz],
            "camera_id": camera_id,
            "name": name,
            "points2D": points2d,
        }

    return images


def parse_points3D_txt(file_path: Union[str, Path]) -> Dict[int, Dict[str, Any]]:
    """
    Parses COLMAP points3D.txt.
    Format: POINT3D_ID, X, Y, Z, R, G, B, ERROR, TRACK[] as (IMAGE_ID, POINT2D_IDX)
    """
    points: Dict[int, Dict[str, Any]] = {}
    path = Path(file_path)
    if not path.is_file():
        return points

    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 8:
            continue

        point3d_id = int(parts[0])
        xyz = [float(parts[1]), float(parts[2]), float(parts[3])]
        rgb = [int(parts[4]), int(parts[5]), int(parts[6])]
        error = float(parts[7])

        track: List[Tuple[int, int]] = []
        track_parts = parts[8:]
        for t_idx in range(0, len(track_parts) - 1, 2):
            try:
                img_id = int(track_parts[t_idx])
                p2d_idx = int(track_parts[t_idx + 1])
                track.append((img_id, p2d_idx))
            except (ValueError, IndexError):
                break

        points[point3d_id] = {
            "point3d_id": point3d_id,
            "xyz": xyz,
            "rgb": rgb,
            "error": error,
            "track": track,
        }

    return points


def discover_and_parse_components(sparse_dir: Path) -> List[Dict[str, Any]]:
    """
    Discovers all COLMAP submodels in sparse_dir (e.g. sparse/0, sparse/1, or root).
    Returns list of component dicts sorted by number of registered images descending.
    """
    components: List[Dict[str, Any]] = []

    # Check for subdirectories like '0', '1', etc.
    sub_dirs = [d for d in sparse_dir.iterdir() if d.is_dir() and d.name.isdigit()]
    if not sub_dirs:
        # Check if sparse_dir itself contains txt/bin files
        if (sparse_dir / "images.txt").is_file() or (sparse_dir / "images.bin").is_file():
            sub_dirs = [sparse_dir]

    for d in sub_dirs:
        cam_file = d / "cameras.txt"
        img_file = d / "images.txt"
        pts_file = d / "points3D.txt"

        cams = parse_cameras_txt(cam_file)
        imgs = parse_images_txt(img_file)
        pts = parse_points3D_txt(pts_file)

        components.append({
            "component_id": d.name,
            "dir": str(d.resolve()),
            "cameras": cams,
            "images": imgs,
            "points3D": pts,
            "num_images": len(imgs),
        })

    # Sort largest component first
    components.sort(key=lambda c: c["num_images"], reverse=True)
    return components


def compute_colmap_metrics(
    total_input_images: int,
    cameras: Dict[int, Dict[str, Any]],
    images: Dict[int, Dict[str, Any]],
    points3D: Dict[int, Dict[str, Any]],
    num_components: int = 1,
    largest_component_images: Optional[int] = None,
) -> Dict[str, Any]:
    """Computes SfM quality metrics required for Gate G3."""
    reg_count = len(images)
    total_imgs = max(total_input_images, reg_count, 1)
    registered_ratio = reg_count / total_imgs

    errors = [p["error"] for p in points3D.values()]
    mean_reproj_px = float(np.mean(errors)) if errors else 0.0

    track_lens = [len(p["track"]) for p in points3D.values()]
    mean_track_len = float(np.mean(track_lens)) if track_lens else 0.0

    kept_imgs = largest_component_images if largest_component_images is not None else reg_count
    largest_ratio = kept_imgs / total_imgs
    discarded = total_imgs - kept_imgs

    return {
        "total_input_images": total_imgs,
        "registered_images": reg_count,
        "registered_ratio": round(registered_ratio, 4),
        "num_components": num_components,
        "largest_component_images": kept_imgs,
        "largest_component_ratio": round(largest_ratio, 4),
        "discarded_frames": discarded,
        "num_3d_points": len(points3D),
        "mean_reproj_px": round(mean_reproj_px, 3),
        "mean_track_length": round(mean_track_len, 2),
    }


def evaluate_gate_g3(
    metrics: Dict[str, Any],
    min_registered_ratio: float = 0.95,
    max_reproj_px: float = 1.0,
    min_largest_component_ratio: float = 0.8,
) -> Tuple[bool, List[str]]:
    """
    Checks Gate G3 criteria per SPEC brief:
    - If 1 component: registered_ratio >= min_registered_ratio (95%)
    - If multiple components: keep the largest component; fail ONLY if it holds
      less than min_largest_component_ratio (80%) of input frames.
    - Mean reprojection error <= max_reproj_px (1.0 px).
    """
    errors: List[str] = []
    components = metrics.get("num_components", 1)
    reproj = metrics.get("mean_reproj_px", 999.0)
    largest_ratio = metrics.get("largest_component_ratio", 0.0)
    reg_ratio = metrics.get("registered_ratio", 0.0)
    discarded = metrics.get("discarded_frames", 0)

    if components == 1:
        if reg_ratio < min_registered_ratio:
            errors.append(f"Registered ratio ({reg_ratio:.2%}) is below threshold ({min_registered_ratio:.2%})")
    else:
        # Multiple components: keep largest, fail only if < min_largest_component_ratio
        if largest_ratio < min_largest_component_ratio:
            errors.append(
                f"Largest component holds only {largest_ratio:.1%} of input frames, "
                f"below required threshold ({min_largest_component_ratio:.1%}). Discarded {discarded} frames."
            )

    if reproj > max_reproj_px:
        errors.append(f"Mean reprojection error ({reproj:.3f}px) exceeds maximum ({max_reproj_px}px)")

    return len(errors) == 0, errors


def run_s03_poses(
    sparse_dir: Union[str, Path],
    total_input_images: int,
    output_dir: Union[str, Path],
    config_path: Optional[Union[str, Path]] = None,
    image_dir: Optional[Union[str, Path]] = None,
    log_dir: Optional[Union[str, Path]] = None,
) -> Dict[str, Any]:
    """
    Runs or parses sparse COLMAP model, keeps the largest component, evaluates Gate G3,
    and writes poses.json and run_report.json.
    """
    start_time = time.time()
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / "run_report.json"
    poses_json_path = out_dir / "poses.json"
    logs = Path(log_dir) if log_dir else out_dir / "logs"

    config, config_hash = load_config(config_path)
    c_cfg = config.get("colmap", {})
    min_registered_ratio = float(c_cfg.get("min_registered_ratio", 0.95))
    max_reproj_px = float(c_cfg.get("max_reproj_px", 1.0))
    min_comp_ratio = float(c_cfg.get("min_largest_component_ratio", 0.8))
    camera_model = str(c_cfg.get("camera_model", "SIMPLE_RADIAL"))
    matcher = str(c_cfg.get("matcher", "exhaustive"))
    sequential_overlap = int(c_cfg.get("sequential_overlap", 10))
    loop_detection = bool(c_cfg.get("loop_detection", False))
    vocab_tree_path = c_cfg.get("vocab_tree_path")
    vocab_tree_num_images = int(c_cfg.get("vocab_tree_num_images", 50))
    loop_period = int(c_cfg["loop_detection_period"]) if c_cfg.get("loop_detection_period") else None
    if vocab_tree_path:
        vocab_tree_path = Path(str(vocab_tree_path)).expanduser()
    # Licence: COLMAP's GPU SIFT is SiftGPU (non-commercial licence). CPU SIFT (VLFeat, BSD) is the default.
    use_gpu = bool(c_cfg.get("use_gpu", False))
    # "global" = COLMAP 4.x global_mapper (GLOMAP), much faster than incremental on 400+ frames
    use_global_mapper = str(c_cfg.get("mapper", "incremental")).lower() == "global"
    colmap_timeout_s = int(c_cfg.get("timeout_s", 1800))
    # Resume: keep an existing finished COLMAP model and only re-evaluate Gate G3 on it
    reuse_existing = bool(c_cfg.get("reuse_existing", False))
    # Far-match filter (pipeline/colmap_matches.py), default off: delete weak links between frames far apart in time
    # before mapping. reuse_matches: colmap.db already holds matches, so skip feature_extractor + matcher and map again
    # (the old sparse folder is moved aside, never deleted).
    far_filter = bool(c_cfg.get("far_match_enabled", False))
    far_near_s = float(c_cfg.get("far_match_near_window_s", 20))
    far_min_inliers = int(c_cfg.get("far_match_min_far_inliers", 120))
    reuse_matches = bool(c_cfg.get("reuse_matches", False))
    far_stats: Dict[str, Any] = {}

    s_dir = Path(sparse_dir)
    has_model = s_dir.is_dir() and (
        (s_dir / "images.txt").is_file()
        or any((d / "images.txt").is_file() for d in s_dir.iterdir() if d.is_dir() and d.name.isdigit())
    )
    if reuse_existing and has_model:
        print(f"[s03_poses] colmap.reuse_existing: keeping the model in {s_dir}, skipping COLMAP")

    # Real Executor: If colmap is installed and image_dir is given, run colmap
    if image_dir and Path(image_dir).is_dir() and shutil.which("colmap") and not (reuse_existing and has_model):
        # colmap mapper refuses an output_path that does not exist yet
        s_dir.mkdir(parents=True, exist_ok=True)
        db_path = out_dir / "colmap.db"
        cmds = build_colmap_commands(
            database_path=db_path,
            image_path=image_dir,
            output_path=s_dir,
            camera_model=camera_model,
            matcher=matcher,
            sequential_overlap=sequential_overlap,
            loop_detection=loop_detection,
            loop_detection_period=loop_period,
            vocab_tree_num_images=vocab_tree_num_images,
            vocab_tree_path=vocab_tree_path,
            use_global_mapper=use_global_mapper,
            use_gpu=use_gpu,
            gpu_option_prefixes=colmap_gpu_option_prefixes(),
        )
        skip_stages: Tuple[str, ...] = ()
        if reuse_matches and db_path.is_file():
            skip_stages = ("feature_extractor", "matcher")
            stamp = time.strftime('%Y%m%d_%H%M%S')
            if any(s_dir.iterdir()):
                moved = s_dir.parent / f"{s_dir.name}_prev_{stamp}"
                shutil.move(str(s_dir), str(moved))
                s_dir.mkdir(parents=True, exist_ok=True)
                print(f"[s03_poses] colmap.reuse_matches: previous model moved to {moved}; mapping again on the stored matches")
            unpruned = s_dir.parent / f"{s_dir.name}_unpruned"
            if unpruned.is_dir():
                # colmap_prune only writes it when missing: the old one would make G3x compare against the old frames
                moved_u = s_dir.parent / f"{s_dir.name}_unpruned_prev_{stamp}"
                shutil.move(str(unpruned), str(moved_u))
                print(f"[s03_poses] colmap.reuse_matches: old unpruned model moved to {moved_u}")

        def _far_filter() -> None:
            from pipeline import colmap_matches as cm
            from pipeline import posecheck as pc
            fj = out_dir / "frames.json"
            times = pc.frame_times(json.loads(fj.read_text()) if fj.is_file() else None)
            if not times:
                print("[s03_poses WARNING] far-match filter: no frames.json times, nothing removed")
            far_stats.update(cm.filter_far_pairs(db_path, times, far_near_s, far_min_inliers,
                                                 fresh_matches="matcher" not in skip_stages))
            print(f"[s03_poses] far-match filter: removed {far_stats['far_pairs_removed']} of {far_stats['far_pairs']} far pairs "
                  f"(< {far_min_inliers} inliers, > {far_near_s:g} s apart); frames with no link: {far_stats['frames_without_any_link']}")

        ok = execute_colmap(cmds, log_dir=logs, timeout_s=colmap_timeout_s, skip=skip_stages,
                            before={"mapper": _far_filter} if far_filter else None)
        if not ok:
            fail_gate(
                gate="G3",
                stage="s03_poses",
                measured="COLMAP CLI execution failed",
                threshold="Clean COLMAP exit code 0",
                message="COLMAP reconstruction commands failed. Check logs.",
                report_path=report_path,
            )

    # Parse discovered components
    components = discover_and_parse_components(s_dir)
    if not components:
        fail_gate(
            gate="G3",
            stage="s03_poses",
            measured=0,
            threshold="At least 1 valid sparse submodel",
            message=f"No COLMAP submodels found in {s_dir}",
            report_path=report_path,
        )

    # Keep largest component
    largest = components[0]
    num_components = len(components)

    metrics = compute_colmap_metrics(
        total_input_images=total_input_images,
        cameras=largest["cameras"],
        images=largest["images"],
        points3D=largest["points3D"],
        num_components=num_components,
        largest_component_images=largest["num_images"],
    )

    passed, errors = evaluate_gate_g3(
        metrics=metrics,
        min_registered_ratio=min_registered_ratio,
        max_reproj_px=max_reproj_px,
        min_largest_component_ratio=min_comp_ratio,
    )

    elapsed = time.time() - start_time
    if not passed:
        fail_gate(
            gate="G3",
            stage="s03_poses",
            measured=metrics,
            threshold={
                "min_registered_ratio": min_registered_ratio,
                "max_reproj_px": max_reproj_px,
                "min_largest_component_ratio": min_comp_ratio,
            },
            message="; ".join(errors),
            report_path=report_path,
            duration_s=elapsed,
            metrics=metrics,
        )

    # Cameras COLMAP placed far from the walk (wild poses) are dropped before training (pipeline/colmap_prune.py).
    # Gate G3 above is judged on the model as COLMAP made it.
    if bool(c_cfg.get("drop_far_cameras", True)) and largest.get("dir"):
        from pipeline.colmap_prune import prune_far_cameras
        max_far = float(c_cfg.get("max_far_camera_ratio", 0.10))
        prune = prune_far_cameras(largest["dir"], float(c_cfg.get("far_camera_factor", 3.0)), max_far)
        metrics["far_cameras"] = prune
        if prune.get("refused") and str(c_cfg.get("far_camera_gate", "fail")).lower() == "warn":
            print(f"[s03_poses WARNING] {prune['far_cameras_dropped']} of {prune['cameras_in']} cameras sit far from the walk; "
                  "far_camera_gate is 'warn': model kept as COLMAP made it, continuing")
        elif prune.get("refused"):
            fail_gate(
                gate="G3",
                stage="s03_poses",
                measured=prune,
                threshold=f"far cameras <= {max_far:.0%} of registered",
                message=(f"{prune['far_cameras_dropped']} of {prune['cameras_in']} cameras sit far from the walk: the "
                         f"COLMAP model is unreliable; the model was left untouched"),
                report_path=report_path,
                duration_s=time.time() - start_time,
                metrics=metrics,
            )
        if prune["far_cameras_dropped"]:
            print(f"[s03_poses] dropped {prune['far_cameras_dropped']} of {prune['cameras_in']} cameras placed far from the walk "
                  f"(> {prune['far_camera_factor']}x the median distance); {prune['points_dropped']} points left with < 2 views removed")

    if far_stats:
        metrics["far_match_filter"] = far_stats
    poses_data = {
        "schema_version": 1,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "metrics": metrics,
        "gate_g3": {
            "passed": True,
            "registered_ratio": metrics["registered_ratio"],
            "largest_component_ratio": metrics["largest_component_ratio"],
            "discarded_frames": metrics["discarded_frames"],
            "mean_reproj_px": metrics["mean_reproj_px"],
            "num_components": num_components,
        },
        "kept_model_dir": largest["dir"],
        "human_check_instructions": [
            "[HUMAN] Open sparse reconstruction model in COLMAP GUI or MeshLab.",
            "[HUMAN] Verify visually that the room boundaries, floor, and walls are aligned without ghost structures.",
        ],
    }

    with open(poses_json_path, "w", encoding="utf-8") as f:
        json.dump(poses_data, f, indent=2)

    record_stage_result(
        report_path=report_path,
        stage_name="s03_poses",
        gate="G3",
        status="passed",
        duration_s=elapsed,
        input_hash=str(sparse_dir),
        config_hash=config_hash,
        metrics=metrics,
        gate_result={
            "passed": True,
            "measured": metrics,
            "threshold": {
                "min_registered_ratio": min_registered_ratio,
                "min_largest_component_ratio": min_comp_ratio,
                "max_reproj_px": max_reproj_px,
            },
        },
    )

    print(
        f"[s03_poses] Gate G3 PASSED: kept component '{largest['component_id']}' with {metrics['largest_component_images']}/{metrics['total_input_images']} "
        f"({metrics['largest_component_ratio']:.1%}) frames, discarded={metrics['discarded_frames']}, reproj={metrics['mean_reproj_px']}px"
    )
    return poses_data


def main() -> int:
    parser = argparse.ArgumentParser(description="Namma Space Stage S03 - COLMAP Camera Poses & Gate G3")
    parser.add_argument("--sparse-dir", required=True, help="Path to COLMAP sparse reconstruction directory")
    parser.add_argument("--total-images", type=int, required=True, help="Total candidate frames sent to COLMAP")
    parser.add_argument("--output-dir", default="runs/dev", help="Output directory for stage artifacts")
    parser.add_argument("--config", default=None, help="Optional path to config default.yaml")
    parser.add_argument("--image-dir", default=None, help="Optional path to frames directory for real COLMAP execution")
    args = parser.parse_args()

    try:
        run_s03_poses(
            sparse_dir=args.sparse_dir,
            total_input_images=args.total_images,
            output_dir=args.output_dir,
            config_path=args.config,
            image_dir=args.image_dir,
        )
        return 0
    except GateFailure:
        return 1
    except Exception as e:
        print(f"[s03_poses ERROR] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
