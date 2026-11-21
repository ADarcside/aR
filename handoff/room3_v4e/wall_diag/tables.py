import numpy as np, cv2
for name, lo, scale in [('x0', -1.429, 1), ('x1', -1.429, 1), ('z1', -3.178, 1)]:
    d = np.load(f'wall_{name}.npz'); p, lum, seen, col, opening, iu, iy, ref = (d[k] for k in ('p','lum','seen','col','opening','iu','iy','ref'))
    ny, nu = opening.shape; ref = float(ref)
    A = np.full((ny, nu), np.nan); B9 = A.copy(); B95 = A.copy(); C = A.copy(); N = np.zeros((ny, nu), int); HOT = A.copy()
    for r in range(ny):
        for q in range(nu):
            s = seen & (iy == r) & (iu == q)
            N[r, q] = s.sum()
            if s.sum() == 0: continue
            L = lum[s]; A[r, q] = np.median(L); B9[r, q] = (L > 0.9).mean(); B95[r, q] = (L > 0.95).mean()
            C[r, q] = np.percentile(L, 90) - np.percentile(L, 10); HOT[r, q] = (L > ref + 0.12).mean()
    hdr = '  y\\u ' + ' '.join(f'{lo + q*0.3:5.1f}' for q in range(nu))
    def show(title, M, fmt):
        print(f'\n{name} {title}'); print(hdr)
        for r in range(ny - 1, -1, -1):
            cells = []
            for q in range(nu):
                v = M[r, q]; o = '*' if opening[r, q] else ' '
                cells.append(('    -' if np.isnan(v) else fmt(v)) + o if False else (('   - ' if np.isnan(v) else fmt(v)) + ('*' if opening[r, q] else ' '))[:6].rjust(5))
            print(f'{r*0.3:4.1f}  ' + ' '.join(c[-5:] if False else c for c in cells))
    print(f'\n===== wall {name}: reference (median wall luminance, colour band, openings out) = {ref:.3f}; current rule: lum > {ref+0.12:.2f} in >= 50% of seen points')
    show('(a) median luminance', A, lambda v: f'{v:.2f}')
    show('(b) share > 0.90', B9, lambda v: f'{v:.2f}')
    show('(b) share > 0.95', B95, lambda v: f'{v:.2f}')
    show('(c) spread p90-p10', C, lambda v: f'{v:.2f}')
    show('current rule: share > ref+0.12', HOT, lambda v: f'{v:.2f}')
    show('seen points', N.astype(float), lambda v: f'{int(v):4d}')
    # wall photo image with tile grid
    sh = tuple(d['shape']); img = np.zeros(sh + (3,), np.float32)
    sel = seen.reshape(sh); img[sel] = col.reshape(sh + (3,))[sel]
    img = np.flipud(img); big = cv2.resize((img[:, :, ::-1] * 255).astype(np.uint8), None, fx=10, fy=10, interpolation=cv2.INTER_NEAREST)
    for q in range(nu + 1): cv2.line(big, (q * 30, 0), (q * 30, big.shape[0]), (0, 0, 255), 1)
    H = big.shape[0]
    for r in range(ny + 1): cv2.line(big, (0, H - r * 30), (big.shape[1], H - r * 30), (0, 0, 255), 1)
    for q in range(nu): cv2.putText(big, f'{lo+q*0.3:.1f}', (q*30+1, 10), 0, 0.28, (255, 0, 0), 1)
    for r in range(ny): cv2.putText(big, f'{r*0.3:.1f}', (1, H - r*30 - 3), 0, 0.28, (255, 0, 0), 1)
    cv2.imwrite(f'wallphoto_{name}.png', big)
