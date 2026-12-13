"""
Depth for the drone's free-space votes: a relative depth model matched to COLMAP's own 3D points, per photo.

The model (Depth Anything V2 Small, Apache-2.0) is loaded lazily and only on the GPU workstation; everything else
here is plain numpy so it can be tested without it. Metric depth per photo = scale/shift fit of the model's
relative inverse depth against the photo's COLMAP sparse points (robust, median-based).
"""

from __future__ import annotations

from typing import Any, Callable, Optional, Tuple

import numpy as np


def fit_inverse_depth(rel_inv: np.ndarray, uv: np.ndarray, z: np.ndarray, iters: int = 3) -> Optional[Tuple[float, float]]:
    """Fits 1/z = a * rel + b over the sparse points (u,v pixels, z metres) with trimmed least squares."""
    h, w = rel_inv.shape
    ok = (uv[:, 0] >= 0) & (uv[:, 0] < w) & (uv[:, 1] >= 0) & (uv[:, 1] < h) & (z > 0.1)
    if ok.sum() < 20:
        return None
    r = rel_inv[uv[ok, 1].astype(int), uv[ok, 0].astype(int)]
    y = 1.0 / z[ok]
    keep = np.ones(len(r), bool)
    a = b = 0.0
    for _ in range(iters):
        A = np.stack([r[keep], np.ones(keep.sum())], 1)
        a, b = np.linalg.lstsq(A, y[keep], rcond=None)[0]
        res = np.abs(a * r + b - y)
        keep = res <= np.percentile(res, 80)
    if a <= 0:
        return None
    return float(a), float(b)


def metric_depth(rel_inv: np.ndarray, uv: np.ndarray, z: np.ndarray) -> Optional[np.ndarray]:
    fit = fit_inverse_depth(rel_inv, uv, z)
    if fit is None:
        return None
    a, b = fit
    inv = a * rel_inv + b
    out = np.where(inv > 1e-3, 1.0 / np.maximum(inv, 1e-3), 0.0).astype(np.float32)
    return np.where(out < 30.0, out, 0.0)


def load_depth_model(device: str = "cuda") -> Callable[[np.ndarray], np.ndarray]:
    """Returns f(rgb uint8 HxWx3) -> relative inverse depth HxW. Needs torch + transformers (not in requirements)."""
    try:
        import torch
        from transformers import pipeline as hf_pipeline
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("drone depth needs `pip install torch transformers` and the model "
                           "depth-anything/Depth-Anything-V2-Small-hf (Apache-2.0), downloaded once") from e
    pipe = hf_pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device=0 if device == "cuda" else -1)

    def run(rgb: np.ndarray) -> np.ndarray:  # pragma: no cover
        from PIL import Image
        out = pipe(Image.fromarray(rgb))["predicted_depth"]
        arr = out.squeeze().cpu().numpy() if hasattr(out, "cpu") else np.asarray(out)
        import cv2
        return cv2.resize(arr, (rgb.shape[1], rgb.shape[0]))

    return run
