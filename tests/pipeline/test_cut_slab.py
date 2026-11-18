import struct
from pathlib import Path
import numpy as np
import pytest

from pipeline.tools.cut_slab import cut_ply, cut_points3D, cut_images


def make_tiny_ply(path: Path, xyz_pts: np.ndarray) -> None:
    """Creates a minimal valid binary little-endian PLY with x, y, z float32 properties."""
    n = len(xyz_pts)
    header = (
        "ply\n"
        "format binary_little_endian 1.0\n"
        f"element vertex {n}\n"
        "property float x\n"
        "property float y\n"
        "property float z\n"
        "end_header\n"
    )
    data = np.ascontiguousarray(xyz_pts, dtype="<f4")
    with open(path, "wb") as f:
        f.write(header.encode("ascii"))
        f.write(data.tobytes())


def read_tiny_ply(path: Path) -> np.ndarray:
    raw = path.read_bytes()
    idx = raw.index(b"end_header\n") + len(b"end_header\n")
    return np.frombuffer(raw[idx:], dtype="<f4").reshape(-1, 3)


def test_cut_ply_direct(tmp_path: Path):
    in_ply = tmp_path / "in.ply"
    out_ply = tmp_path / "out.ply"

    # Points along x axis:
    # 0: -4.0 (x < c=-2.52 -> should shift to -4.0 + 3.69 = -0.31)
    # 1: -3.0 (x < c=-2.52 -> should shift to -3.0 + 3.69 = +0.69)
    # 2: -1.0 (inside [-2.52, 1.17] -> deleted)
    # 3:  0.0 (inside [-2.52, 1.17] -> deleted)
    # 4: +2.0 (x >= 1.17 -> kept unchanged at +2.0)
    pts = np.array([
        [-4.0, 0.5, 0.0],
        [-3.0, 0.5, 0.0],
        [-1.0, 0.5, 0.0],
        [ 0.0, 0.5, 0.0],
        [ 2.0, 0.5, 0.0],
    ], dtype=np.float32)
    make_tiny_ply(in_ply, pts)

    stats = cut_ply(in_ply, out_ply, axis=0, c=-2.520, delta=3.69)
    assert stats["gaussians_in"] == 5
    assert stats["deleted"] == 2
    assert stats["shifted"] == 2
    assert stats["kept"] == 3

    out_pts = read_tiny_ply(out_ply)
    assert len(out_pts) == 3
    # Check shifted coordinates
    assert np.isclose(out_pts[0, 0], -0.31, atol=1e-5)
    assert np.isclose(out_pts[1, 0],  0.69, atol=1e-5)
    assert np.isclose(out_pts[2, 0],  2.00, atol=1e-5)
    # Check untouched y, z
    assert np.allclose(out_pts[:, 1], 0.5)
    assert np.allclose(out_pts[:, 2], 0.0)


def test_cut_ply_with_world_transform(tmp_path: Path):
    in_ply = tmp_path / "in.ply"
    out_ply = tmp_path / "out.ply"

    # Scale = 2.0 in world frame, world_from_splat: p_w = 2.0 * p_s
    # In splat frame:
    # 0: -2.0 (world x = -4.0 < c=-2.52 -> shifted in world to -0.31 -> splat -0.155)
    # 1: -0.5 (world x = -1.0 in [-2.52, 1.17] -> deleted)
    # 2: +1.0 (world x = +2.0 >= 1.17 -> kept at +1.0)
    pts = np.array([
        [-2.0, 0.0, 0.0],
        [-0.5, 0.0, 0.0],
        [ 1.0, 0.0, 0.0],
    ], dtype=np.float32)
    make_tiny_ply(in_ply, pts)

    m = np.eye(4)
    m[0, 0] = 2.0
    m[1, 1] = 2.0
    m[2, 2] = 2.0

    stats = cut_ply(in_ply, out_ply, axis=0, c=-2.520, delta=3.69, world_from_splat=m)
    assert stats["gaussians_in"] == 3
    assert stats["deleted"] == 1
    assert stats["shifted"] == 1
    assert stats["kept"] == 2

    out_pts = read_tiny_ply(out_ply)
    assert len(out_pts) == 2
    assert np.isclose(out_pts[0, 0], -0.31 / 2.0, atol=1e-5)
    assert np.isclose(out_pts[1, 0], 1.0, atol=1e-5)
