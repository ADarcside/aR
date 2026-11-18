"""
Namma Space: pipeline/tools/cut_slab.py
Cuts a slab along an axis from a 3D Gaussian Splat PLY and COLMAP model,
shifting the negative-axis side by +delta to close the gap.

Usage:
  python -m pipeline.tools.cut_slab \\
      --input-ply runs/room2_v1/splat.ply \\
      --output-ply runs/room2_v2_cut/splat.ply \\
      --axis 0 -c -2.520 --delta 3.69 \\
      --transform runs/room2_v1/transform.json \\
      --points3d-in runs/room2_v1/colmap/sparse/0/points3D.txt \\
      --points3d-out runs/room2_v2_cut/colmap/sparse/0/points3D.txt \\
      --images-in runs/room2_v1/colmap/sparse/0/images.txt \\
      --images-out runs/room2_v2_cut/colmap/sparse/0/images.txt \\
      --dataparser-transforms runs/room2_v1/dataparser_transforms.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np

from pipeline import normalize as nz
from pipeline.stages.s05_export import read_ply_gaussian_header


def cut_ply(
    src_ply: Union[str, Path],
    dst_ply: Union[str, Path],
    axis: int = 0,
    c: float = 0.0,
    delta: float = 0.0,
    world_from_splat: Optional[np.ndarray] = None,
) -> Dict[str, int]:
    """
    Cuts slab [c, c + delta] along `axis`.
    Points with coordinate in [c, c + delta] are deleted.
    Points with coordinate < c have coordinate += delta.
    If world_from_splat (4x4) is given, condition is evaluated in world metric space,
    and the shift is mapped back to splat coordinates via M^-1.
    """
    src_path = Path(src_ply)
    dst_path = Path(dst_ply)
    if not src_path.is_file():
        raise FileNotFoundError(f"PLY file not found: {src_path}")

    header = read_ply_gaussian_header(src_path)
    n_verts = header["num_vertices"]
    n_props = len(header["properties"])
    prop_names = header["property_names"]
    idx = {name: i for i, name in enumerate(prop_names)}

    with open(src_path, "rb") as f:
        f.seek(header["data_offset"])
        raw = f.read(n_verts * n_props * 4)

    data = np.frombuffer(raw, dtype="<f4").reshape((n_verts, n_props)).copy()
    xyz = data[:, [idx["x"], idx["y"], idx["z"]]].astype(np.float64)

    if world_from_splat is not None:
        m = np.asarray(world_from_splat, dtype=np.float64)
        w_xyz = nz.apply(m, xyz)
        w_coord = w_xyz[:, axis]
        cut_mask = (w_coord >= c) & (w_coord < c + delta)
        shift_mask = w_coord < c
        # Shift in splat frame: delta along axis in world frame mapped back by M^-1
        delta_w = np.zeros(3, dtype=np.float64)
        delta_w[axis] = delta
        m_rot = m[:3, :3]
        delta_s = np.linalg.solve(m_rot, delta_w)
        data[shift_mask, idx["x"]] += delta_s[0]
        data[shift_mask, idx["y"]] += delta_s[1]
        data[shift_mask, idx["z"]] += delta_s[2]
    else:
        coord = xyz[:, axis]
        cut_mask = (coord >= c) & (coord < c + delta)
        shift_mask = coord < c
        data[shift_mask, idx[prop_names[axis]]] += delta

    keep = ~cut_mask
    kept_data = np.ascontiguousarray(data[keep], dtype="<f4")

    # Rewrite PLY
    raw_header_bytes = src_path.read_bytes()[:header["data_offset"]]
    end = raw_header_bytes.index(b"end_header") + len(b"end_header")
    end = raw_header_bytes.index(b"\n", end) + 1
    lines = raw_header_bytes[:end].decode("ascii").splitlines(keepends=True)
    out_lines = []
    for line in lines:
        if line.startswith("element vertex"):
            line = f"element vertex {kept_data.shape[0]}\n"
        out_lines.append(line)

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with open(dst_path, "wb") as f:
        f.write("".join(out_lines).encode("ascii"))
        f.write(kept_data.tobytes())

    return {
        "gaussians_in": int(n_verts),
        "deleted": int(cut_mask.sum()),
        "shifted": int(shift_mask.sum()),
        "kept": int(keep.sum()),
    }


def compute_colmap_world_transform(
    run_dir: Path,
    world_from_splat: np.ndarray,
    dataparser_json: Optional[Union[str, Path]] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Computes W_c (COLMAP -> World 4x4) and delta_colmap vector for shifting.
    """
    from pipeline.stages.s03_poses import parse_points3D_txt
    sp = run_dir / "colmap" / "sparse" / "0"
    pts = np.asarray([p["xyz"] for p in parse_points3D_txt(sp / "points3D.txt").values()])
    dp_path = Path(dataparser_json) if dataparser_json else next(iter(sorted(run_dir.rglob("dataparser_transforms.json"))))
    dp = json.loads(dp_path.read_text())

    # Find splat points to match frame
    from pipeline.stages.s05_export import read_ply_gaussians_numpy
    ply_path = next(p for p in (run_dir / "splat.ply", run_dir / "clean.ply") if p.is_file())
    ply = read_ply_gaussians_numpy(ply_path)
    idx = {n: i for i, n in enumerate(ply["property_names"])}
    op = nz.sigmoid(ply["data"][:, idx["opacity"]].astype(np.float64))
    splat_xyz = ply["data"][op >= 0.5][:, [idx["x"], idx["y"], idx["z"]]].astype(np.float64)

    t, s, frame, errs = nz.choose_colmap_frame(dp, pts, splat_xyz)
    a = np.eye(4)
    a[:3, :4] = s * t
    wc = np.asarray(world_from_splat, dtype=np.float64) @ a
    return wc, a


def cut_points3D(
    src_points3D: Union[str, Path],
    dst_points3D: Union[str, Path],
    W_c: np.ndarray,
    axis: int = 0,
    c: float = 0.0,
    delta: float = 0.0,
) -> Dict[str, int]:
    """
    Cuts points3D.txt in world frame.
    W_c: 4x4 matrix mapping COLMAP coordinates to World frame.
    """
    src_path = Path(src_points3D)
    dst_path = Path(dst_points3D)
    if not src_path.is_file():
        raise FileNotFoundError(f"points3D file not found: {src_path}")

    # Delta vector in COLMAP frame: W_c[:3, :3]^-1 * [delta along axis]
    delta_w = np.zeros(3, dtype=np.float64)
    delta_w[axis] = delta
    delta_col = np.linalg.solve(W_c[:3, :3], delta_w)

    lines = src_path.read_text(encoding="utf-8").splitlines()
    out_lines = []
    n_in = 0
    n_del = 0
    n_shift = 0
    n_kept = 0

    for line in lines:
        sline = line.strip()
        if not sline or sline.startswith("#"):
            out_lines.append(line)
            continue
        parts = sline.split()
        if len(parts) < 8:
            out_lines.append(line)
            continue

        n_in += 1
        pid = parts[0]
        xyz = np.array([float(parts[1]), float(parts[2]), float(parts[3])], dtype=np.float64)
        w_xyz = W_c[:3, :3] @ xyz + W_c[:3, 3]

        if c <= w_xyz[axis] < c + delta:
            n_del += 1
            continue  # delete point

        if w_xyz[axis] < c:
            xyz += delta_col
            n_shift += 1
            parts[1] = f"{xyz[0]:.12f}"
            parts[2] = f"{xyz[1]:.12f}"
            parts[3] = f"{xyz[2]:.12f}"
            line = " ".join(parts)

        n_kept += 1
        out_lines.append(line)

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return {"points_in": n_in, "deleted": n_del, "shifted": n_shift, "kept": n_kept}


def cut_images(
    src_images: Union[str, Path],
    dst_images: Union[str, Path],
    W_c: np.ndarray,
    axis: int = 0,
    c: float = 0.0,
    delta: float = 0.0,
) -> Dict[str, int]:
    """
    Cuts images.txt in world frame.
    Removes cameras with world center in [c, c + delta].
    Shifts cameras with world center < c by delta_col and updates tvec = -R * c_new.
    """
    src_path = Path(src_images)
    dst_path = Path(dst_images)
    if not src_path.is_file():
        raise FileNotFoundError(f"images file not found: {src_path}")

    delta_w = np.zeros(3, dtype=np.float64)
    delta_w[axis] = delta
    delta_col = np.linalg.solve(W_c[:3, :3], delta_w)

    raw_lines = src_path.read_text(encoding="utf-8").splitlines()
    out_lines = []
    i = 0
    n_in = 0
    n_del = 0
    n_shift = 0
    n_kept = 0

    while i < len(raw_lines):
        line = raw_lines[i]
        sline = line.strip()
        if not sline or sline.startswith("#"):
            out_lines.append(line)
            i += 1
            continue

        parts = sline.split()
        if len(parts) < 10:
            out_lines.append(line)
            i += 1
            continue

        n_in += 1
        # Line 1: IMAGE_ID, QW, QX, QY, QZ, TX, TY, TZ, CAMERA_ID, NAME
        # Line 2: POINTS2D[]
        line2 = raw_lines[i + 1] if i + 1 < len(raw_lines) else ""
        i += 2

        qvec = [float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4])]
        tvec = np.array([float(parts[5]), float(parts[6]), float(parts[7])], dtype=np.float64)
        r = nz.qvec_to_rotmat(qvec)
        c_col = -r.T @ tvec
        c_w = W_c[:3, :3] @ c_col + W_c[:3, 3]

        if c <= c_w[axis] < c + delta:
            n_del += 1
            continue  # delete both line 1 and line 2

        if c_w[axis] < c:
            c_col_new = c_col + delta_col
            tvec_new = -r @ c_col_new
            parts[5] = f"{tvec_new[0]:.12f}"
            parts[6] = f"{tvec_new[1]:.12f}"
            parts[7] = f"{tvec_new[2]:.12f}"
            line = " ".join(parts)
            n_shift += 1

        n_kept += 1
        out_lines.append(line)
        out_lines.append(line2)

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return {"cameras_in": n_in, "deleted": n_del, "shifted": n_shift, "kept": n_kept}


def main():
    parser = argparse.ArgumentParser(description="Cut a slab along an axis from splat PLY and COLMAP files.")
    parser.add_argument("--input-ply", "-i", required=True)
    parser.add_argument("--output-ply", "-o", required=True)
    parser.add_argument("--axis", type=int, default=0, help="Coordinate axis (0=x, 1=y, 2=z)")
    parser.add_argument("-c", type=float, required=True, help="Start coordinate of slab to cut")
    parser.add_argument("--delta", type=float, required=True, help="Width of slab to cut")
    parser.add_argument("--transform", default=None, help="transform.json with world_from_splat matrix")
    parser.add_argument("--run-dir", default=None, help="Run dir containing colmap/ and dataparser_transforms.json")
    parser.add_argument("--points3d-in", default=None)
    parser.add_argument("--points3d-out", default=None)
    parser.add_argument("--images-in", default=None)
    parser.add_argument("--images-out", default=None)
    parser.add_argument("--dataparser-transforms", default=None)
    args = parser.parse_args()

    w_from_s = None
    if args.transform:
        tr = json.loads(Path(args.transform).read_text())
        w_from_s = np.asarray(tr["world_from_splat"], dtype=np.float64).reshape(4, 4).T

    stats_ply = cut_ply(args.input_ply, args.output_ply, args.axis, args.c, args.delta, w_from_s)
    print(f"[cut_slab] PLY: in={stats_ply['gaussians_in']}, deleted={stats_ply['deleted']}, shifted={stats_ply['shifted']}, kept={stats_ply['kept']}")

    if (args.points3d_in and args.points3d_out) or (args.images_in and args.images_out):
        if w_from_s is None:
            raise ValueError("Cutting points3D or images requires --transform with world_from_splat")
        run_dir = Path(args.run_dir) if args.run_dir else Path(args.input_ply).parent
        W_c, _ = compute_colmap_world_transform(run_dir, w_from_s, args.dataparser_transforms)

        if args.points3d_in and args.points3d_out:
            stats_pts = cut_points3D(args.points3d_in, args.points3d_out, W_c, args.axis, args.c, args.delta)
            print(f"[cut_slab] Points3D: in={stats_pts['points_in']}, deleted={stats_pts['deleted']}, shifted={stats_pts['shifted']}, kept={stats_pts['kept']}")

        if args.images_in and args.images_out:
            stats_imgs = cut_images(args.images_in, args.images_out, W_c, args.axis, args.c, args.delta)
            print(f"[cut_slab] Cameras: in={stats_imgs['cameras_in']}, deleted={stats_imgs['deleted']}, shifted={stats_imgs['shifted']}, kept={stats_imgs['kept']}")


if __name__ == "__main__":
    main()
