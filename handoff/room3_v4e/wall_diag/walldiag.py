import sys, json, numpy as np, cv2
sys.path.insert(0, '/home/aditya/aR-try')
from pathlib import Path
from pipeline import floaters as fl, wall_cover as wc, floor_paint as fp, ceiling_paint as cp
from pipeline.common import load_config
OUT = Path(__file__).parent
V4C, V4E = Path('/home/aditya/aR/runs/room3_v4c'), Path('/home/aditya/aR/runs/room3_v4e')
conf = load_config('/home/aditya/aR-try/pipeline/config/room3/lab_dense.yaml')[0]
cfg = wc.merged_config(conf.get('wall_cover', {}))
pad = float(conf.get('normalize', {}).get('room_box_pad_m', 0.3))
t4e = json.loads((V4E / 'transform.json').read_text())
m = np.array(t4e['world_from_splat'], float).reshape(4, 4).T
box = cp.room_box_from_metrics(t4e['metrics'], pad)
top = float(t4e['metrics']['ceiling_paint']['sheet_y_m'])
data, names = fl.read_ply(V4C / 'clean.ply')
nb = int(np.load(V4C / 'floor_backing_lite.npz')['full_rows'])
data = data[:len(data) - nb]          # pre-wall state: v4c clean.ply without its appended floor/ceiling sheet rows
scene = fl.Scene.from_splat(data, names, m)
ix = {k: i for i, k in enumerate(names)}
xyz = data[:, [ix['x'], ix['y'], ix['z']]].astype(np.float64); op = 1 / (1 + np.exp(-data[:, ix['opacity']]))
cams = fp.world_cameras(V4E, m, xyz[op >= 0.5])
keep = np.ones(len(scene), bool)
print('room box', box, 'top', top, 'gaussians', len(scene), 'frame_every', cfg['frame_every'])
res = {}
for wl in wc.walls(box):
    if wl['name'] not in ('x0', 'x1', 'z1'): continue
    opening, t, _ = wc.wall_tiles(scene, keep, wl, top, cfg)
    h0, h1 = (float(v) * top for v in cfg['colour_heights'])
    p, shape = wc.plane_grid(wl['axis'], wl['at'], {wl['u']: (wl['lo'], wl['hi']), 1: (0.0, top)}, float(cfg['colour_step_m']))
    iu = np.clip(((p[:, wl['u']] - wl['lo']) / t).astype(np.int64), 0, opening.shape[1] - 1)
    iy = np.clip((p[:, 1] / t).astype(np.int64), 0, opening.shape[0] - 1)
    occ = (keep & (scene.op > float(cfg['solid_opacity'])) & (wc.inside_depth(scene.w, wl) > float(cfg['occluder_gap_m']))
           & (scene.sc.max(1) <= float(cfg['fog_size_m'])))
    pcfg = fp.merged_config({**{k: cfg[k] for k in ('max_occlusion', 'min_cos', 'top_views', 'render_div', 'frame_every', 'workers')},
                             'occluder_opacity': cfg['solid_opacity'], 'normal_axis': wl['axis']})
    _, col, seen, _ = fp.paint_colours(scene, keep, None, cams, V4E / 'frames', pcfg, print, p=p, occ=occ, shape=(1, len(p)))
    ok = ~opening[iy, iu]   # the real code drops opening tiles before painting; keep them here for the table, flag them
    lum = col @ np.array([0.299, 0.587, 0.114])
    band = seen & ok & (p[:, 1] > h0) & (p[:, 1] < h1)
    ref = float(np.median(lum[band]))
    res[wl['name']] = dict(p=p, shape=shape, lum=lum, seen=seen, col=col, opening=opening, iu=iu, iy=iy, ref=ref, wl=wl, t=t)
    np.savez(OUT / f"wall_{wl['name']}.npz", p=p, lum=lum, seen=seen, col=col, opening=opening, iu=iu, iy=iy, ref=ref, shape=shape)
    print(wl['name'], 'ref', round(ref, 3), 'seen', int(seen.sum()), '/', len(p))
