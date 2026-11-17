/**
 * Namma Space: draws a venue's generated parts (venue/venue.ts): the corridor (floor tiles, walls with
 * door openings, ceiling) and see-through stand-in boxes for rooms whose scan isn't trained yet.
 * Plain unlit materials with a fixed shade per wall direction, so corners read without scene lights.
 * Every wall of one kind goes into one mesh, so the corridor costs a handful of draw calls.
 */

import * as THREE from 'three';
import type { Venue, VenueRect, VenueWall } from './venue.js';
import { buildDecor } from './decor.js';

const CORRIDOR_WALL = new THREE.Color('#dcd6c9');
const CORRIDOR_CEILING = new THREE.Color('#c9c3b6');
const CORRIDOR_EDGE = new THREE.Color('#7d7568');
const STAND_IN = new THREE.Color('#6fa3dc');
const STAND_IN_EDGE = new THREE.Color('#2f6fb8');
const TILE_M = 0.6;
/** Fake light direction on the floor plan: walls facing it are brighter */
const LIGHT = new THREE.Vector2(0.45, 0.89);

/** Inward normal of a wall on the floor plan (the open side is on the left of a -> b). */
export function wallNormal(w: VenueWall): { x: number; z: number } {
  const dx = w[2] - w[0], dz = w[3] - w[1];
  const len = Math.hypot(dx, dz) || 1;
  return { x: -dz / len, z: dx / len };
}

/** Shade factor 0.72..1 for a wall from its direction. */
export function wallShade(w: VenueWall): number {
  const n = wallNormal(w);
  return 0.86 + 0.14 * (n.x * LIGHT.x + n.z * LIGHT.y);
}

function wallsGeometry(walls: VenueWall[], color: THREE.Color): THREE.BufferGeometry {
  const pos: number[] = [];
  const col: number[] = [];
  for (const w of walls) {
    const [ax, az, bx, bz, y0, y1] = w;
    const s = wallShade(w);
    const c = [color.r * s, color.g * s, color.b * s];
    pos.push(ax, y0, az, bx, y0, bz, bx, y1, bz, ax, y0, az, bx, y1, bz, ax, y1, az);
    for (let i = 0; i < 6; i++) col.push(...c);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  return g;
}

/** Outline of every wall quad (bottom, top and the two ends), for a crisp skirting and door frames. */
function wallEdges(walls: VenueWall[]): THREE.BufferGeometry {
  const pos: number[] = [];
  for (const [ax, az, bx, bz, y0, y1] of walls) {
    pos.push(ax, y0, az, bx, y0, bz, ax, y1, az, bx, y1, bz, ax, y0, az, ax, y1, az, bx, y0, bz, bx, y1, bz);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  return g;
}

/** Horizontal rectangles at height y (or each rect's own 5th value); UVs in metres / TILE_M. */
function rectsGeometry(rects: VenueRect[], y: number, faceDown = false): THREE.BufferGeometry {
  const pos: number[] = [];
  const uv: number[] = [];
  for (const r of rects) {
    const [x0, z0, x1, z1] = r;
    const h = r.length === 5 ? r[4] : y;
    const quad = faceDown
      ? [x0, z0, x1, z0, x1, z1, x0, z0, x1, z1, x0, z1]
      : [x0, z0, x0, z1, x1, z1, x0, z0, x1, z1, x1, z0];
    for (let i = 0; i < quad.length; i += 2) {
      pos.push(quad[i], h, quad[i + 1]);
      uv.push(quad[i] / TILE_M, quad[i + 1] / TILE_M);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  return g;
}

/** Floor tiles: warm grey with thin grout lines (canvas texture, repeats every TILE_M). */
function tileTexture(): THREE.Texture | null {
  if (typeof document === 'undefined') return null;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 128;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  ctx.fillStyle = '#a59c8c';
  ctx.fillRect(0, 0, 128, 128);
  ctx.fillStyle = '#ada594';
  ctx.fillRect(3, 3, 122, 122);
  ctx.strokeStyle = '#857c6d';
  ctx.lineWidth = 3;
  ctx.strokeRect(0, 0, 128, 128);
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/** A label that always faces the camera (canvas sprite), e.g. over a stand-in room. */
function labelSprite(lines: string[]): THREE.Sprite | null {
  if (typeof document === 'undefined') return null;
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  const font = (px: number, weight = 600) => `${weight} ${px}px system-ui, sans-serif`;
  canvas.width = 640;
  canvas.height = 64 + 44 * (lines.length - 1) + 24;
  ctx.fillStyle = 'rgba(16, 32, 56, 0.78)';
  ctx.beginPath();
  ctx.roundRect(0, 0, canvas.width, canvas.height, 24);
  ctx.fill();
  ctx.fillStyle = '#ffffff';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  lines.forEach((line, i) => {
    ctx.font = i === 0 ? font(44) : font(28, 400);
    ctx.fillText(line, canvas.width / 2, 44 + i * 44);
  });
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true }));
  const w = 1.6;
  sprite.scale.set(w, (w * canvas.height) / canvas.width, 1);
  sprite.renderOrder = 10;
  return sprite;
}

/** The corridor and stand-in rooms of a venue as one group, ready to add to the scene. */
export function buildVenueGroup(venue: Venue): THREE.Group {
  const group = new THREE.Group();
  group.name = 'venue';
  const c = venue.geometry.corridor;

  const tiles = tileTexture();
  const floor = new THREE.Mesh(
    rectsGeometry(c.floors, 0.002),
    new THREE.MeshBasicMaterial(tiles ? { map: tiles } : { color: '#a59c8c' })
  );
  floor.name = 'corridor-floor';
  const walls = new THREE.Mesh(
    wallsGeometry(c.walls, CORRIDOR_WALL),
    new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide })
  );
  walls.name = 'corridor-walls';
  const ceiling = new THREE.Mesh(
    rectsGeometry(c.ceilings, c.height_m, true),
    new THREE.MeshBasicMaterial({ color: CORRIDOR_CEILING, side: THREE.DoubleSide })
  );
  ceiling.name = 'corridor-ceiling';
  const edges = new THREE.LineSegments(wallEdges(c.walls), new THREE.LineBasicMaterial({ color: CORRIDOR_EDGE }));
  edges.name = 'corridor-edges';
  group.add(floor, walls, ceiling, edges);

  for (const s of venue.geometry.stand_ins) {
    const box = new THREE.Group();
    box.name = `stand-in-${s.key}`;
    const wallMesh = new THREE.Mesh(
      wallsGeometry(s.walls, STAND_IN),
      new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide, transparent: true, opacity: 0.28, depthWrite: false })
    );
    const floorMesh = new THREE.Mesh(
      rectsGeometry(s.floors, 0.003),
      new THREE.MeshBasicMaterial({ color: STAND_IN, transparent: true, opacity: 0.4, depthWrite: false })
    );
    const outline = new THREE.LineSegments(wallEdges(s.walls), new THREE.LineBasicMaterial({ color: STAND_IN_EDGE }));
    box.add(floorMesh, wallMesh, outline);
    const label = labelSprite([s.label, 'Stand-in box until its scan is ready']);
    if (label) {
      label.position.set(s.label_at[0], s.label_at[1], s.label_at[2]);
      box.add(label);
    }
    group.add(box);
  }
  const decor = buildDecor(venue);
  group.add(decor);
  /** Call every frame with the time in seconds: moves the balcony view's animals, people and birds */
  group.userData.update = decor.userData.update;
  return group;
}

export function disposeGroup(group: THREE.Object3D): void {
  group.traverse(obj => {
    const m = obj as THREE.Mesh;
    m.geometry?.dispose();
    const mat = m.material as THREE.Material | THREE.Material[] | undefined;
    for (const one of Array.isArray(mat) ? mat : mat ? [mat] : []) {
      (one as THREE.MeshBasicMaterial).map?.dispose();
      one.dispose();
    }
  });
}
