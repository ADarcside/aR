"""
Tests for the pose geometry check G3x (pipeline/posecheck.py, stages/s03x_posecheck.py) and the far-match filter
(pipeline/colmap_matches.py). SYNTHETIC data only (tests/pipeline/hall_run.py): a tiered hall with a front strip, two
aisles and a back walkway, and the 15 Dec fold (seating depth ~3 m, back walkway at x = -13 m at front-floor height).
"""

import json
import sqlite3
from pathlib import Path

import numpy as np
import pytest

from pipeline import colmap_matches as cm
from pipeline import normalize as nz
from pipeline import posecheck as pc
from pipeline.common import GateFailure, load_config
from pipeline.stages.s03_poses import parse_cameras_txt, parse_images_txt, parse_points3D_txt
from pipeline.stages import s03x_posecheck as stage
from tests.fixtures import make_tiered_hall as mh
from tests.pipeline import hall_run as hr
from tests.pipeline.test_s06 import build_run, room_points_world, rot_x, rot_y, rotmat_to_qvec


def gate_cfg(tmp_path, gate="fail", extra=""):
    p = Path(tmp_path) / f"posecheck_{gate}.yaml"
    p.write_text(f"pose_check:\n  gate: {gate}\n{extra}")
    return p


def load(run):
    sp = run / "colmap" / "sparse" / "0"
    return (parse_cameras_txt(sp / "cameras.txt"), parse_images_txt(sp / "images.txt"),
            np.asarray([p["xyz"] for p in parse_points3D_txt(sp / "points3D.txt").values()]))


# ------------------------------------------------------------------ up from the camera right vectors

def make_pitched_images(pitch_deg, n=60, seed=0):
    rng = np.random.default_rng(seed)
    r_wc = rot_x(np.radians(110)) @ rot_y(np.radians(35))
    images = {}
    for k in range(n):
        yaw = rng.normal(0.0, 0.3)   # a walk: everybody faces about the same way
        p = np.radians(pitch_deg)
        fwd = np.array([np.cos(p) * np.cos(yaw), np.sin(p), np.cos(p) * np.sin(yaw)])   # all pitched down by pitch_deg
        right = np.cross(fwd, [0.0, 1.0, 0.0]); right /= np.linalg.norm(right)
        down = np.cross(fwd, right)
        r_w2c = (r_wc @ np.vstack([right, down, fwd]).T).T
        images[k] = {"qvec": rotmat_to_qvec(r_w2c), "tvec": [0.0, 0.0, 0.0], "name": f"f{k}.jpg"}
    return images, r_wc


def test_up_from_camera_right_is_pitch_proof():
    images, r_wc = make_pitched_images(-20.0)
    true_up = r_wc @ np.array([0.0, 1.0, 0.0])
    up, dev = nz.up_from_camera_right(images)
    assert np.degrees(np.arccos(np.clip(up @ true_up, -1, 1))) < 0.5
    _, ups, _ = nz.camera_centers_and_ups(images)
    mean_up = ups.mean(axis=0); mean_up /= np.linalg.norm(mean_up)
    assert np.degrees(np.arccos(np.clip(mean_up @ true_up, -1, 1))) > 10     # the mean camera up is off by more
    assert dev > 10


# ------------------------------------------------------------------ the hall

def test_normal_hall_passes_with_marks(tmp_path):
    run, cap, _, _ = hr.build_hall_run(tmp_path)
    res = stage.run_s03x_posecheck(run, cap, gate_cfg(tmp_path))
    assert res["verdict"] == "pass", res["findings"]
    assert res["scale_source"] == "marks"
    assert res["metres_per_unit"] == pytest.approx(hr.TRUE_SCALE, rel=0.02)
    rise = mh.row_height(mh.ROWS - 1)
    assert res["measures"]["camera_height_spread_m"] == pytest.approx(rise, abs=0.3)
    assert (run / "posecheck.json").is_file() and (run / "posecheck_top.png").is_file()
    assert json.loads((run / "run_report.json").read_text())["stages"]["s03x_posecheck"]["status"] == "passed"


def test_folded_hall_fails_on_span_and_rise(tmp_path):
    run, cap, _, _ = hr.build_hall_run(tmp_path, fold=True)
    with pytest.raises(GateFailure) as e:
        stage.run_s03x_posecheck(run, cap, gate_cfg(tmp_path))
    assert "folded" in e.value.message
    doc = json.loads((run / "posecheck.json").read_text())
    checks = {f["check"] for f in doc["findings"] if f["level"] == "fail"}
    assert {"path_span", "tier_rise"} <= checks
    assert doc["measures"]["path_span_m"]["long"] > 22
    assert doc["measures"]["camera_height_spread_m"] < 0.6 * mh.row_height(mh.ROWS - 1)
    png = (run / "posecheck_top.png").read_bytes()
    assert png.startswith(b"\x89PNG") and len(png) > 1000
    rep = json.loads((run / "run_report.json").read_text())["stages"]["s03x_posecheck"]
    assert rep["status"] == "failed" and rep["gate"] == "G3x"


def test_folded_hall_without_marks_only_warns(tmp_path):
    run, cap, _, _ = hr.build_hall_run(tmp_path, fold=True, marks=False)
    res = stage.run_s03x_posecheck(run, cap, gate_cfg(tmp_path))      # must not raise
    assert res["scale_source"] == "prior"
    assert res["verdict"] == "warn"
    assert res["findings"] and all(f["level"] == "warn" for f in res["findings"])
    assert any(f["check"] == "path_span" for f in res["findings"])


def test_gate_warn_never_stops_even_with_marks(tmp_path):
    run, cap, _, _ = hr.build_hall_run(tmp_path, fold=True)
    res = stage.run_s03x_posecheck(run, cap, gate_cfg(tmp_path, "warn"))
    assert res["verdict"] == "fail" and res["gate"] == "warn"           # the verdict is reported, the run continues
    assert json.loads((run / "run_report.json").read_text())["stages"]["s03x_posecheck"]["status"] == "passed"


def test_gate_off_does_nothing(tmp_path):
    run, cap, _, _ = hr.build_hall_run(tmp_path, fold=True)
    assert stage.run_s03x_posecheck(run, cap, gate_cfg(tmp_path, "off")) is None      # YAML reads `off` as False
    assert stage.run_s03x_posecheck(run, cap, None) is None                            # default.yaml has no pose_check
    assert not (run / "posecheck.json").exists() and not (run / "run_report.json").exists()


def test_flat_room_with_gate_fail_passes(tmp_path):
    run, pts, _ = build_run(tmp_path, room_points_world(np.random.default_rng(1)))
    cap = json.loads((run / "capture.json").read_text())
    cap["room_dims_m"] = {"width": 4.0, "length": 5.0, "height": 2.6}
    (run / "capture.json").write_text(json.dumps(cap))
    res = stage.run_s03x_posecheck(run, run / "capture.json", gate_cfg(tmp_path))
    assert res["verdict"] == "pass", res["findings"]
    assert res["scale_source"] == "marks"
    assert "camera_height_spread_m" not in res["measures"]       # no tier_rise_m: the rise check does not run


def test_cli_exit_codes_and_variant_model(tmp_path, capsys):
    run, cap, _, _ = hr.build_hall_run(tmp_path, fold=True)
    assert stage.main(["--run-dir", str(run), "--capture", str(cap)]) == 1          # CLI always runs, fails on the fold
    good, gcap, _, _ = hr.build_hall_run(tmp_path / "ok")
    assert stage.main(["--run-dir", str(good), "--capture", str(gcap)]) == 0
    # a re-solved variant: another model folder checked with the run's marks and frames.json; it never touches run_report.json
    variant = run / "variants" / "v1" / "0"
    variant.mkdir(parents=True)
    for f in ("cameras.txt", "images.txt", "points3D.txt"):
        (variant / f).write_text((run / "colmap" / "sparse" / "0" / f).read_text())
    before = (run / "run_report.json").read_text()
    assert stage.main(["--run-dir", str(run), "--capture", str(cap), "--model", str(variant)]) == 1
    assert (run / "posecheck_v1_0.json").is_file() and (run / "posecheck_top_v1_0.png").is_file()
    assert (run / "run_report.json").read_text() == before
    assert "[FAIL] path_span" in capsys.readouterr().out


def test_jumps_and_pruned_block_are_reported(tmp_path):
    run, cap, _, _ = hr.build_hall_run(tmp_path)
    cameras, images, points = load(run)
    capture = json.loads(cap.read_text())
    marks = json.loads((run / "marks_2d.json").read_text())["marks"]
    times = pc.frame_times(json.loads((run / "frames.json").read_text()))
    # teleport one camera 6 m away from its neighbours (a jump), and report 30 consecutive cameras as pruned
    k = sorted(images)[40]
    q = images[k]["tvec"]
    images[k] = {**images[k], "tvec": [q[0] + 2.4, q[1], q[2]]}
    names = [im["name"] for im in images.values()]
    unpruned = names + [f"frame_{i:06d}.jpg" for i in range(900, 930)]
    res = pc.evaluate(images, cameras, points, capture, pc.merged_config({"gate": "fail"}), marks, times, unpruned)
    by = {f["check"]: f for f in res["findings"]}
    assert "jumps" in by and by["jumps"]["worst"][0]["metres"] > 3.0 and by["jumps"]["worst"][0]["video_time"]
    assert "pruned_block" in by and res["measures"]["pruned_block_frames"] == 30


# ------------------------------------------------------------------ far-match filter

def make_db(path, names, pairs):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE images (image_id INTEGER PRIMARY KEY, name TEXT)")
    con.execute("CREATE TABLE two_view_geometries (pair_id INTEGER PRIMARY KEY, rows INTEGER, cols INTEGER, data BLOB, config INTEGER)")
    con.executemany("INSERT INTO images VALUES (?, ?)", [(i + 1, n) for i, n in enumerate(names)])
    con.executemany("INSERT INTO two_view_geometries VALUES (?, ?, 2, NULL, 2)",
                    [(a * cm.PAIR_MOD + b, rows) for a, b, rows in pairs])   # pair_id = image_id1 * 2147483647 + image_id2
    con.commit(); con.close()


def count(path):
    con = sqlite3.connect(path)
    n = con.execute("SELECT COUNT(*) FROM two_view_geometries").fetchone()[0]
    con.close()
    return n


def test_far_match_filter(tmp_path):
    db = tmp_path / "colmap.db"
    names = [f"f{i}.jpg" for i in range(1, 7)]
    times = {n: 10.0 * i for i, n in enumerate(names)}     # 0, 10, 20, ... 50 s
    # near weak (1-2, 10 s apart), near strong, far strong (1-5, 40 s), far weak (1-6 and 2-6), far weaker (3-6)
    make_db(db, names, [(1, 2, 12), (2, 3, 400), (1, 5, 300), (1, 6, 40), (2, 6, 60), (3, 6, 119)])
    assert cm.pair_id_to_image_ids(3 * cm.PAIR_MOD + 6) == (3, 6)
    dry = cm.filter_far_pairs(db, times, 20.0, 120, dry_run=True)
    assert count(db) == 6 and not cm.prefilter_path(db).exists()          # a dry run changes nothing
    assert dry["far_pairs"] == 4 and dry["far_pairs_removed"] == 3 and dry["far_pairs_kept"] == 1
    assert dry["far_inlier_histogram"]["250-500"] == 1
    res = cm.filter_far_pairs(db, times, 20.0, 120)
    assert count(db) == 3 and cm.prefilter_path(db).is_file()
    assert res["frames_without_any_link"] == 2 and res["frames_without_far_link"] == 4   # frames 4 and 6 lost every link
    again = cm.filter_far_pairs(db, times, 20.0, 50)                      # other threshold: starts from the .prefilter copy
    assert count(db) == 5 and again["far_pairs_removed"] == 1             # only the 40-inlier pair is below 50
    assert cm.filter_far_pairs(db, {}, 20.0, 120)["far_pairs_removed"] == 0   # no times: everything counts as near


def test_matchfilter_tool_dry_run(tmp_path, capsys):
    from pipeline.tools import matchfilter
    run = tmp_path / "run"; run.mkdir()
    names = [f"frame_{i:06d}.jpg" for i in range(1, 5)]
    make_db(run / "colmap.db", names, [(1, 2, 500), (1, 4, 10)])
    (run / "frames.json").write_text(json.dumps({"metrics": {"candidate_fps": 2.0}, "frames": [
        {"frame_id": n, "source_candidate": f"cand_{100 * i:06d}.jpg"} for i, n in enumerate(names)]}))
    assert matchfilter.main(["--run-dir", str(run), "--near-s", "20", "--min-inliers", "120", "--dry-run"]) == 0
    assert "would remove 1 of 2 far pairs" in capsys.readouterr().out
    assert count(run / "colmap.db") == 2
