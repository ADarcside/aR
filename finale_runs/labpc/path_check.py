"""Top-down camera path check for a COLMAP model, sized by the A-B croc marks.
usage: python path_check.py <run_dir_with_colmap_and_marks> <out.png> [ab_m=5.73]"""
import sys, json
from pathlib import Path
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

rd = Path(sys.argv[1]); out = sys.argv[2]; ab = float(sys.argv[3]) if len(sys.argv) > 3 else 5.73
sp = next(p for p in sorted((rd / "colmap" / "sparse").iterdir()) if (p / "images.txt").is_file())

def qrot(q):
    w, x, y, z = q
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                     [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                     [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])

cams = {}
for l in (sp / "cameras.txt").read_text().splitlines():
    if l and not l.startswith("#"):
        t = l.split(); cams[int(t[0])] = [float(v) for v in t[4:]]
poses = {}
lines = [l for l in (sp / "images.txt").read_text().splitlines() if l and not l.startswith("#")]
for l in lines[0::2]:
    t = l.split(); R = qrot([float(v) for v in t[1:5]]); tv = np.array([float(v) for v in t[5:8]])
    poses[t[9]] = (R, tv, int(t[8]))
names = sorted(poses)
C = np.array([-poses[n][0].T @ poses[n][1] for n in names])
idx = np.array([int(n.split("_")[1].split(".")[0]) for n in names])
# up = mean of camera "up" (-y image axis) in world
up = -np.mean([poses[n][0].T @ np.array([0, 1, 0]) for n in names], axis=0); up /= np.linalg.norm(up)

def tri(obs):
    A = []
    for o in obs:
        n = o["frame"]
        if n not in poses: continue
        R, t, cid = poses[n]; f, cx, cy = cams[cid][0], cams[cid][1], cams[cid][2]
        K = np.array([[f, 0, cx], [0, f, cy], [0, 0, 1]]); P = K @ np.hstack([R, t[:, None]])
        u, v = o["u"], o["v"]; A += [u*P[2]-P[0], v*P[2]-P[1]]
    if len(A) < 4: return None
    return (lambda X: X[:3]/X[3])(np.linalg.svd(np.array(A))[2][-1])

marks = json.loads((rd / "marks_2d.json").read_text())["marks"] if (rd / "marks_2d.json").is_file() else {}
P = {k: tri(v) for k, v in marks.items()}
s = ab / np.linalg.norm(P["A"] - P["B"]) if P.get("A") is not None and P.get("B") is not None else 1.0
# horizontal axes: PCA of camera centres projected on the plane
Ch = C - np.outer(C @ up, up)
mu = Ch.mean(0); _, _, Vt = np.linalg.svd(Ch - mu); e1 = Vt[0] - (Vt[0] @ up) * up; e1 /= np.linalg.norm(e1); e2 = np.cross(up, e1)
X, Y, H = (C - mu) @ e1 * s, (C - mu) @ e2 * s, C @ up * s
H -= np.percentile(H, 5)
p = lambda a, q: np.percentile(a, q)
print(f"registered {len(names)}  scale {s:.4f} m/unit  up {np.round(up,3)}")
print(f"span along main axis 2-98%: {p(X,98)-p(X,2):.2f} m (full {X.max()-X.min():.2f}); across: {p(Y,98)-p(Y,2):.2f} m (full {Y.max()-Y.min():.2f}); height range 2-98%: {p(H,98)-p(H,2):.2f} m")
fig, ax = plt.subplots(1, 3, figsize=(24, 7))
sc = ax[0].scatter(X, Y, c=idx, s=4, cmap="turbo"); ax[0].set_aspect("equal"); ax[0].set_title(f"top-down (m), colour = frame #; room 16.05 x 9.72")
for k, v in P.items():
    if v is not None: ax[0].plot((v-mu)@e1*s, (v-mu)@e2*s, "k*", ms=14); ax[0].annotate(k, ((v-mu)@e1*s, (v-mu)@e2*s))
plt.colorbar(sc, ax=ax[0])
ax[1].scatter(X, H, c=idx, s=4, cmap="turbo"); ax[1].set_aspect("equal"); ax[1].set_title("side view: main axis vs height (m)")
for a,(u,w) in zip(ax,[(X,Y),(X,H)]):
    a.set_xlim(np.percentile(u,1)-2,np.percentile(u,99)+2); a.set_ylim(np.percentile(w,1)-2,np.percentile(w,99)+2)
o=np.argsort(idx)
for arr,lab in ((X,"main axis"),(Y,"across"),(H,"height")): ax[2].plot(idx[o],arr[o],".-",ms=2,lw=0.5,label=lab)
ax[2].legend(); ax[2].set_title("position (m) vs frame # : look for jumps"); ax[2].set_ylim(-12,12)
fig.tight_layout(); fig.savefig(out, dpi=80)
