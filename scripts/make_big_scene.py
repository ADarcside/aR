#!/usr/bin/env python3
"""Test asset only (never publish): tile a published scene's SPZ files into a COLSxROWS grid of copies.

A stand-in for a venue-sized scene when measuring LOD / streaming. SPZ v3 stores each attribute as a
separate array, so tiling = repeat every array and shift the 24-bit fixed-point positions.
Usage: python scripts/make_big_scene.py <scene_dir> <out_dir> [cols=3] [rows=2] [scene_id]
Writes full.spz, lite.spz and a manifest.json (no grid, no tags) in out_dir.
"""
import gzip, hashlib, json, struct, sys
from pathlib import Path
import numpy as np

def tile(src: Path, dst: Path, cols: int, rows: int):
    raw = gzip.decompress(src.read_bytes())
    magic, ver, n, sh, frac, flags, _ = struct.unpack('<IIIBBBB', raw[:16])
    assert magic == 0x5053474E and ver in (2, 3), (hex(magic), ver)
    body = raw[16:]
    sh_dim = {0: 0, 1: 3, 2: 8, 3: 15}[sh]
    rot = 4 if ver == 3 else 3
    sizes = [('pos', 9 * n), ('alpha', n), ('col', 3 * n), ('scale', 3 * n), ('rot', rot * n), ('sh', sh_dim * 3 * n)]
    parts, o = {}, 0
    for k, s in sizes:
        parts[k] = body[o:o + s]; o += s
    assert o == len(body), (o, len(body))
    p = np.frombuffer(parts['pos'], np.uint8).reshape(n, 3, 3).astype(np.int32)
    v = p[..., 0] | (p[..., 1] << 8) | (p[..., 2] << 16)
    v = np.where(v >= 1 << 23, v - (1 << 24), v)  # signed
    scale = float(1 << frac)
    ext = (v.max(0) - v.min(0)) / scale
    step = np.array([ext[0] + 1.0, 0, ext[2] + 1.0]) * scale  # gap of 1 m, tile in the floor plane (x, z)
    out = {k: [] for k in parts}
    for r in range(rows):
        for c in range(cols):
            w = v + np.array([c * step[0], 0, r * step[2]], np.int64).astype(np.int32)
            w = (w & 0xFFFFFF).astype(np.uint32)
            b = np.stack([w & 255, (w >> 8) & 255, (w >> 16) & 255], -1).astype(np.uint8)
            out['pos'].append(b.tobytes())
            for k in ('alpha', 'col', 'scale', 'rot', 'sh'):
                out[k].append(parts[k])
    # rebuild per-attribute arrays across tiles: arrays are n*k bytes; tile copies are concatenated per attribute
    total = n * cols * rows
    body2 = b''.join(b''.join(out[k]) for k, _ in sizes)
    hdr = struct.pack('<IIIBBBB', magic, ver, total, sh, frac, flags, 0)
    dst.write_bytes(gzip.compress(hdr + body2, 6))
    return total

def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    cols = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    rows = int(sys.argv[4]) if len(sys.argv) > 4 else 2
    sid = sys.argv[5] if len(sys.argv) > 5 else 'scn_bigtest'
    out.mkdir(parents=True, exist_ok=True)
    man = json.loads((src / 'manifest.json').read_text())
    table = {}
    for key, kind, name in (('full', 'splat_full', 'full.spz'), ('lite', 'splat_lite', 'lite.spz')):
        g = tile(src / name, out / name, cols, rows)
        data = (out / name).read_bytes()
        aid = man['assets'][key]
        table[aid] = {**man['asset_table'][aid], 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data), 'gaussians': g}
    man['scene_id'] = sid
    man['assets'] = {k: man['assets'][k] for k in ('full', 'lite')}
    man['asset_table'] = table
    man.pop('pois', None)
    (out / 'manifest.json').write_text(json.dumps(man, indent=2))
    print(f"wrote {out} ({cols}x{rows}): full {table[man['assets']['full']]['gaussians']} splats")

if __name__ == '__main__':
    main()
