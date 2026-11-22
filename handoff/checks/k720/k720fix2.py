import sys, json, numpy as np, cv2
sys.path.insert(0, '/home/aditya/aR-dev'); sys.path.insert(0, '/tmp/claude-1002/-home-aditya-aR/34b57caa-4f7f-539d-946e-a5f67530250f/scratchpad/v4d')
from pipeline import wall_cover as wc
import compare as C
R = '/home/aditya/aR/runs/room_v2s_c'
s, dc, rest, rw = C.load(R); nb = int(np.load(R + '/floor_backing_lite.npz')['full_rows']); room = len(s) - nb
w = s.w; t = json.load(open(R + '/transform.json'))['metrics']; b = t['bounds_xz']; print('bounds', b)
Y0 = float(sys.argv[1]); INSET = 0.12
lo = np.array([b['minX'] + INSET, Y0, b['minZ'] + INSET]); hi = np.array([b['maxX'] - INSET, 3.10, b['maxZ'] - INSET])
cand = np.zeros(len(s), bool); cand[:room] = np.all((w[:room] > lo) & (w[:room] < hi), 1)
obj = wc.objects(s, cand, lo, 40, 0.03)
smax = s.sc.max(1); c = s.col; pale = (c.mean(1) > 0.45) & (c.max(1) - c.min(1) < 0.25)
fog = (smax > 0.04) | (s.op < 0.35)
rem_c = cand & (fog | pale) & ~obj
print('ceiling band', Y0, 'splats', cand.sum(), 'objects kept', (cand & obj).sum(), 'removed', rem_c.sum())
# floor: dark splats 0.01-0.6 m above the open floor in walkable cells, not in object clusters >= 200
g = json.load(open(R + '/navgrid.json'))
from pipeline import floaters as fl
free, _ = fl.grid_arrays(g); c = g['cell_m']; ox, oz = g['origin']
col_ = np.floor((w[:, 0] - ox) / c).astype(int); row_ = np.floor((w[:, 2] - oz) / c).astype(int)
ok = (col_ >= 0) & (col_ < g['width']) & (row_ >= 0) & (row_ < g['height'])
infree = np.zeros(len(s), bool); infree[ok] = free[row_[ok], col_[ok]]
fc = infree & (w[:, 1] > 0.01) & (w[:, 1] < 0.6); fc[room:] = False
lum = s.col.mean(1)
fobj = wc.objects(s, fc, np.array([ox, 0, oz]), 200, 0.02)
rem_f = fc & (lum < 0.3) & ~fobj
print('floor: low splats over walkable cells', fc.sum(), 'dark removed', rem_f.sum())
keep = ~(rem_c | rem_f)
V = [('ceiling, your view', (1.8, 1.6, 0.9), (-1.0, 2.4, -0.2)), ('ceiling up', (0.0, 1.4, 0.0), (0.3, 3.0, 0.0)), ('floor blobs', (-1.5, 1.6, 0.64), (-2.2, 0.0, 0.5)), ('room', (0.0, 1.5, 0.0), (2.9, 1.4, 0.0))]
rows = []
for n, e, tg in V:
    s.col = C.SH.colours(s.w, e, dc, rest, rw).astype(np.float32); ims = []
    for lab, m in (('preview now', None), ('ceiling fog + floor blobs out', keep)):
        img, _ = C.fl.render(s, e, tg, (560, 315), 65, mask=m); im = np.ascontiguousarray((np.clip(img, 0, 1)[:, :, ::-1] * 255).astype(np.uint8)); cv2.putText(im, f'{lab}: {n}', (6, 20), 0, .5, (0, 0, 255), 1); ims.append(im)
    rows.append(np.hstack(ims))
cv2.imwrite(f'k720fix2_{Y0}.png', np.vstack(rows))
