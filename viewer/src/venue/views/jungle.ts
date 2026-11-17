/**
 * Namma Space: jungle and hills, the view from the corridor balcony, in a TV-cartoon look: painted,
 * detailed backgrounds (soft gradients, leaf detail, haze with distance, no outlines) and clean
 * characters (thin outlines, two-tone cel shading). All original drawings.
 *
 * Everything is painted at load time on canvases (no image files to download): half-cylinder layers
 * at growing distances (sky, mountains, hills, jungle) over a grass ground with a river, plus cut-out
 * animals, people and birds that move a little, with soft shadows on the ground.
 */

import * as THREE from 'three';
import type { BalconyViewParams, BalconyView } from './index.js';

type Ctx = CanvasRenderingContext2D;

/** Small seeded random, so the painting is the same on every load */
function rng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** 1D fractal value noise in 0..1 (smooth hills and ridges) */
function noise1(seed: number): (x: number) => number {
  const r = rng(seed);
  const table = Array.from({ length: 512 }, () => r());
  const at = (x: number) => {
    const i = Math.floor(x), f = x - i, t = f * f * (3 - 2 * f);
    return table[i & 511] * (1 - t) + table[(i + 1) & 511] * t;
  };
  return (x: number) => {
    let sum = 0, amp = 0.5, freq = 1;
    for (let o = 0; o < 5; o++) {
      sum += at(x * freq) * amp;
      amp *= 0.5;
      freq *= 2.03;
    }
    return sum / 0.97;
  };
}

function canvas(w: number, h: number): [HTMLCanvasElement, Ctx] | null {
  if (typeof document === 'undefined') return null;
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');
  return ctx ? [c, ctx] : null;
}

function texture(c: HTMLCanvasElement, mirror = false): THREE.CanvasTexture {
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  if (mirror) {
    // Seen from inside a cylinder the picture would read backwards
    t.wrapS = THREE.RepeatWrapping;
    t.repeat.x = -1;
  }
  return t;
}

/** Colour helpers: mix two hex colours, darken and lighten (inputs are #rrggbb) */
function rgb(c: string): [number, number, number] {
  if (c.startsWith('rgb')) return c.slice(4, -1).split(',').map(Number) as [number, number, number];
  const n = parseInt(c.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function mix(a: string, b: string, t: number): string {
  const A = rgb(a), B = rgb(b);
  return `rgb(${A.map((v, i) => Math.round(v + (B[i] - v) * t)).join(',')})`;
}
const shade = (c: string, t: number) => mix(c, '#1a1410', t);
const tint = (c: string, t: number) => mix(c, '#fffbe8', t);

const HAZE = '#cfe3f0';

// ---------------------------------------------------------------------------------------------------
// Painted background layers (no outlines; haze grows with distance)
// ---------------------------------------------------------------------------------------------------

function paintSky(): HTMLCanvasElement | null {
  const cc = canvas(2048, 1024);
  if (!cc) return null;
  const [c, ctx] = cc;
  const W = 2048, H = 1024;
  const g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, '#2f6fbf');
  g.addColorStop(0.45, '#6fb0e8');
  g.addColorStop(0.8, '#bfe0f4');
  g.addColorStop(1, '#f6ead2');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);
  // Sun with a wide warm glow
  const sx = 1500, sy = 330;
  const glow = ctx.createRadialGradient(sx, sy, 10, sx, sy, 420);
  glow.addColorStop(0, 'rgba(255,250,220,0.95)');
  glow.addColorStop(0.12, 'rgba(255,240,190,0.55)');
  glow.addColorStop(1, 'rgba(255,240,190,0)');
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, W, H);
  ctx.beginPath();
  ctx.arc(sx, sy, 34, 0, Math.PI * 2);
  ctx.fillStyle = '#fffdf0';
  ctx.fill();
  // Cumulus clouds: soft puffs, white on top, blue-grey underneath
  const r = rng(7);
  for (let k = 0; k < 9; k++) {
    const cx = r() * W, cy = 140 + r() * 420, size = 50 + r() * 70;
    const puffs = 18 + Math.floor(r() * 14);
    for (let i = 0; i < puffs; i++) {
      const px = cx + (r() - 0.5) * size * 4.2;
      const py = cy - Math.abs(r() - 0.5) * size * 1.6;
      const pr = size * (0.5 + r() * 0.7) * (1 - Math.abs(px - cx) / (size * 3));
      if (pr <= 4) continue;
      const low = Math.max(0, Math.min(1, (py - (cy - size)) / (size * 1.4)));
      const pg = ctx.createRadialGradient(px - pr * 0.3, py - pr * 0.4, pr * 0.1, px, py, pr);
      pg.addColorStop(0, 'rgba(255,255,255,0.98)');
      pg.addColorStop(0.6, `rgba(${Math.round(240 - low * 40)},${Math.round(244 - low * 30)},${Math.round(250 - low * 15)},0.9)`);
      pg.addColorStop(1, 'rgba(220,230,245,0)');
      ctx.fillStyle = pg;
      ctx.beginPath();
      ctx.arc(px, py, pr, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  return c;
}

/** Ridge silhouette y(x) from noise, between top and top + amp */
function ridge(seed: number, top: number, amp: number, scale: number): (x: number) => number {
  const n = noise1(seed);
  return (x: number) => top + (1 - n(x / scale)) * amp;
}

function ridgePath(ctx: Ctx, W: number, H: number, y: (x: number) => number) {
  ctx.beginPath();
  ctx.moveTo(0, H);
  for (let x = 0; x <= W; x += 4) ctx.lineTo(x, y(x));
  ctx.lineTo(W, H);
  ctx.closePath();
}

/** Fills under a ridge with a vertical gradient, then shades slopes (sun on the right) */
function fillRidge(ctx: Ctx, W: number, H: number, y: (x: number) => number, top: string, bottom: string, slopeShade: number) {
  ctx.save();
  ridgePath(ctx, W, H, y);
  let minY = H;
  for (let x = 0; x <= W; x += 16) minY = Math.min(minY, y(x));
  const g = ctx.createLinearGradient(0, minY, 0, H);
  g.addColorStop(0, top);
  g.addColorStop(1, bottom);
  ctx.fillStyle = g;
  ctx.fill();
  ctx.clip();
  // Smoothed slope over a wide window so neighbouring columns match (no streaks), fading downwards
  for (let x = 0; x < W; x += 2) {
    const slope = (y(x + 20) - y(x - 20)) / 6.7;
    const a = Math.min(0.3, Math.abs(slope) * slopeShade);
    if (a < 0.01) continue;
    const yt = y(x);
    const col = slope < 0 ? '255,248,220' : '20,30,50';
    const f = ctx.createLinearGradient(0, yt, 0, yt + 160);
    f.addColorStop(0, `rgba(${col},${a})`);
    f.addColorStop(1, `rgba(${col},0)`);
    ctx.fillStyle = f;
    ctx.fillRect(x, yt, 2, 160);
  }
  ctx.restore();
}

function hazeBand(ctx: Ctx, W: number, H: number, from: number, alpha: number) {
  const g = ctx.createLinearGradient(0, from, 0, H);
  g.addColorStop(0, 'rgba(207,227,240,0)');
  g.addColorStop(1, `rgba(207,227,240,${alpha})`);
  ctx.save();
  ctx.globalCompositeOperation = 'source-atop';
  ctx.fillStyle = g;
  ctx.fillRect(0, from, W, H - from);
  ctx.restore();
}

function paintMountains(): HTMLCanvasElement | null {
  const cc = canvas(2048, 512);
  if (!cc) return null;
  const [c, ctx] = cc;
  const W = 2048, H = 512;
  // Far range, snow-capped
  const far = ridge(3, 60, 260, 260);
  fillRidge(ctx, W, H, far, mix('#7f93b5', HAZE, 0.35), mix('#93a7c4', HAZE, 0.5), 0.05);
  ctx.save();
  ridgePath(ctx, W, H, far);
  ctx.clip();
  const snow = noise1(31);
  for (let x = 0; x < W; x += 2) {
    const line = 150 + snow(x / 60) * 60;
    const yt = far(x);
    if (yt < line) {
      const t = Math.max(0, Math.min(1, 0.5 + (far(x + 20) - far(x - 20)) / 30));
      ctx.fillStyle = mix('#f8fbff', '#c3d0e6', t);
      ctx.fillRect(x, yt, 2, line - yt);
    }
  }
  ctx.restore();
  // Nearer range, bluish green
  const near = ridge(5, 230, 170, 180);
  fillRidge(ctx, W, H, near, mix('#5f8a86', HAZE, 0.3), mix('#7aa39a', HAZE, 0.45), 0.06);
  hazeBand(ctx, W, H, 300, 0.75);
  return c;
}

/** Forest texture on a hill: many small crowns, lit on top, dark below */
function forestDabs(ctx: Ctx, W: number, H: number, y: (x: number) => number, seed: number, size: number, base: string, haze: number, density: number) {
  const r = rng(seed);
  for (let i = 0; i < density; i++) {
    const x = r() * W;
    const yy = y(x) + 4 + r() * (H - y(x));
    const s = size * (0.7 + r() * 0.6) * (0.6 + 0.6 * ((yy - y(x)) / H + 0.4));
    const col = mix(mix(base, r() < 0.5 ? '#2c5e2e' : '#6fa04a', r() * 0.5), HAZE, haze);
    ctx.fillStyle = shade(col, 0.14);
    ctx.beginPath();
    ctx.ellipse(x, yy, s * 1.3, s, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = tint(col, 0.1);
    ctx.beginPath();
    ctx.ellipse(x + s * 0.15, yy - s * 0.3, s * 0.9, s * 0.6, 0, 0, Math.PI * 2);
    ctx.fill();
  }
}

function paintHills(): HTMLCanvasElement | null {
  const cc = canvas(2048, 512);
  if (!cc) return null;
  const [c, ctx] = cc;
  const W = 2048, H = 512;
  const back = ridge(21, 150, 140, 220);
  fillRidge(ctx, W, H, back, mix('#5f9a5a', HAZE, 0.35), mix('#4f8650', HAZE, 0.3), 0.08);
  ctx.save();
  ridgePath(ctx, W, H, back);
  ctx.clip();
  forestDabs(ctx, W, H, back, 22, 6, '#4f8a4a', 0.3, 5200);
  ctx.restore();
  const front = ridge(23, 290, 110, 160);
  fillRidge(ctx, W, H, front, '#5c9e4c', '#3f7a3c', 0.1);
  ctx.save();
  ridgePath(ctx, W, H, front);
  ctx.clip();
  forestDabs(ctx, W, H, front, 24, 8, '#4a8a3e', 0.12, 4800);
  ctx.restore();
  hazeBand(ctx, W, H, 360, 0.45);
  return c;
}

/** One broadleaf tree: shaded trunk and a canopy of many lit clumps */
function broadleaf(ctx: Ctx, r: () => number, x: number, base: number, h: number, green: string) {
  const tw = h * 0.07;
  const tg = ctx.createLinearGradient(x - tw, 0, x + tw, 0);
  tg.addColorStop(0, '#4a3020');
  tg.addColorStop(0.55, '#8a6040');
  tg.addColorStop(1, '#3a2418');
  ctx.fillStyle = tg;
  ctx.beginPath();
  ctx.moveTo(x - tw * 1.4, base);
  ctx.quadraticCurveTo(x - tw * 0.6, base - h * 0.3, x - tw * 0.7, base - h * 0.62);
  ctx.lineTo(x + tw * 0.7, base - h * 0.62);
  ctx.quadraticCurveTo(x + tw * 0.6, base - h * 0.3, x + tw * 1.4, base);
  ctx.closePath();
  ctx.fill();
  const cy = base - h * 0.72, cw = h * 0.42, ch = h * 0.3;
  for (let i = 0; i < 70; i++) {
    const a = r() * Math.PI * 2, d = Math.sqrt(r());
    const px = x + Math.cos(a) * cw * d, py = cy + Math.sin(a) * ch * d;
    const s = h * (0.06 + r() * 0.05);
    const up = (cy - py) / ch; // -1 bottom .. 1 top
    const col = up > 0.2 ? tint(green, 0.12 + up * 0.15) : shade(green, 0.1 - up * 0.25);
    const g = ctx.createRadialGradient(px + s * 0.3, py - s * 0.4, s * 0.1, px, py, s);
    g.addColorStop(0, tint(col, 0.25));
    g.addColorStop(1, shade(col, 0.15));
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(px, py, s, 0, Math.PI * 2);
    ctx.fill();
  }
}

/** A palm: ringed curved trunk and drooping fronds with leaflets */
function palm(ctx: Ctx, r: () => number, x: number, base: number, h: number) {
  const lean = (r() - 0.5) * h * 0.3;
  const tx = x + lean, ty = base - h;
  ctx.lineCap = 'round';
  for (let i = 0; i <= 24; i++) {
    const t = i / 24;
    ctx.fillStyle = i % 2 ? '#8a6a48' : '#a7845c';
    ctx.beginPath();
    ctx.ellipse(x + lean * t * t, base - h * t, h * 0.03 * (1.2 - t * 0.4), h * 0.012, 0, 0, Math.PI * 2);
    ctx.fill();
  }
  for (let k = 0; k < 9; k++) {
    const a = -Math.PI / 2 + (k / 8 - 0.5) * Math.PI * 1.5 + (r() - 0.5) * 0.2;
    const len = h * (0.42 + r() * 0.15);
    const ex = tx + Math.cos(a) * len, ey = ty + Math.sin(a) * len * 0.5 + len * 0.35;
    const mx = tx + Math.cos(a) * len * 0.5, my = ty - len * 0.12;
    const green = k % 2 ? '#3f8a3c' : '#56a447';
    for (let j = 1; j < 18; j++) {
      const t = j / 18;
      const qx = (1 - t) * (1 - t) * tx + 2 * (1 - t) * t * mx + t * t * ex;
      const qy = (1 - t) * (1 - t) * ty + 2 * (1 - t) * t * my + t * t * ey;
      const ll = len * 0.2 * Math.sin(Math.PI * t);
      ctx.strokeStyle = j % 2 ? green : shade(green, 0.2);
      ctx.lineWidth = 3;
      for (const sgn of [-1, 1]) {
        ctx.beginPath();
        ctx.moveTo(qx, qy);
        ctx.lineTo(qx + Math.cos(a + sgn * 1.2) * ll * 0.6, qy + ll * 0.8);
        ctx.stroke();
      }
    }
    ctx.strokeStyle = '#6b8a3a';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(tx, ty);
    ctx.quadraticCurveTo(mx, my, ex, ey);
    ctx.stroke();
  }
}

function paintJungle(): HTMLCanvasElement | null {
  const cc = canvas(3072, 768);
  if (!cc) return null;
  const [c, ctx] = cc;
  const W = 3072, H = 768;
  const r = rng(11);
  // Back canopy wall, hazy
  const back = ridge(41, 260, 160, 120);
  ctx.save();
  ridgePath(ctx, W, H, back);
  ctx.fillStyle = mix('#3e7a42', HAZE, 0.35);
  ctx.fill();
  ctx.clip();
  forestDabs(ctx, W, H, back, 42, 16, '#3e7a42', 0.3, 1800);
  ctx.restore();
  // Trees, small (far) first
  const greens = ['#3f8a3c', '#4f9a40', '#2f7436', '#5aa84a', '#6aa83a'];
  const trees = Array.from({ length: 34 }, () => ({ x: r() * W, h: 330 + r() * 360, palm: r() < 0.3, g: greens[Math.floor(r() * greens.length)] }));
  trees.sort((a, b) => a.h - b.h);
  for (const t of trees) {
    if (t.palm) palm(ctx, r, t.x, H, t.h);
    else broadleaf(ctx, r, t.x, H, t.h, t.g);
  }
  // Undergrowth: grass and fern blades along the bottom, then a low mist
  for (let i = 0; i < 900; i++) {
    const x = r() * W, len = 20 + r() * 50;
    const a = -Math.PI / 2 + (r() - 0.5) * 1.1;
    ctx.strokeStyle = mix(greens[i % greens.length], '#a6d36a', r() * 0.4);
    ctx.lineWidth = 2 + r() * 2;
    ctx.beginPath();
    ctx.moveTo(x, H);
    ctx.quadraticCurveTo(x + Math.cos(a) * len * 0.5, H - len * 0.6, x + Math.cos(a) * len, H + Math.sin(a) * len);
    ctx.stroke();
  }
  const mist = ctx.createLinearGradient(0, H - 160, 0, H);
  mist.addColorStop(0, 'rgba(230,240,235,0)');
  mist.addColorStop(1, 'rgba(230,240,235,0.35)');
  ctx.save();
  ctx.globalCompositeOperation = 'source-atop';
  ctx.fillStyle = mist;
  ctx.fillRect(0, H - 160, W, 160);
  ctx.restore();
  return c;
}

function paintGround(): HTMLCanvasElement | null {
  const cc = canvas(1024, 1024);
  if (!cc) return null;
  const [c, ctx] = cc;
  const g = ctx.createRadialGradient(512, 512, 50, 512, 512, 520);
  g.addColorStop(0, '#79b24e');
  g.addColorStop(1, '#5c9640');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 1024, 1024);
  const r = rng(5);
  // Lighter and darker patches, then many short blades
  for (let i = 0; i < 70; i++) {
    const x = r() * 1024, y = r() * 1024, s = 30 + r() * 90;
    const pg = ctx.createRadialGradient(x, y, 0, x, y, s);
    pg.addColorStop(0, r() < 0.5 ? 'rgba(150,200,90,0.35)' : 'rgba(50,100,40,0.3)');
    pg.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = pg;
    ctx.fillRect(x - s, y - s, s * 2, s * 2);
  }
  ctx.lineWidth = 1.5;
  for (let i = 0; i < 5000; i++) {
    const x = r() * 1024, y = r() * 1024;
    ctx.strokeStyle = r() < 0.5 ? 'rgba(160,210,100,0.6)' : 'rgba(55,105,45,0.6)';
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + (r() - 0.5) * 4, y - 4 - r() * 6);
    ctx.stroke();
  }
  return c;
}

/** River band (transparent around it): sandy banks, deeper edges, sky reflection, sparkles */
function paintRiver(): HTMLCanvasElement | null {
  const cc = canvas(2048, 192);
  if (!cc) return null;
  const [c, ctx] = cc;
  const r = rng(9);
  const top = (x: number) => 46 + Math.sin(x / 150) * 16;
  const bot = (x: number) => 146 + Math.sin(x / 150 + 0.4) * 16;
  const band = (o: number, fill: string | CanvasGradient) => {
    ctx.beginPath();
    for (let x = 0; x <= 2048; x += 16) ctx.lineTo(x, top(x) - o);
    for (let x = 2048; x >= 0; x -= 16) ctx.lineTo(x, bot(x) + o);
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
  };
  band(12, '#c9b48a');
  band(6, '#9c8a66');
  const wg = ctx.createLinearGradient(0, 30, 0, 160);
  wg.addColorStop(0, '#2f7fa8');
  wg.addColorStop(0.45, '#8fd0ee');
  wg.addColorStop(0.6, '#bfe6f6');
  wg.addColorStop(1, '#2d7399');
  band(0, wg);
  for (let i = 0; i < 160; i++) {
    const x = r() * 2048, y = top(x) + 10 + r() * (bot(x) - top(x) - 20), w = 6 + r() * 30;
    ctx.strokeStyle = `rgba(255,255,255,${0.35 + r() * 0.5})`;
    ctx.lineWidth = 1.5 + r() * 1.5;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + w, y);
    ctx.stroke();
  }
  return c;
}

// ---------------------------------------------------------------------------------------------------
// Characters: thin outlines, two-tone cel shading
// ---------------------------------------------------------------------------------------------------

/**
 * Fills the current path: base tone, a shadow tone on the side away from the light (the shape
 * shifted, clipped to itself), and a thin outline in a dark shade of the same colour.
 */
function cel(ctx: Ctx, base: string, opts: { line?: number; shift?: number } = {}) {
  const line = opts.line ?? 2.5;
  const shift = opts.shift ?? 9;
  ctx.save();
  ctx.fillStyle = base;
  ctx.fill();
  ctx.lineWidth = line;
  ctx.strokeStyle = shade(base, 0.62);
  ctx.stroke();
  // Inner shadow: clip to the shape, then fill a big frame around it with the shape as a hole. The
  // frame is clipped away, but its hard shadow, pushed up and left, lands inside the shape on the
  // lower right (light comes from the upper left).
  ctx.clip();
  ctx.rect(-1e4, -1e4, 2e4, 2e4);
  ctx.shadowColor = shade(base, 0.3);
  ctx.shadowBlur = 0;
  ctx.shadowOffsetX = -shift * 0.55;
  ctx.shadowOffsetY = -shift * 0.7;
  ctx.fillStyle = '#000';
  ctx.fill('evenodd');
  ctx.restore();
}

function oval(ctx: Ctx, x: number, y: number, rx: number, ry: number, rot = 0) {
  ctx.beginPath();
  ctx.ellipse(x, y, rx, ry, rot, 0, Math.PI * 2);
}

function rounded(ctx: Ctx, x: number, y: number, w: number, h: number, rr: number) {
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, rr);
}

function eye(ctx: Ctx, x: number, y: number, s: number) {
  oval(ctx, x, y, s, s * 1.15);
  ctx.fillStyle = '#1d1712';
  ctx.fill();
  oval(ctx, x - s * 0.3, y - s * 0.35, s * 0.35, s * 0.35);
  ctx.fillStyle = '#ffffff';
  ctx.fill();
}

/** A stroked limb with a darker edge (arms, tails) */
function limb(ctx: Ctx, color: string, width: number, draw: () => void) {
  ctx.lineCap = 'round';
  ctx.beginPath();
  draw();
  ctx.lineWidth = width + 4;
  ctx.strokeStyle = shade(color, 0.55);
  ctx.stroke();
  ctx.lineWidth = width;
  ctx.strokeStyle = color;
  ctx.stroke();
}

type Painter = (ctx: Ctx, frame: number) => void;

const CUTOUTS: Record<string, { w: number; h: number; m: number; paint: Painter }> = {
  elephant: {
    w: 420, h: 320, m: 2.9,
    paint: ctx => {
      const body = '#9ea7b1';
      for (const [x, back] of [[120, true], [250, true], [150, false], [280, false]] as [number, boolean][]) {
        rounded(ctx, x - 22, 175, 44, 135, 16);
        cel(ctx, back ? shade(body, 0.12) : body);
        ctx.fillStyle = '#e9e2d4';
        for (let t = -1; t <= 1; t++) {
          oval(ctx, x + t * 12, 305, 6, 4);
          ctx.fill();
        }
      }
      limb(ctx, body, 5, () => {
        ctx.moveTo(70, 150);
        ctx.quadraticCurveTo(48, 190, 56, 225);
      });
      oval(ctx, 205, 160, 140, 92);
      cel(ctx, body, { shift: 16 });
      ctx.strokeStyle = shade(body, 0.25);
      ctx.lineWidth = 2;
      for (const x of [170, 200, 230]) {
        ctx.beginPath();
        ctx.arc(x, 200, 30, Math.PI * 0.15, Math.PI * 0.45);
        ctx.stroke();
      }
      oval(ctx, 335, 128, 62, 58);
      cel(ctx, body);
      // Trunk
      ctx.beginPath();
      ctx.moveTo(360, 150);
      ctx.bezierCurveTo(400, 190, 395, 250, 372, 292);
      ctx.lineTo(392, 296);
      ctx.bezierCurveTo(418, 250, 420, 180, 392, 128);
      ctx.closePath();
      cel(ctx, body, { shift: 6 });
      ctx.strokeStyle = shade(body, 0.3);
      ctx.lineWidth = 1.5;
      for (let i = 0; i < 8; i++) {
        ctx.beginPath();
        ctx.moveTo(378 + i * 1.5, 170 + i * 15);
        ctx.lineTo(400 + i * 0.5, 172 + i * 15);
        ctx.stroke();
      }
      // Tusk
      ctx.beginPath();
      ctx.moveTo(352, 172);
      ctx.quadraticCurveTo(372, 192, 400, 186);
      ctx.lineTo(398, 176);
      ctx.quadraticCurveTo(376, 180, 362, 166);
      ctx.closePath();
      cel(ctx, '#f6f0e2', { line: 1.5, shift: 3 });
      // Ear
      ctx.beginPath();
      ctx.moveTo(300, 80);
      ctx.bezierCurveTo(240, 70, 230, 170, 270, 205);
      ctx.bezierCurveTo(300, 210, 320, 160, 318, 110);
      ctx.closePath();
      cel(ctx, shade(body, 0.05));
      ctx.beginPath();
      ctx.moveTo(292, 100);
      ctx.bezierCurveTo(258, 100, 255, 165, 278, 188);
      ctx.strokeStyle = '#c99a9a';
      ctx.lineWidth = 4;
      ctx.stroke();
      eye(ctx, 352, 112, 6);
    },
  },
  giraffe: {
    w: 260, h: 440, m: 3.8,
    paint: ctx => {
      const coat = '#efc067';
      for (const [x, back] of [[80, true], [160, true], [105, false], [185, false]] as [number, boolean][]) {
        rounded(ctx, x - 9, 280, 18, 152, 7);
        cel(ctx, back ? shade(coat, 0.12) : coat, { line: 2, shift: 5 });
        rounded(ctx, x - 10, 422, 20, 14, 4);
        ctx.fillStyle = '#3b2a1e';
        ctx.fill();
      }
      oval(ctx, 135, 270, 82, 48, -0.08);
      cel(ctx, coat, { shift: 12 });
      ctx.beginPath();
      ctx.moveTo(168, 250);
      ctx.bezierCurveTo(190, 170, 205, 110, 214, 70);
      ctx.lineTo(236, 76);
      ctx.bezierCurveTo(226, 130, 214, 200, 204, 262);
      ctx.closePath();
      cel(ctx, coat, { shift: 6 });
      const r = rng(17);
      const patch = (x: number, y: number, s: number) => {
        ctx.beginPath();
        for (let i = 0; i < 6; i++) {
          const a = (i / 6) * Math.PI * 2 + r() * 0.4;
          const d = s * (0.7 + r() * 0.5);
          ctx.lineTo(x + Math.cos(a) * d, y + Math.sin(a) * d);
        }
        ctx.closePath();
        ctx.fillStyle = '#b06d2c';
        ctx.fill();
      };
      ctx.save();
      oval(ctx, 135, 270, 79, 45, -0.08);
      ctx.clip();
      for (let i = 0; i < 16; i++) patch(70 + (i % 6) * 26 + r() * 8, 240 + Math.floor(i / 6) * 26 + r() * 8, 9);
      ctx.restore();
      for (let i = 0; i < 6; i++) patch(204 + i * 4 - (i % 2) * 5, 245 - i * 30, 6);
      oval(ctx, 232, 62, 30, 18, 0.3);
      cel(ctx, coat, { shift: 5 });
      oval(ctx, 254, 71, 9, 7, 0.3);
      ctx.fillStyle = shade(coat, 0.2);
      ctx.fill();
      for (const x of [220, 232]) {
        limb(ctx, '#9a6a34', 3, () => {
          ctx.moveTo(x, 48);
          ctx.lineTo(x - 3, 30);
        });
        oval(ctx, x - 3, 27, 5, 5);
        ctx.fillStyle = '#4a321c';
        ctx.fill();
      }
      eye(ctx, 238, 56, 4);
    },
  },
  deer: {
    w: 240, h: 240, m: 1.45,
    paint: ctx => {
      const coat = '#c98a4e';
      for (const [x, back] of [[70, true], [150, true], [88, false], [168, false]] as [number, boolean][]) {
        rounded(ctx, x - 6, 140, 12, 92, 5);
        cel(ctx, back ? shade(coat, 0.12) : coat, { line: 1.5, shift: 4 });
      }
      oval(ctx, 120, 135, 70, 36);
      cel(ctx, coat, { shift: 8 });
      oval(ctx, 118, 156, 46, 11);
      ctx.fillStyle = '#f4e6cc';
      ctx.fill();
      for (const [x, y] of [[90, 122], [112, 116], [134, 120], [100, 136], [124, 134], [146, 130]]) {
        oval(ctx, x, y, 4, 3);
        ctx.fillStyle = '#f7ead2';
        ctx.fill();
      }
      ctx.beginPath();
      ctx.moveTo(170, 125);
      ctx.lineTo(188, 78);
      ctx.lineTo(204, 84);
      ctx.lineTo(192, 132);
      ctx.closePath();
      cel(ctx, coat, { line: 1.5, shift: 4 });
      oval(ctx, 202, 72, 22, 15, 0.35);
      cel(ctx, coat, { shift: 4 });
      oval(ctx, 182, 58, 10, 5, -0.6);
      cel(ctx, coat, { line: 1.5, shift: 2 });
      ctx.strokeStyle = '#6b4a2a';
      ctx.lineWidth = 3.5;
      ctx.lineCap = 'round';
      for (const sgn of [-1, 1]) {
        ctx.beginPath();
        ctx.moveTo(198 + sgn * 4, 60);
        ctx.lineTo(194 + sgn * 14, 24);
        ctx.moveTo(196 + sgn * 9, 42);
        ctx.lineTo(186 + sgn * 18, 34);
        ctx.moveTo(195 + sgn * 12, 30);
        ctx.lineTo(206 + sgn * 18, 14);
        ctx.stroke();
      }
      eye(ctx, 206, 68, 3.5);
      oval(ctx, 222, 78, 4, 3);
      ctx.fillStyle = '#2a1e16';
      ctx.fill();
    },
  },
  monkey: {
    w: 180, h: 200, m: 0.95,
    paint: ctx => {
      const fur = '#8a5a2e';
      limb(ctx, fur, 6, () => {
        ctx.moveTo(120, 140);
        ctx.bezierCurveTo(175, 140, 170, 70, 140, 60);
      });
      oval(ctx, 88, 138, 40, 48);
      cel(ctx, fur);
      oval(ctx, 88, 148, 24, 30);
      ctx.fillStyle = '#d8b088';
      ctx.fill();
      for (const sgn of [-1, 1]) {
        oval(ctx, 88 + sgn * 34, 62, 13, 13);
        cel(ctx, '#d8b088', { line: 1.5, shift: 3 });
      }
      oval(ctx, 88, 66, 36, 34);
      cel(ctx, fur, { shift: 6 });
      ctx.beginPath();
      ctx.moveTo(62, 68);
      ctx.bezierCurveTo(62, 46, 88, 52, 88, 60);
      ctx.bezierCurveTo(88, 52, 114, 46, 114, 68);
      ctx.bezierCurveTo(114, 96, 62, 96, 62, 68);
      ctx.fillStyle = '#e3c29a';
      ctx.fill();
      eye(ctx, 78, 66, 4);
      eye(ctx, 98, 66, 4);
      ctx.beginPath();
      ctx.arc(88, 80, 8, 0.2, Math.PI - 0.2);
      ctx.strokeStyle = '#5a3a20';
      ctx.lineWidth = 2;
      ctx.stroke();
    },
  },
  person: {
    w: 140, h: 280, m: 1.7,
    paint: (ctx, frame) => {
      const skin = '#e7b98e', shirt = '#e8613f', pants = '#33508a', hair = '#2b1d14';
      for (const x of [50, 76]) {
        rounded(ctx, x, 168, 18, 92, 7);
        cel(ctx, pants, { line: 2, shift: 4 });
        rounded(ctx, x - 3, 252, 24, 14, 6);
        cel(ctx, '#f2f2f2', { line: 2, shift: 2 });
      }
      limb(ctx, skin, 10, () => {
        ctx.moveTo(42, 100);
        ctx.quadraticCurveTo(28, 140, 34, 168);
      });
      rounded(ctx, 36, 88, 68, 92, 18);
      cel(ctx, shirt);
      limb(ctx, skin, 10, () => {
        ctx.moveTo(98, 100);
        ctx.quadraticCurveTo(118, 80, frame ? 128 : 120, frame ? 34 : 50);
      });
      oval(ctx, frame ? 129 : 121, frame ? 28 : 44, 9, 9);
      cel(ctx, skin, { line: 1.5, shift: 2 });
      oval(ctx, 70, 54, 32, 34);
      cel(ctx, skin, { shift: 6 });
      ctx.beginPath();
      ctx.moveTo(38, 54);
      ctx.bezierCurveTo(36, 14, 104, 14, 102, 54);
      ctx.bezierCurveTo(92, 36, 60, 34, 38, 54);
      cel(ctx, hair, { line: 1.5, shift: 3 });
      eye(ctx, 60, 56, 3.5);
      eye(ctx, 82, 56, 3.5);
      ctx.beginPath();
      ctx.arc(71, 68, 9, 0.25, Math.PI - 0.25);
      ctx.strokeStyle = '#8a3a2a';
      ctx.lineWidth = 2.5;
      ctx.stroke();
    },
  },
  person2: {
    w: 140, h: 280, m: 1.55,
    paint: (ctx, frame) => {
      const skin = '#c98f63', top = '#f2c84b', skirt = '#3e8f7a', hair = '#1d1410';
      for (const x of [54, 74]) {
        rounded(ctx, x, 190, 14, 72, 6);
        cel(ctx, skin, { line: 2, shift: 3 });
        rounded(ctx, x - 3, 254, 20, 12, 5);
        cel(ctx, '#b0413e', { line: 2, shift: 2 });
      }
      ctx.beginPath();
      ctx.moveTo(40, 150);
      ctx.lineTo(100, 150);
      ctx.lineTo(112, 205);
      ctx.lineTo(28, 205);
      ctx.closePath();
      cel(ctx, skirt);
      rounded(ctx, 40, 90, 60, 66, 16);
      cel(ctx, top);
      limb(ctx, skin, 8, () => {
        ctx.moveTo(42, 102);
        ctx.lineTo(frame ? 20 : 26, frame ? 60 : 70);
      });
      limb(ctx, skin, 8, () => {
        ctx.moveTo(98, 102);
        ctx.lineTo(112, 150);
      });
      ctx.beginPath();
      ctx.moveTo(40, 60);
      ctx.bezierCurveTo(30, 100, 46, 120, 56, 104);
      ctx.lineTo(84, 104);
      ctx.bezierCurveTo(94, 120, 110, 100, 100, 60);
      ctx.closePath();
      cel(ctx, hair, { line: 1.5, shift: 3 });
      oval(ctx, 70, 60, 29, 31);
      cel(ctx, skin, { shift: 6 });
      ctx.beginPath();
      ctx.moveTo(41, 58);
      ctx.bezierCurveTo(40, 20, 100, 20, 99, 58);
      ctx.bezierCurveTo(80, 40, 60, 40, 41, 58);
      cel(ctx, hair, { line: 1.5, shift: 3 });
      eye(ctx, 61, 62, 3.2);
      eye(ctx, 80, 62, 3.2);
      ctx.beginPath();
      ctx.arc(70, 72, 7, 0.3, Math.PI - 0.3);
      ctx.strokeStyle = '#7a2e22';
      ctx.lineWidth = 2;
      ctx.stroke();
    },
  },
  bird: {
    w: 140, h: 70, m: 0.55,
    paint: (ctx, frame) => {
      ctx.beginPath();
      if (frame) {
        ctx.moveTo(8, 46);
        ctx.quadraticCurveTo(40, 6, 70, 38);
        ctx.quadraticCurveTo(100, 6, 132, 46);
        ctx.quadraticCurveTo(100, 24, 70, 46);
        ctx.quadraticCurveTo(40, 24, 8, 46);
      } else {
        ctx.moveTo(8, 22);
        ctx.quadraticCurveTo(40, 54, 70, 38);
        ctx.quadraticCurveTo(100, 54, 132, 22);
        ctx.quadraticCurveTo(100, 40, 70, 46);
        ctx.quadraticCurveTo(40, 40, 8, 22);
      }
      ctx.fillStyle = '#2f3640';
      ctx.fill();
      oval(ctx, 70, 42, 10, 6);
      ctx.fill();
    },
  },
};

function cutout(kind: keyof typeof CUTOUTS, frame = 0): { sprite: THREE.Sprite; frames: THREE.Texture[] } | null {
  const spec = CUTOUTS[kind];
  const frames: THREE.Texture[] = [];
  for (const f of [0, 1]) {
    const cc = canvas(spec.w, spec.h);
    if (!cc) return null;
    spec.paint(cc[1], f);
    frames.push(texture(cc[0]));
  }
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: frames[frame], transparent: true, alphaTest: 0.05 }));
  const h = spec.m;
  sprite.scale.set((h * spec.w) / spec.h, h, 1);
  sprite.center.set(0.5, 0);
  sprite.name = `view-${kind}`;
  return { sprite, frames };
}

/** Soft round shadow for under the characters */
let shadowTex: THREE.Texture | null | undefined;
function shadowTexture(): THREE.Texture | null {
  if (shadowTex !== undefined) return shadowTex;
  const cc = canvas(128, 128);
  if (!cc) return (shadowTex = null);
  const [c, ctx] = cc;
  const g = ctx.createRadialGradient(64, 64, 2, 64, 64, 62);
  g.addColorStop(0, 'rgba(20,35,15,0.5)');
  g.addColorStop(1, 'rgba(20,35,15,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  shadowTex = texture(c);
  return shadowTex;
}

// ---------------------------------------------------------------------------------------------------
// The view
// ---------------------------------------------------------------------------------------------------

/** Half-cylinder painted layer at radius r around the view centre, facing the view direction */
function layer(c: HTMLCanvasElement | null, r: number, bottom: number, height: number, facingAngle: number, opaque = false): THREE.Mesh | null {
  if (!c) return null;
  const geo = new THREE.CylinderGeometry(r, r, height, 48, 1, true, facingAngle - Math.PI / 2, Math.PI);
  geo.translate(0, bottom + height / 2, 0);
  const mat = new THREE.MeshBasicMaterial({ map: texture(c, true), side: THREE.BackSide, transparent: !opaque, alphaTest: opaque ? 0 : 0.05, depthWrite: true });
  return new THREE.Mesh(geo, mat);
}

export const jungleView: BalconyView = (p: BalconyViewParams) => {
  const group = new THREE.Group();
  group.name = 'balcony-view-jungle';
  group.position.set(p.edge[0], 0, p.edge[1]);
  // Cylinder angle: x = r sin(theta), z = r cos(theta)
  const facing = Math.atan2(p.facing[0], p.facing[1]);
  const g = p.groundY;
  const parts: [HTMLCanvasElement | null, number, number, number, boolean][] = [
    [paintSky(), 70, g, 60, true],
    [paintMountains(), 55, g, 24, false],
    [paintHills(), 38, g, 14, false],
    [paintJungle(), 18, g, 9, false],
  ];
  for (const [c, r, bottom, h, opaque] of parts) {
    const m = layer(c, r, bottom, h, facing, opaque);
    if (m) group.add(m);
  }
  // Sky cap over the top, and the ground (half discs on the view side)
  const cap = new THREE.Mesh(
    new THREE.CircleGeometry(70, 32, Math.atan2(p.facing[1], p.facing[0]) - Math.PI / 2, Math.PI),
    new THREE.MeshBasicMaterial({ color: '#5fb4f0', side: THREE.DoubleSide })
  );
  cap.rotation.x = Math.PI / 2;
  cap.position.y = g + 60;
  const groundCanvas = paintGround();
  const ground = new THREE.Mesh(
    new THREE.CircleGeometry(70, 48, Math.atan2(-p.facing[1], p.facing[0]) - Math.PI / 2, Math.PI),
    new THREE.MeshBasicMaterial(groundCanvas ? { map: texture(groundCanvas) } : { color: '#7cc45c' })
  );
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = g;
  // Half discs: a circle angle t lands at (cos t, sin t) on the floor plan for the cap (turned +90°
  // about x) and at (cos t, -sin t) for the ground (turned -90°), so each starts a quarter turn
  // before the view direction
  group.add(cap, ground);
  const riverCanvas = paintRiver();
  if (riverCanvas) {
    const river = new THREE.Mesh(
      new THREE.PlaneGeometry(90, 3),
      new THREE.MeshBasicMaterial({ map: texture(riverCanvas), transparent: true, alphaTest: 0.05 })
    );
    river.rotation.set(-Math.PI / 2, 0, 0, 'YXZ');
    river.rotation.y = facing; // plane's long side runs sideways across the view
    river.position.set(p.facing[0] * 15.8, g + 0.03, p.facing[1] * 15.8);
    group.add(river);
  }

  // Animals, people and birds; positions are (sideways, outwards) in metres from the railing
  const side = new THREE.Vector2(p.facing[1], -p.facing[0]);
  const out = new THREE.Vector2(p.facing[0], p.facing[1]);
  const at = (s: number, o: number, y: number) => new THREE.Vector3(side.x * s + out.x * o, y, side.y * s + out.y * o);
  type Actor = { sprite: THREE.Sprite; frames: THREE.Texture[]; base: THREE.Vector3; kind: string; phase: number; range: number; speed: number; shadow?: THREE.Mesh };
  const softShadow = shadowTexture();
  const shadowMat = softShadow ? new THREE.MeshBasicMaterial({ map: softShadow, transparent: true, depthWrite: false }) : null;
  const actors: Actor[] = [];
  const place = (kind: keyof typeof CUTOUTS, s: number, o: number, y: number, range = 0, speed = 0) => {
    const c = cutout(kind);
    if (!c) return;
    const base = at(s, o, y);
    c.sprite.position.copy(base);
    group.add(c.sprite);
    // A soft shadow on the ground under animals and people standing on it
    let shadow: THREE.Mesh | undefined;
    if (shadowMat && y === g) {
      const w = Math.abs(c.sprite.scale.x) * 0.8;
      shadow = new THREE.Mesh(new THREE.PlaneGeometry(w, w * 0.35), shadowMat);
      shadow.rotation.set(-Math.PI / 2, facing, 0, 'YXZ');
      shadow.position.set(base.x, g + 0.02, base.z);
      group.add(shadow);
    }
    actors.push({ ...c, base, kind, phase: actors.length * 1.7, range, speed, shadow });
  };
  place('elephant', -6, 13, g, 3, 0.25);
  place('giraffe', 7, 15, g, 1.5, 0.15);
  place('deer', 2, 9, g);
  place('deer', 3.2, 10, g);
  place('person', -2, 8, g, 0, 0);
  place('person2', -3, 8.6, g, 0, 0);
  place('monkey', 9, 16.5, g + 5.2);
  for (let i = 0; i < 5; i++) place('bird', -12 + i * 1.2, 20 + (i % 2) * 2, g + 10 + (i % 3), 24, 1.2);

  const sideV = new THREE.Vector3(side.x, 0, side.y);
  group.userData.update = (t: number) => {
    for (const a of actors) {
      const pos = a.sprite.position;
      const mat = a.sprite.material as THREE.SpriteMaterial;
      if (a.kind === 'bird') {
        // Fly across the view and wrap round, flapping
        const s = ((t * a.speed + a.phase * 3) % a.range) - a.range / 2;
        pos.copy(a.base).addScaledVector(sideV, s + 12);
        pos.y = a.base.y + Math.sin(t * 2 + a.phase) * 0.4;
        mat.map = a.frames[Math.floor(t * 4 + a.phase) % 2];
      } else if (a.range > 0) {
        // Stroll back and forth, facing the way it walks
        const s = Math.sin(t * a.speed + a.phase) * a.range;
        pos.copy(a.base).addScaledVector(sideV, s);
        const w = Math.abs(a.sprite.scale.x);
        a.sprite.scale.x = Math.cos(t * a.speed + a.phase) >= 0 ? w : -w;
        pos.y = a.base.y + Math.abs(Math.sin(t * 3 + a.phase)) * 0.05;
        a.shadow?.position.set(pos.x, a.base.y + 0.02, pos.z);
      } else if (a.kind === 'person' || a.kind === 'person2') {
        mat.map = a.frames[Math.floor(t * 2.5 + a.phase) % 2];
      } else if (a.kind === 'deer') {
        pos.y = a.base.y + Math.max(0, Math.sin(t * 2.2 + a.phase)) ** 6 * 0.4;
      } else {
        pos.y = a.base.y + Math.sin(t * 1.5 + a.phase) * 0.08;
      }
    }
  };
  return group;
};
