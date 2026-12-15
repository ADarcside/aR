"""
Namma Space: Pipeline Stage S03x - pose geometry check (Gate G3x). Plan: finale/fold-check-floor-plan.md.

Runs in seconds after S03 and again before every S04. Never edits the model. Off unless pose_check.gate is
warn or fail in the config (finale_hall.yaml: fail); the CLI always runs it.

  python -m pipeline.stages.s03x_posecheck --run-dir runs/<run> --capture capture.json [--model colmap/sparse/0] [--config ...]

Prints the table, writes posecheck.json and posecheck_top.png next to the run, exit code 1 on a failing verdict.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, Optional, Union

import numpy as np

from pipeline import posecheck as pc
from pipeline.common import GateFailure, fail_gate, load_config, record_stage_result
from pipeline.stages.s03_poses import parse_cameras_txt, parse_images_txt, parse_points3D_txt

STAGE = "s03x_posecheck"


def _load_model(model_dir: Path):
    cameras = parse_cameras_txt(model_dir / "cameras.txt")
    images = parse_images_txt(model_dir / "images.txt")
    pts_file = model_dir / "points3D.txt"
    points = np.asarray([p["xyz"] for p in parse_points3D_txt(pts_file).values()]) if pts_file.is_file() else np.zeros((0, 3))
    return cameras, images, points


def run_s03x_posecheck(
    run_dir: Union[str, Path],
    capture_json_path: Optional[Union[str, Path]] = None,
    config_path: Optional[Union[str, Path]] = None,
    model_dir: Optional[Union[str, Path]] = None,
    force: bool = False,
    verbose: bool = True,
) -> Optional[Dict[str, Any]]:
    """Returns None when the gate is off (and nothing is written). Raises GateFailure on a failing verdict in gate 'fail'."""
    start = time.time()
    r_dir = Path(run_dir)
    config, config_hash = load_config(config_path)
    cfg = pc.merged_config(config.get("pose_check"))
    mode = pc.gate_mode(config.get("pose_check"))
    if mode == "off":
        if not force:
            return None
        mode = "fail"
    own_model = model_dir is None
    mdir = Path(model_dir) if model_dir else r_dir / "colmap" / "sparse" / "0"
    report_path = r_dir / "run_report.json"
    if not (mdir / "images.txt").is_file():
        if force:
            raise FileNotFoundError(f"no COLMAP text model in {mdir}")
        print(f"[s03x_posecheck] no text model in {mdir}: skipped")
        return None
    cameras, images, points = _load_model(mdir)
    capture = json.loads(Path(capture_json_path).read_text()) if capture_json_path else {}

    marks_file = pc.find_marks_file(r_dir, mdir)
    note = None
    if marks_file is None and cfg.get("try_aruco") and own_model and (r_dir / "frames").is_dir():
        try:
            from pipeline.tools import marks as mk
            found = mk.detect_aruco(r_dir, mk.DEFAULT_LABELS)
            if found:
                base = (r_dir / "colmap").resolve().parent   # variant run dirs symlink colmap: keep the marks with the base run
                mk.save_marks(base / mk.MARKS_NAME, found)
                marks_file = base / mk.MARKS_NAME
                note = f"ArUco markers found: {', '.join(sorted(found))}"
        except Exception as e:   # no OpenCV, no frames: fall back to the prior scale
            note = f"ArUco search skipped ({e})"
    marks = json.loads(marks_file.read_text()).get("marks", {}) if marks_file else {}

    fj = pc.find_frames_json(r_dir)
    fdoc = json.loads(fj.read_text()) if fj else None
    default_fps = float(config.get("frames", {}).get("candidate_fps", 2))
    times = pc.frame_times(fdoc, default_fps)

    unpruned = None
    up_dir = (r_dir / "colmap").resolve() / "sparse_unpruned" / mdir.name
    if own_model and (up_dir / "images.txt").is_file():
        unpruned = [im["name"] for im in parse_images_txt(up_dir / "images.txt").values()]

    result = pc.evaluate(images, cameras, points, capture, cfg, marks, times, unpruned)
    result["verdict"] = pc.verdict(result)
    result["gate"] = mode
    result["model_dir"] = str(mdir)
    if note:
        result["note"] = note

    names = [img["name"] for img in images.values()]
    img = pc.draw_top_view(result, capture.get("room_dims_m") or {}, names, times)
    plot = result.pop("_plot", None)
    out_dir = r_dir
    tag = "" if own_model else f"_{mdir.parent.name}_{mdir.name}"
    if img is not None:
        pc.write_png(out_dir / f"posecheck_top{tag}.png", img)
        result["top_view"] = f"posecheck_top{tag}.png"
    del plot
    (out_dir / f"posecheck{tag}.json").write_text(json.dumps(result, indent=2))

    if verbose:
        m = result["measures"]
        print(f"[s03x_posecheck] verdict {result['verdict'].upper()} (scale: {result['scale_source']}, up vs mean cam up {result['up_vs_mean_cam_up_deg']} deg)")
        for k, v in m.items():
            print(f"    {k}: {v}")
        for f in result["findings"]:
            print(f"    [{f['level'].upper()}] {f['check']}: {f['message']}")

    duration = time.time() - start
    metrics = {k: v for k, v in result.items() if k in ("verdict", "scale_source", "metres_per_unit", "measures", "findings")}
    if result["verdict"] == "fail" and mode == "fail" and own_model:
        fail_gate(gate="G3x", stage=STAGE, measured=metrics["measures"], threshold={k: cfg[k] for k in ("span_tol_pct", "rise_min_frac")},
                  message=pc.message_for(result), report_path=report_path, duration_s=duration, config_hash=config_hash, metrics=metrics)
    if own_model:
        record_stage_result(report_path=report_path, stage_name=STAGE, gate="G3x", status="passed", duration_s=duration,
                            input_hash=str(mdir), config_hash=config_hash, metrics=metrics,
                            gate_result={"passed": True, "measured": metrics["measures"], "threshold": {"gate": mode}})
        if result["verdict"] == "warn":
            print(f"[s03x_posecheck WARNING] {pc.message_for(result)}")
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--capture", default=None)
    ap.add_argument("--config", default=None)
    ap.add_argument("--model", default=None, help="COLMAP text model folder (default <run-dir>/colmap/sparse/0); use for re-solve variants")
    a = ap.parse_args(argv)
    try:
        res = run_s03x_posecheck(a.run_dir, a.capture, a.config, a.model, force=True)
    except GateFailure:
        return 1
    return 1 if res and res["verdict"] == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
