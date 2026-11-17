/**
 * Namma Space: cartoon jungle and hills, the view from the corridor balcony.
 * Everything is painted at load time on small canvases (no image files to download): painted
 * half-cylinder layers at growing distances (sky, mountains, hills, jungle) over a ground with a river,
 * plus cut-out animals, people and birds that move a little. Flat colours with dark outlines.
 */

import * as THREE from 'three';
import type { BalconyViewParams, BalconyView } from './index.js';

const INK = '#2b2118';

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

function canvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] | null {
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

function blob(ctx: CanvasRenderingContext2D, fill: string, line = 4) {
  ctx.fillStyle = fill;
  ctx.fill();
  ctx.lineWidth = line;
  ctx.strokeStyle = INK;
  ctx.stroke();
}

function ellipse(ctx: CanvasRenderingContext2D, x: number, y: number, rx: number, ry: number, fill: string, line = 4) {
  ctx.beginPath();
  ctx.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2);
  blob(ctx, fill, line);
}

// ---------------------------------------------------------------------------------------------------
// Painted layers
// ---------------------------------------------------------------------------------------------------

function paintSky(): HTMLCanvasElement | null {
  const cc = canvas(1024, 512);
  if (!cc) return null;
  const [c, ctx] = cc;
  const g = ctx.createLinearGradient(0, 0, 0, 512);
  g.addColorStop(0, '#5fb4f0');
  g.addColorStop(0.7, '#bfe6ff');
  g.addColorStop(1, '#fff3d6');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 1024, 512);
  ctx.beginPath();
  ctx.arc(760, 150, 46, 0, Math.PI * 2);
  ctx.fillStyle = '#fff6a8';
  ctx.fill();
  ctx.lineWidth = 3;
  ctx.strokeStyle = '#f0b93a';
  ctx.stroke();
  const r = rng(7);
  for (let i = 0; i < 7; i++) {
    const x = 60 + r() * 900, y = 60 + r() * 200, s = 0.6 + r() * 0.7;
    ctx.beginPath();
    for (const [dx, dy, rr] of [[0, 0, 34], [32, -14, 30], [62, 0, 32], [30, 10, 30]]) ctx.ellipse(x + dx * s, y + dy * s, rr * s, rr * 0.75 * s, 0, 0, Math.PI * 2);
    ctx.fillStyle = '#ffffff';
    ctx.fill();
  }
  return c;
}

/** A row of rolling hills (sum of waves) filling the bottom of a transparent canvas */
function paintRidge(seed: number, top: number, colors: [string, string], trees: number, treeColor: string): HTMLCanvasElement | null {
  const cc = canvas(2048, 512);
  if (!cc) return null;
  const [c, ctx] = cc;
  const r = rng(seed);
  const waves = Array.from({ length: 4 }, () => ({ a: 20 + r() * 50, f: 1 + Math.floor(r() * 5), p: r() * 6.28 }));
  const yAt = (x: number) => top + waves.reduce((s, w) => s + w.a * Math.sin((x / 2048) * Math.PI * 2 * w.f + w.p), 0);
  ctx.beginPath();
  ctx.moveTo(0, 512);
  for (let x = 0; x <= 2048; x += 16) ctx.lineTo(x, yAt(x));
  ctx.lineTo(2048, 512);
  ctx.closePath();
  const g = ctx.createLinearGradient(0, top - 120, 0, 512);
  g.addColorStop(0, colors[0]);
  g.addColorStop(1, colors[1]);
  blob(ctx, g as unknown as string, 5);
  for (let i = 0; i < trees; i++) {
    const x = r() * 2048, y = yAt(x) + 10 + r() * 60, s = 10 + r() * 14;
    ellipse(ctx, x, y - s, s, s * 1.2, treeColor, 3);
  }
  return c;
}

function paintMountains(): HTMLCanvasElement | null {
  const cc = canvas(2048, 512);
  if (!cc) return null;
  const [c, ctx] = cc;
  const r = rng(3);
  for (let i = 0; i < 9; i++) {
    const x = i * 240 + r() * 120 - 60, w = 220 + r() * 160, h = 220 + r() * 170;
    ctx.beginPath();
    ctx.moveTo(x - w, 512);
    ctx.lineTo(x, 512 - h);
    ctx.lineTo(x + w, 512);
    ctx.closePath();
    blob(ctx, i % 2 ? '#7d93b8' : '#8aa0c4', 5);
    // Snow cap
    ctx.beginPath();
    ctx.moveTo(x - w * 0.22, 512 - h * 0.78);
    ctx.lineTo(x, 512 - h);
    ctx.lineTo(x + w * 0.22, 512 - h * 0.78);
    ctx.lineTo(x + w * 0.08, 512 - h * 0.72);
    ctx.lineTo(x - w * 0.06, 512 - h * 0.8);
    ctx.closePath();
    blob(ctx, '#f7fbff', 3);
  }
  return c;
}

function paintJungle(): HTMLCanvasElement | null {
  const cc = canvas(2048, 512);
  if (!cc) return null;
  const [c, ctx] = cc;
  const r = rng(11);
  const greens = ['#3f9a3a', '#4fb346', '#2f8436', '#5cc251'];
  for (let i = 0; i < 46; i++) {
    const x = r() * 2048, base = 512, h = 170 + r() * 230;
    if (r() < 0.35) {
      // Palm: thin bent trunk and a fan of leaves
      ctx.beginPath();
      ctx.moveTo(x, base);
      ctx.quadraticCurveTo(x + 30, base - h / 2, x + 14, base - h);
      ctx.lineWidth = 12;
      ctx.strokeStyle = INK;
      ctx.stroke();
      ctx.lineWidth = 7;
      ctx.strokeStyle = '#a3713f';
      ctx.stroke();
      for (let k = 0; k < 6; k++) {
        const a = (k / 6) * Math.PI * 2;
        ctx.beginPath();
        ctx.ellipse(x + 14 + Math.cos(a) * 34, base - h + Math.sin(a) * 14, 44, 12, a, 0, Math.PI * 2);
        blob(ctx, greens[k % 4], 3);
      }
    } else {
      ctx.fillStyle = '#8a5a33';
      ctx.fillRect(x - 9, base - h * 0.6, 18, h * 0.6);
      ctx.lineWidth = 4;
      ctx.strokeStyle = INK;
      ctx.strokeRect(x - 9, base - h * 0.6, 18, h * 0.6);
      const g = greens[Math.floor(r() * 4)];
      for (let k = 0; k < 4; k++) ellipse(ctx, x + (k - 1.5) * 26, base - h * 0.62 - (k % 2) * 30, 48, 40, g, 4);
      ellipse(ctx, x, base - h * 0.85, 54, 44, g, 4);
    }
  }
  // Bushes along the bottom
  for (let x = 0; x < 2048; x += 50) ellipse(ctx, x + r() * 30, 500, 40, 30, greens[Math.floor(r() * 4)], 3);
  return c;
}

function paintGround(): HTMLCanvasElement | null {
  const cc = canvas(1024, 512);
  if (!cc) return null;
  const [c, ctx] = cc;
  ctx.fillStyle = '#7cc45c';
  ctx.fillRect(0, 0, 1024, 512);
  const r = rng(5);
  for (let i = 0; i < 260; i++) {
    ctx.fillStyle = r() < 0.5 ? '#6db54f' : '#8fd06b';
    ctx.fillRect(r() * 1024, r() * 512, 6 + r() * 10, 3 + r() * 4);
  }
  return c;
}

/** River band (transparent around it), laid on the ground between the animals and the jungle */
function paintRiver(): HTMLCanvasElement | null {
  const cc = canvas(2048, 128);
  if (!cc) return null;
  const [c, ctx] = cc;
  const r = rng(9);
  const yTop = (x: number) => 30 + Math.sin(x / 140) * 14;
  const yBot = (x: number) => 98 + Math.sin(x / 140 + 0.4) * 14;
  ctx.beginPath();
  for (let x = 0; x <= 2048; x += 16) ctx.lineTo(x, yTop(x));
  for (let x = 2048; x >= 0; x -= 16) ctx.lineTo(x, yBot(x));
  ctx.closePath();
  blob(ctx, '#58b7e6', 5);
  ctx.strokeStyle = '#d7f2ff';
  ctx.lineWidth = 4;
  for (let i = 0; i < 40; i++) {
    const x = r() * 2000, y = (yTop(x) + yBot(x)) / 2 + (r() - 0.5) * 30;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + 30, y);
    ctx.stroke();
  }
  return c;
}

// ---------------------------------------------------------------------------------------------------
// Cut-outs: animals, people, birds
// ---------------------------------------------------------------------------------------------------

type Painter = (ctx: CanvasRenderingContext2D, frame: number) => void;

const CUTOUTS: Record<string, { w: number; h: number; m: number; paint: Painter }> = {
  elephant: {
    w: 320, h: 240, m: 2.8,
    paint: ctx => {
      for (const x of [90, 130, 200, 240]) {
        ctx.beginPath();
        ctx.roundRect(x - 16, 140, 32, 90, 8);
        blob(ctx, '#9aa3ad');
      }
      ellipse(ctx, 165, 120, 110, 70, '#a8b1bb');
      ellipse(ctx, 268, 92, 50, 46, '#a8b1bb');
      ctx.beginPath();
      ctx.moveTo(300, 110);
      ctx.quadraticCurveTo(330, 170, 300, 215);
      ctx.lineWidth = 22;
      ctx.strokeStyle = INK;
      ctx.stroke();
      ctx.lineWidth = 15;
      ctx.strokeStyle = '#a8b1bb';
      ctx.stroke();
      ellipse(ctx, 240, 96, 30, 40, '#bfc7cf');
      ellipse(ctx, 282, 80, 6, 6, INK, 0);
    },
  },
  giraffe: {
    w: 220, h: 360, m: 3.6,
    paint: ctx => {
      for (const x of [70, 95, 140, 165]) {
        ctx.beginPath();
        ctx.roundRect(x - 8, 240, 16, 115, 6);
        blob(ctx, '#e8b44a');
      }
      ellipse(ctx, 118, 230, 68, 40, '#f1c35a');
      ctx.beginPath();
      ctx.moveTo(150, 215);
      ctx.lineTo(190, 60);
      ctx.lineTo(205, 66);
      ctx.lineTo(176, 225);
      ctx.closePath();
      blob(ctx, '#f1c35a');
      ellipse(ctx, 196, 52, 26, 18, '#f1c35a');
      for (const [x, y] of [[100, 222], [130, 238], [170, 150], [182, 110], [90, 245]]) ellipse(ctx, x, y, 9, 7, '#b5772c', 2);
      ellipse(ctx, 205, 46, 4, 4, INK, 0);
    },
  },
  deer: {
    w: 200, h: 200, m: 1.4,
    paint: ctx => {
      for (const x of [60, 80, 130, 150]) {
        ctx.beginPath();
        ctx.roundRect(x - 6, 120, 12, 75, 5);
        blob(ctx, '#b66f37');
      }
      ellipse(ctx, 105, 115, 62, 32, '#c98245');
      ellipse(ctx, 165, 70, 22, 18, '#c98245');
      ctx.beginPath();
      ctx.moveTo(160, 52);
      ctx.lineTo(150, 18);
      ctx.moveTo(172, 52);
      ctx.lineTo(186, 16);
      ctx.lineWidth = 5;
      ctx.strokeStyle = INK;
      ctx.stroke();
      for (const [x, y] of [[85, 105], [110, 98], [125, 118]]) ellipse(ctx, x, y, 5, 4, '#f6e2c4', 0);
    },
  },
  monkey: {
    w: 160, h: 180, m: 0.9,
    paint: ctx => {
      ctx.beginPath();
      ctx.moveTo(110, 120);
      ctx.quadraticCurveTo(160, 120, 140, 60);
      ctx.lineWidth = 9;
      ctx.strokeStyle = INK;
      ctx.stroke();
      ellipse(ctx, 80, 120, 36, 44, '#8b5a2b');
      ellipse(ctx, 80, 58, 32, 30, '#8b5a2b');
      ellipse(ctx, 80, 64, 20, 16, '#e3b98a');
      ellipse(ctx, 72, 54, 4, 4, INK, 0);
      ellipse(ctx, 88, 54, 4, 4, INK, 0);
    },
  },
  person: {
    w: 120, h: 240, m: 1.7,
    paint: (ctx, frame) => {
      ctx.beginPath();
      ctx.roundRect(40, 150, 16, 85, 6);
      ctx.roundRect(64, 150, 16, 85, 6);
      blob(ctx, '#3b5b9a');
      ctx.beginPath();
      ctx.roundRect(30, 80, 60, 80, 14);
      blob(ctx, '#ef6b4a');
      // One arm waves (two frames)
      ctx.beginPath();
      ctx.moveTo(88, 95);
      ctx.lineTo(frame ? 112 : 108, frame ? 40 : 60);
      ctx.lineWidth = 12;
      ctx.strokeStyle = INK;
      ctx.stroke();
      ctx.lineWidth = 7;
      ctx.strokeStyle = '#f2c79a';
      ctx.stroke();
      ellipse(ctx, 60, 52, 26, 28, '#f2c79a');
      ctx.beginPath();
      ctx.ellipse(60, 34, 28, 14, 0, Math.PI, 0);
      blob(ctx, '#3a2a1e', 3);
    },
  },
  bird: {
    w: 120, h: 60, m: 0.6,
    paint: (ctx, frame) => {
      ctx.beginPath();
      if (frame) {
        ctx.moveTo(10, 40);
        ctx.quadraticCurveTo(35, 10, 60, 34);
        ctx.quadraticCurveTo(85, 10, 110, 40);
      } else {
        ctx.moveTo(10, 20);
        ctx.quadraticCurveTo(35, 44, 60, 34);
        ctx.quadraticCurveTo(85, 44, 110, 20);
      }
      ctx.lineWidth = 7;
      ctx.strokeStyle = INK;
      ctx.stroke();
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
    [paintRidge(21, 300, ['#6fae6a', '#4f8f52'], 40, '#3f7d45'), 38, g, 14, false],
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
  type Actor = { sprite: THREE.Sprite; frames: THREE.Texture[]; base: THREE.Vector3; kind: string; phase: number; range: number; speed: number };
  const actors: Actor[] = [];
  const place = (kind: keyof typeof CUTOUTS, s: number, o: number, y: number, range = 0, speed = 0) => {
    const c = cutout(kind);
    if (!c) return;
    const base = at(s, o, y);
    c.sprite.position.copy(base);
    group.add(c.sprite);
    actors.push({ ...c, base, kind, phase: actors.length * 1.7, range, speed });
  };
  place('elephant', -6, 13, g, 3, 0.25);
  place('giraffe', 7, 15, g, 1.5, 0.15);
  place('deer', 2, 9, g);
  place('deer', 3.2, 10, g);
  place('person', -2, 8, g, 0, 0);
  place('person', -3, 8.6, g, 0, 0);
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
      } else if (a.kind === 'person') {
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
