import sys, json, numpy as np, cv2
sys.path.insert(0, '/home/aditya/aR-try'); sys.path.insert(0, '/tmp/claude-1002/-home-aditya-aR/34b57caa-4f7f-539d-946e-a5f67530250f/scratchpad/v4d')
from pathlib import Path
from pipeline import floaters as fl, wall_cover as wc, floor_paint as fp, ceiling_paint as cp
from pipeline.common import load_config
import sh as SH
OUT = Path(__file__).parent
V4C, V4E = Path('/home/aditya/aR/runs/room3_v4c'), Path('/home/aditya/aR/runs/room3_v4e')
conf = load_config('/home/aditya/aR-try/pipeline/config/room3/lab_dense.yaml')[0]
cfg = conf['wall_cover']; pad = float(conf.get('normalize', {}).get('room_box_pad_m', 0.3))
t = json.loads((V4E / 'transform.json').read_text()); m = np.array(t['world_from_splat'], float).reshape(4, 4).T
rw = m[:3, :3] / np.linalg.norm(m[:3, 0])
box = cp.room_box_from_metrics(t['metrics'], pad); top = 2.846
data, names = fl.read_ply(V4C / 'clean.ply'); nb = int(np.load(V4C / 'floor_backing_lite.npz')['full_rows']); room = len(data) - nb
ix = {k: i for i, k in enumerate(names)}
full = fl.Scene.from_splat(data, names, m)
dc = data[:, [ix[f'f_dc_{i}'] for i in range(3)]].astype(np.float32)
rest = data[:, [ix[f'f_rest_{i}'] for i in range(45)]].astype(np.float32).reshape(-1, 3, 15)
pre = fl.Scene(full.w[:room], full.op[:room], full.sc[:room], full.cov[:room], full.col[:room])
xyz = data[:room, [ix['x'], ix['y'], ix['z']]].astype(np.float64); op = 1 / (1 + np.exp(-data[:room, ix['opacity']]))
cams = fp.world_cameras(V4E, m, xyz[op >= 0.5])
keep, sheets, stats = wc.wall_cover(pre, np.ones(room, bool), box, cfg, top, cams, V4E / 'frames', log=lambda *a: None)
json.dump(stats, open(OUT / 'cover_stats.json', 'w'), indent=1)
for c in stats['covers']: print(c)
print('cover_rgb', stats['cover_rgb'], 'removed', stats['removed'], 'sheet', stats['sheet'], 'walls', stats['walls'], 'fog', stats.get('fog_removed'))
# after scene: kept room rows + v4c floor/ceiling rows + cover sheets
kidx = np.r_[np.flatnonzero(keep), np.arange(room, len(data))]
base = fl.Scene(full.w[kidx], full.op[kidx], full.sc[kidx], full.cov[kidx], full.col[kidx])
after = wc.sheets_scene(base, sheets, cfg); nb_ = len(kidx)
removed_idx = np.flatnonzero(~keep)
np.save(OUT / 'removed_idx.npy', removed_idx)
VIEWS = [('1 corner (ladder, red bucket)', (2.45, 1.5, 0.35), (2.6, 1.3, 2.0)),
         ('2 wall between tube lights', (-0.15, 1.6, 0.0), (-0.15, 1.9, -1.43)),
         ('3 loft cover from the bunk', (0.8, 1.8, 0.7), (3.0, 2.6, 0.6)),
         ('4a window fan from below', (-1.0, 1.6, 0.6), (-2.6, 2.7, -0.4)),
         ('4b both fans, your view', (-3.0, 1.6, 0.1), (2.0, 2.2, 0.1)),
         ('4c middle fan from below', (0.9, 1.5, 0.7), (0.9, 3.0, -0.3))]
rows = []
for name, e, tg in VIEWS:
    colfull = SH.colours(full.w, e, dc, rest, rw).astype(np.float32)
    full.col = colfull
    after.col[:nb_] = colfull[kidx]
    ims = []
    for lab, sc in (('BEFORE v4c', full), ('AFTER 47571d1', after)):
        img, _ = fl.render(sc, e, tg, (720, 405), 60)
        im = np.ascontiguousarray((np.clip(img, 0, 1)[:, :, ::-1] * 255).astype(np.uint8))
        for c, th in (((0, 0, 0), 3), ((255, 255, 255), 1)): cv2.putText(im, f'{lab}  {name}', (6, 22), 0, 0.55, c, th)
        ims.append(im)
    rows.append(np.hstack(ims)); cv2.imwrite(str(OUT / f'check_{name.split()[0]}.png'), rows[-1])
cv2.imwrite(str(OUT / 'covers_before_after.png'), np.vstack(rows))
# swatch: colour_rgb next to the owner's screenshot wall and the model render of the same wall
rgb = np.array(cfg['colour_rgb']); sw = np.zeros((240, 240, 3), np.uint8); sw[:] = (rgb[::-1] * 255).astype(np.uint8)
shot = cv2.imread('/home/aditya/.claude/uploads/34b57caa-4f7f-539d-946e-a5f67530250f/d2142944-image.png')[180:420, 330:570]
e, tg = (0.0, 1.3, -0.4), (0.0, 1.3, -1.43)
full.col = SH.colours(full.w, e, dc, rest, rw).astype(np.float32)
img, _ = fl.render(full, e, tg, (720, 405), 60); mod = np.ascontiguousarray((np.clip(img, 0, 1)[:, :, ::-1] * 255).astype(np.uint8))
mc = cv2.resize(mod[60:300, 240:480], (240, 240))
panel = np.hstack([sw, shot, mc]); panel = np.vstack([np.full((30, 720, 3), 255, np.uint8), panel])
for x, txt in ((5, f'cover colour {list(rgb)}'), (245, 'your screenshot: real wall'), (485, 'model render: z0 wall')):
    cv2.putText(panel, txt, (x, 20), 0, 0.45, (0, 0, 0), 1)
cv2.imwrite(str(OUT / 'swatch.png'), panel)
cv2.imwrite(str(OUT / 'z0_wall_render.png'), mod)
