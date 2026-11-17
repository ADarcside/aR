/**
 * Namma Space: corridor decor for a joined venue: the walk-out balcony (tiled floor, slab edge and a
 * waist-high grill), posters on the wall facing it, and potted plants. Unlit materials with shading
 * baked from the normals, all painted in code (no image files).
 */

import * as THREE from 'three';
import type { Venue, VenuePoster, VenueRect, VenueWall } from './venue.js';
import { BALCONY_VIEWS } from './views/index.js';

const GRILL = new THREE.Color('#2d3940');
const SLAB = new THREE.Color('#d8d2c4');
const SLAB_M = 0.15;
const BAR_STEP_M = 0.11;
const LIGHT = new THREE.Vector3(0.4, 0.8, 0.45).normalize();

/** Colours each vertex by how much its normal faces a fixed light, so unlit shapes still look round. */
export function bakeShade(geo: THREE.BufferGeometry, color: THREE.Color, ambient = 0.62): THREE.BufferGeometry {
  const g = geo.index ? geo.toNonIndexed() : geo;
  g.computeVertexNormals();
  const n = g.getAttribute('normal');
  const col = new Float32Array(n.count * 3);
  const v = new THREE.Vector3();
  for (let i = 0; i < n.count; i++) {
    v.fromBufferAttribute(n, i);
    const s = ambient + (1 - ambient) * Math.max(0, v.dot(LIGHT));
    col.set([color.r * s, color.g * s, color.b * s], i * 3);
  }
  g.setAttribute('color', new THREE.BufferAttribute(col, 3));
  return g;
}

function canvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] | null {
  if (typeof document === 'undefined') return null;
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');
  return ctx ? [c, ctx] : null;
}

function tex(c: HTMLCanvasElement, repeat = false): THREE.CanvasTexture {
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  if (repeat) t.wrapS = t.wrapT = THREE.RepeatWrapping;
  return t;
}

// ---------------------------------------------------------------------------------------------------
// Balcony
// ---------------------------------------------------------------------------------------------------

/** Grill pieces along each railing edge: bottom and top rails plus vertical bars, as box matrices */
export function grillPieces(rails: VenueWall[], railM: number): THREE.Matrix4[] {
  const out: THREE.Matrix4[] = [];
  const q = new THREE.Quaternion();
  const up = new THREE.Vector3(0, 1, 0);
  for (const [ax, az, bx, bz] of rails) {
    const len = Math.hypot(bx - ax, bz - az);
    if (len < 1e-3) continue;
    q.setFromAxisAngle(up, -Math.atan2(bz - az, bx - ax));
    const mid = (y: number) => new THREE.Vector3((ax + bx) / 2, y, (az + bz) / 2);
    out.push(new THREE.Matrix4().compose(mid(railM), q, new THREE.Vector3(len + 0.05, 0.05, 0.06)));
    out.push(new THREE.Matrix4().compose(mid(0.1), q, new THREE.Vector3(len, 0.035, 0.04)));
    const n = Math.max(1, Math.round(len / BAR_STEP_M));
    for (let i = 0; i <= n; i++) {
      const t = i / n;
      const p = new THREE.Vector3(ax + (bx - ax) * t, railM / 2, az + (bz - az) * t);
      const thick = i === 0 || i === n ? 0.05 : 0.022;
      out.push(new THREE.Matrix4().compose(p, q, new THREE.Vector3(thick, railM, thick)));
    }
  }
  return out;
}

function tileTexture(base: string, grout: string): THREE.Texture | null {
  const cc = canvas(128, 128);
  if (!cc) return null;
  const [c, ctx] = cc;
  ctx.fillStyle = grout;
  ctx.fillRect(0, 0, 128, 128);
  ctx.fillStyle = base;
  ctx.fillRect(3, 3, 122, 122);
  return tex(c, true);
}

function floorRects(rects: VenueRect[], y: number, tile: number): THREE.BufferGeometry {
  const pos: number[] = [];
  const uv: number[] = [];
  for (const [x0, z0, x1, z1] of rects) {
    const quad = [x0, z0, x0, z1, x1, z1, x0, z0, x1, z1, x1, z0];
    for (let i = 0; i < quad.length; i += 2) {
      pos.push(quad[i], y, quad[i + 1]);
      uv.push(quad[i] / tile, quad[i + 1] / tile);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  return g;
}

/** The slab under the balcony: its outer faces below the railing and the underside */
function slabGeometry(floors: VenueRect[], rails: VenueWall[]): THREE.BufferGeometry {
  const pos: number[] = [];
  for (const [ax, az, bx, bz] of rails) {
    pos.push(ax, 0, az, bx, -SLAB_M, bz, bx, 0, bz, ax, 0, az, ax, -SLAB_M, az, bx, -SLAB_M, bz);
  }
  for (const [x0, z0, x1, z1] of floors) {
    pos.push(x0, -SLAB_M, z0, x1, -SLAB_M, z0, x1, -SLAB_M, z1, x0, -SLAB_M, z0, x1, -SLAB_M, z1, x0, -SLAB_M, z1);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  return g;
}

function buildBalcony(b: NonNullable<Venue['geometry']['balcony']>): THREE.Group {
  const group = new THREE.Group();
  group.name = 'balcony';
  const tiles = tileTexture('#c9774e', '#8e4f33');
  const floor = new THREE.Mesh(floorRects(b.floors, 0.003, 0.4), new THREE.MeshBasicMaterial(tiles ? { map: tiles } : { color: '#c9774e' }));
  floor.name = 'balcony-floor';
  const slab = new THREE.Mesh(slabGeometry(b.floors, b.rails), new THREE.MeshBasicMaterial({ color: SLAB.clone().multiplyScalar(0.85), side: THREE.DoubleSide }));
  slab.name = 'balcony-slab';
  const pieces = grillPieces(b.rails, b.rail_m);
  const grill = new THREE.InstancedMesh(
    bakeShade(new THREE.BoxGeometry(1, 1, 1), GRILL, 0.7),
    new THREE.MeshBasicMaterial({ vertexColors: true }),
    pieces.length
  );
  pieces.forEach((m, i) => grill.setMatrixAt(i, m));
  grill.instanceMatrix.needsUpdate = true;
  grill.name = 'balcony-grill';
  group.add(floor, slab, grill);
  const make = BALCONY_VIEWS[b.view.kind];
  if (make) group.add(make({ edge: b.view.edge, facing: b.view.facing, groundY: b.view.ground_y }));
  else console.warn(`[Viewer] balcony view "${b.view.kind}" is not built yet`);
  return group;
}

// ---------------------------------------------------------------------------------------------------
// Posters
// ---------------------------------------------------------------------------------------------------

type PosterPainter = (ctx: CanvasRenderingContext2D, w: number, h: number) => void;

const font = (px: number, weight = 700) => `${weight} ${px}px system-ui, sans-serif`;

function centred(ctx: CanvasRenderingContext2D, text: string, y: number, px: number, color: string, weight = 700) {
  ctx.font = font(px, weight);
  ctx.fillStyle = color;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, ctx.canvas.width / 2, y);
}

export const POSTERS: Record<string, PosterPainter> = {
  'namma-space': (ctx, w, h) => {
    const g = ctx.createLinearGradient(0, 0, 0, h);
    g.addColorStop(0, '#1d2b53');
    g.addColorStop(1, '#3b4f9a');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
    // A little house with a map pin over it
    ctx.fillStyle = '#ffd34d';
    ctx.beginPath();
    ctx.moveTo(w / 2, 150);
    ctx.lineTo(w / 2 + 110, 250);
    ctx.lineTo(w / 2 - 110, 250);
    ctx.fill();
    ctx.fillRect(w / 2 - 80, 250, 160, 120);
    ctx.fillStyle = '#1d2b53';
    ctx.fillRect(w / 2 - 22, 300, 44, 70);
    ctx.fillStyle = '#ff5d6c';
    ctx.beginPath();
    ctx.arc(w / 2, 90, 34, Math.PI, 0);
    ctx.lineTo(w / 2, 160);
    ctx.closePath();
    ctx.fill();
    centred(ctx, 'NAMMA', 450, 72, '#ffffff', 800);
    centred(ctx, 'SPACE', 525, 72, '#ffd34d', 800);
    centred(ctx, 'Walk any room', 610, 30, '#dfe6ff', 500);
    centred(ctx, 'from your browser', 650, 30, '#dfe6ff', 500);
  },
  map: (ctx, w, h) => {
    ctx.fillStyle = '#fbf6ea';
    ctx.fillRect(0, 0, w, h);
    centred(ctx, 'FLOOR MAP', 60, 40, '#2b2118', 800);
    ctx.lineWidth = 6;
    ctx.strokeStyle = '#2b2118';
    // Room 2 | corridor + balcony | K-720 (drawn left to right as seen facing the balcony)
    const box = (x: number, y: number, bw: number, bh: number, fill: string, label: string) => {
      ctx.fillStyle = fill;
      ctx.fillRect(x, y, bw, bh);
      ctx.strokeRect(x, y, bw, bh);
      ctx.save();
      ctx.translate(x + bw / 2, y + bh / 2);
      if (bh > bw * 1.5) ctx.rotate(-Math.PI / 2);
      ctx.font = font(26, 700);
      ctx.fillStyle = '#2b2118';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(label, 0, 0);
      ctx.restore();
    };
    box(370, 200, 110, 360, '#ffd9a8', 'K-720');
    box(170, 330, 200, 100, '#e6e0d2', 'Corridor');
    box(205, 430, 130, 100, '#f2b48c', 'Balcony'); // behind you as you face the poster
    box(50, 300, 120, 180, '#bcd8ff', 'Room 2');
    ctx.fillStyle = '#ff5d6c';
    ctx.beginPath();
    ctx.arc(270, 400, 14, 0, Math.PI * 2);
    ctx.fill();
    centred(ctx, 'You are here', 640, 30, '#ff5d6c', 700);
  },
  team: (ctx, w, h) => {
    ctx.fillStyle = '#2f8a4a';
    ctx.fillRect(0, 0, w, h);
    // Grass tufts, crossed out
    ctx.fillStyle = '#9be36b';
    for (let i = 0; i < 7; i++) {
      const x = 130 + i * 50;
      ctx.beginPath();
      ctx.moveTo(x - 18, 330);
      ctx.lineTo(x, 190 + (i % 2) * 40);
      ctx.lineTo(x + 18, 330);
      ctx.fill();
    }
    ctx.strokeStyle = '#ff5d6c';
    ctx.lineWidth = 22;
    ctx.beginPath();
    ctx.moveTo(110, 180);
    ctx.lineTo(w - 110, 350);
    ctx.stroke();
    centred(ctx, 'TEAM', 450, 48, '#e8ffe0', 600);
    centred(ctx, 'NOGRASS', 520, 76, '#ffffff', 800);
    centred(ctx, 'VIT Vellore', 610, 34, '#e8ffe0', 500);
  },
};

function buildPoster(p: VenuePoster): THREE.Group | null {
  const paint = POSTERS[p.kind];
  const cc = canvas(600, 850);
  if (!paint || !cc) return null;
  paint(cc[1], 600, 850);
  const g = new THREE.Group();
  g.name = `poster-${p.kind}`;
  const frame = new THREE.Mesh(new THREE.PlaneGeometry(p.w + 0.05, p.h + 0.05), new THREE.MeshBasicMaterial({ color: '#3a2c20' }));
  const art = new THREE.Mesh(new THREE.PlaneGeometry(p.w, p.h), new THREE.MeshBasicMaterial({ map: tex(cc[0]) }));
  art.position.z = 0.004;
  g.add(frame, art);
  g.position.set(p.x, p.y, p.z);
  g.rotation.y = Math.atan2(p.facing[0], p.facing[1]);
  return g;
}

// ---------------------------------------------------------------------------------------------------
// Plants
// ---------------------------------------------------------------------------------------------------

let plantParts: { pot: THREE.BufferGeometry; leaves: THREE.BufferGeometry } | null = null;

function plantGeometry() {
  if (plantParts) return plantParts;
  const pot = bakeShade(new THREE.CylinderGeometry(0.17, 0.12, 0.34, 14).translate(0, 0.17, 0), new THREE.Color('#c0643c'));
  const blobs: THREE.BufferGeometry[] = [];
  const spots: [number, number, number, number][] = [[0, 0.62, 0, 0.2], [0.1, 0.5, 0.06, 0.15], [-0.1, 0.52, -0.05, 0.16], [0.03, 0.82, -0.03, 0.15], [-0.05, 0.45, 0.1, 0.13]];
  for (const [x, y, z, r] of spots) blobs.push(new THREE.IcosahedronGeometry(r, 0).translate(x, y, z));
  const pos: number[] = [];
  for (const b of blobs) pos.push(...(b.getAttribute('position').array as Float32Array));
  const leaves = new THREE.BufferGeometry();
  leaves.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  plantParts = { pot, leaves: bakeShade(leaves, new THREE.Color('#3f9a3a'), 0.55) };
  return plantParts;
}

function buildPlant(x: number, z: number, i: number): THREE.Group {
  const parts = plantGeometry();
  const g = new THREE.Group();
  g.name = 'plant';
  const mat = new THREE.MeshBasicMaterial({ vertexColors: true });
  g.add(new THREE.Mesh(parts.pot, mat), new THREE.Mesh(parts.leaves, mat));
  g.position.set(x, 0, z);
  g.rotation.y = i * 1.3;
  g.scale.setScalar(1 + (i % 2) * 0.15);
  return g;
}

/** Balcony with its view, posters and plants; group.userData.update(seconds) animates the view. */
export function buildDecor(venue: Venue): THREE.Group {
  const group = new THREE.Group();
  group.name = 'decor';
  const b = venue.geometry.balcony;
  let view: THREE.Object3D | null = null;
  if (b) {
    const balcony = buildBalcony(b);
    group.add(balcony);
    view = balcony.children.find(c => typeof c.userData.update === 'function') ?? null;
  }
  for (const p of venue.geometry.decor?.posters ?? []) {
    const poster = buildPoster(p);
    if (poster) group.add(poster);
  }
  (venue.geometry.decor?.plants ?? []).forEach((p, i) => group.add(buildPlant(p.x, p.z, i)));
  group.userData.update = (t: number) => (view?.userData.update as ((t: number) => void) | undefined)?.(t);
  return group;
}
