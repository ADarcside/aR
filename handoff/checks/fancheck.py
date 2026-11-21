import sys, json, numpy as np, cv2
import compare as C, sh as SH
s, dc, rest, rw = C.load('/home/aditya/aR/runs/room3_v4g')
nb = int(np.load('/home/aditya/aR/runs/room3_v4g/floor_backing_lite.npz')['full_rows']); room = len(s) - nb
w = s.w
boxes = {'window fan': ((-2.5, 2.25, -0.85), (-0.95, 2.845, 0.72)), 'middle fan': ((0.0, 2.25, -0.85), (1.55, 2.845, 0.72))}
cut = np.zeros(len(s), bool)
for name, (lo, hi) in boxes.items():
    m = np.all((w >= lo) & (w <= hi), 1); m[room:] = False
    print(name, lo, hi, 'splats inside', int(m.sum())); cut |= m
V = [('your view 1', (-1.6, 1.6, 1.0), (-2.4, 2.7, -0.3)), ('your view 2', (-3.0, 1.6, 0.1), (2.0, 2.2, 0.1)), ('below fans', (-0.5, 1.5, 0.3), (-0.5, 3.0, 0.0))]
rows = []
for name, e, t in V:
    s.col = SH.colours(s.w, e, dc, rest, rw).astype(np.float32)
    ims = []
    for lab, mask in (('now (v4g)', None), ('fans removed', ~cut)):
        img, _ = fl_render = C.fl.render(s, e, t, (720, 405), 60, mask=mask)
        im = np.ascontiguousarray((np.clip(img, 0, 1)[:, :, ::-1] * 255).astype(np.uint8))
        cv2.putText(im, f'{lab}  {name}', (6, 22), 0, 0.6, (0, 0, 0), 3); cv2.putText(im, f'{lab}  {name}', (6, 22), 0, 0.6, (255, 255, 255), 1)
        ims.append(im)
    rows.append(np.hstack(ims))
cv2.imwrite(sys.argv[1], np.vstack(rows))
