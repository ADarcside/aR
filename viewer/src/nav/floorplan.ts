/**
 * Namma Space: floor plan shapes for the minimap (Round 2)
 *
 * Turns a NavGrid (grid.json) into a clean plan: the room outline as closed rings with straight
 * walls, plus furniture as boxes aligned to the room axes. Pure: no DOM, so it is unit-tested with
 * small hand-made grids.
 *
 * Obstacles come from the height layers (occupied cells per slice, not shrunk by the body radius).
 * Without layers the walkable bits grown back by the body radius stand in. The grid covers the
 * scene bounds plus agent_radius_m on every side (pipeline/grid.py), so that margin is wall.
 *
 * Hard rule: a box never covers a walkable cell, so the map never draws furniture under a route.
 */

import type { NavGrid } from '../contracts/types.js';
import { decodeBase64ToBytes } from '../collision/grid.js';

export interface PlanBox {
  id: number;
  minX: number;
  minZ: number;
  maxX: number;
  maxZ: number;
  tall: boolean;
}

export interface FloorPlan {
  /** Closed rings in world metres, outer ring first, then holes (solid islands inside the room) */
  outline: { x: number; z: number }[][];
  boxes: PlanBox[];
  source: 'layers' | 'free_bits';
}

/** Tuning values (see the build spec); world metres unless noted */
export const PLAN_TUNING = {
  /** Height band that counts as an obstacle */
  bandLoM: 0.2,
  bandHiM: 1.7,
  /** Occupied slices in the band for a cell to count as occupied */
  minSlices: 2,
  /** Share of the band occupied for a cell to count as solid (wall or tall furniture) */
  solidShare: 0.9,
  /** Furniture is found band by band, top down; a cell counts with this many occupied slices */
  furnitureBands: [
    { loM: 1.1, hiM: 1.7, minSlices: 1 },
    { loM: 0.6, hiM: 1.1, minSlices: 1 },
    { loM: 0.2, hiM: 0.6, minSlices: 2 },
  ],
  /** Morphological close on the furniture mask (gap width it bridges) */
  closeM: 0.1,
  /** Enclosed empty pockets up to this size inside furniture are filled (a bed frame's middle) (m²) */
  maxHoleM2: 4,
  /** Morphological open after filling: strips thinner than this are dropped */
  openM: 0.1,
  /** Blobs smaller than this are dropped (m²) */
  minBlobM2: 0.08,
  /** A blob that fills at least this share of its bounding box becomes that box */
  boxFill: 0.65,
  /** How many times a poorly filled blob may be split at its narrowest neck */
  maxSplits: 1,
  /** A box edge within this distance of a wall snaps onto it */
  wallSnapM: 0.15,
  /** Wall steps shorter than this are flattened */
  jogM: 0.3,
  /** Solid share of a box's cells for it to count as tall (cupboard, pillar) */
  tallShare: 0.5,
};

/** Inclusive cell rectangle */
interface CellBox {
  c0: number;
  r0: number;
  c1: number;
  r1: number;
  cells: number;
  solid: number;
}

const bit = (bytes: Uint8Array, i: number): number => (bytes[i >> 3] >> (7 - (i & 7))) & 1;

/** Square dilation (radius r cells); cells outside the grid count as empty */
function dilate(mask: Uint8Array, w: number, h: number, r: number): Uint8Array {
  if (r <= 0) return mask.slice();
  const tmp = new Uint8Array(w * h);
  const out = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let v = 0;
      for (let k = Math.max(0, x - r); k <= Math.min(w - 1, x + r) && !v; k++) v = mask[y * w + k];
      tmp[y * w + x] = v;
    }
  }
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let v = 0;
      for (let k = Math.max(0, y - r); k <= Math.min(h - 1, y + r) && !v; k++) v = tmp[k * w + x];
      out[y * w + x] = v;
    }
  }
  return out;
}

/** Square erosion (radius r cells); cells outside the grid count as `edge` */
function erode(mask: Uint8Array, w: number, h: number, r: number, edge: 0 | 1 = 0): Uint8Array {
  const inv = new Uint8Array(w * h);
  for (let i = 0; i < inv.length; i++) inv[i] = mask[i] ? 0 : 1;
  // Pad so the outside counts as `edge`
  const pw = w + 2 * r;
  const ph = h + 2 * r;
  const padded = new Uint8Array(pw * ph).fill(edge ? 0 : 1);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) padded[(y + r) * pw + x + r] = inv[y * w + x];
  const grown = dilate(padded, pw, ph, r);
  const out = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) out[y * w + x] = grown[(y + r) * pw + x + r] ? 0 : 1;
  return out;
}

/** Connected components of a mask; returns labels (0 = background) and each component's cells */
function components(mask: Uint8Array, w: number, h: number, eight: boolean): { labels: Int32Array; groups: number[][] } {
  const labels = new Int32Array(w * h);
  const groups: number[][] = [];
  const stack: number[] = [];
  for (let start = 0; start < mask.length; start++) {
    if (!mask[start] || labels[start]) continue;
    const id = groups.length + 1;
    const cells: number[] = [];
    labels[start] = id;
    stack.push(start);
    while (stack.length) {
      const i = stack.pop()!;
      cells.push(i);
      const x = i % w;
      const y = (i - x) / w;
      for (let dy = -1; dy <= 1; dy++) {
        for (let dx = -1; dx <= 1; dx++) {
          if ((!dx && !dy) || (!eight && dx && dy)) continue;
          const nx = x + dx;
          const ny = y + dy;
          if (nx < 0 || ny < 0 || nx >= w || ny >= h) continue;
          const j = ny * w + nx;
          if (mask[j] && !labels[j]) {
            labels[j] = id;
            stack.push(j);
          }
        }
      }
    }
    groups.push(cells);
  }
  return { labels, groups };
}

function boxOf(cells: number[], w: number, solid: Uint8Array): CellBox {
  let c0 = Infinity, r0 = Infinity, c1 = -1, r1 = -1, s = 0;
  for (const i of cells) {
    const c = i % w;
    const r = (i - c) / w;
    if (c < c0) c0 = c;
    if (c > c1) c1 = c;
    if (r < r0) r0 = r;
    if (r > r1) r1 = r;
    s += solid[i];
  }
  return { c0, r0, c1, r1, cells: cells.length, solid: s };
}

const area = (b: CellBox): number => (b.c1 - b.c0 + 1) * (b.r1 - b.r0 + 1);

/**
 * Fits boxes to one blob: its bounding box, or, when the blob fills that box poorly (two pieces
 * touching, an L shape), split it along the straight line that leaves the two tightest boxes.
 */
function fitBlob(cells: number[], w: number, solid: Uint8Array, minCells: number, splitsLeft: number): CellBox[] {
  const b = boxOf(cells, w, solid);
  if (b.cells / area(b) >= PLAN_TUNING.boxFill || splitsLeft <= 0) return [b];
  const bw = b.c1 - b.c0 + 1;
  const bh = b.r1 - b.r0 + 1;
  // Extent of the blob in each column (rows) and each row (columns), plus cell counts
  const colLo = new Array<number>(bw).fill(Infinity), colHi = new Array<number>(bw).fill(-Infinity);
  const rowLo = new Array<number>(bh).fill(Infinity), rowHi = new Array<number>(bh).fill(-Infinity);
  const colN = new Array<number>(bw).fill(0), rowN = new Array<number>(bh).fill(0);
  for (const i of cells) {
    const c = i % w;
    const r = (i - c) / w;
    const x = c - b.c0, y = r - b.r0;
    colLo[x] = Math.min(colLo[x], r); colHi[x] = Math.max(colHi[x], r); colN[x]++;
    rowLo[y] = Math.min(rowLo[y], c); rowHi[y] = Math.max(rowHi[y], c); rowN[y]++;
  }
  // Best cut along one axis: total area of the two boxes (first `k` lines vs the rest)
  const bestCut = (lo: number[], hi: number[], cnt: number[]): { k: number; cost: number } => {
    const len = lo.length;
    const span = (from: number, to: number) => {
      let l = Infinity, h = -Infinity, first = -1, last = -1, nCells = 0;
      for (let k = from; k < to; k++) {
        if (!cnt[k]) continue;
        if (first < 0) first = k;
        last = k;
        l = Math.min(l, lo[k]); h = Math.max(h, hi[k]); nCells += cnt[k];
      }
      return first < 0 ? { a: 0, n: 0 } : { a: (last - first + 1) * (h - l + 1), n: nCells };
    };
    let best = { k: -1, cost: Infinity };
    for (let k = 1; k < len; k++) {
      const p = span(0, k), q = span(k, len);
      if (p.n < minCells || q.n < minCells) continue;
      const cost = p.a + q.a;
      if (cost < best.cost) best = { k, cost };
    }
    return best;
  };
  const cx = bestCut(colLo, colHi, colN);
  const cz = bestCut(rowLo, rowHi, rowN);
  const pick = cx.cost <= cz.cost ? { alongX: true, k: cx.k, cost: cx.cost } : { alongX: false, k: cz.k, cost: cz.cost };
  // Only split when it clearly tightens the fit
  if (pick.k < 0 || pick.cost > area(b) * 0.85) return [b];
  const cut = pick.alongX ? b.c0 + pick.k : b.r0 + pick.k;
  const first: number[] = [];
  const second: number[] = [];
  for (const i of cells) {
    const col = i % w;
    ((pick.alongX ? col : (i - col) / w) < cut ? first : second).push(i);
  }
  return [first, second].flatMap((part) => fitBlob(part, w, solid, minCells, splitsLeft - 1));
}

/** Shrinks a box until it covers no walkable cell; null if nothing is left */
function trimToFree(b: CellBox, free: Uint8Array, w: number): CellBox | null {
  const box = { ...b };
  const lineFree = (c0: number, r0: number, c1: number, r1: number): number => {
    let n = 0;
    for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) n += free[r * w + c];
    return n;
  };
  for (;;) {
    if (box.c0 > box.c1 || box.r0 > box.r1) return null;
    if (!lineFree(box.c0, box.r0, box.c1, box.r1)) return box;
    const sides = [
      lineFree(box.c0, box.r0, box.c0, box.r1),
      lineFree(box.c1, box.r0, box.c1, box.r1),
      lineFree(box.c0, box.r0, box.c1, box.r0),
      lineFree(box.c0, box.r1, box.c1, box.r1),
    ];
    // Shrink the side whose edge line holds the largest share of walkable cells
    const len = [box.r1 - box.r0 + 1, box.r1 - box.r0 + 1, box.c1 - box.c0 + 1, box.c1 - box.c0 + 1];
    let k = 0;
    for (let s = 1; s < 4; s++) if (sides[s] / len[s] > sides[k] / len[k]) k = s;
    if (k === 0) box.c0++;
    else if (k === 1) box.c1--;
    else if (k === 2) box.r0++;
    else box.r1--;
  }
}

/** Extends box edges that sit within `reach` cells of a wall onto the wall */
function snapToWalls(b: CellBox, floor: Uint8Array, w: number, h: number, reach: number): CellBox {
  const box = { ...b };
  const isWall = (c: number, r: number): boolean => c < 0 || r < 0 || c >= w || r >= h || !floor[r * w + c];
  const mostlyWall = (cells: [number, number][]): boolean =>
    cells.filter(([c, r]) => isWall(c, r)).length * 2 >= cells.length;
  const span = (a: number, z: number): number[] => Array.from({ length: z - a + 1 }, (_, k) => a + k);
  for (let d = 1; d <= reach; d++) {
    if (mostlyWall(span(box.r0, box.r1).map((r) => [b.c0 - d, r]))) { box.c0 = b.c0 - d + 1; break; }
  }
  for (let d = 1; d <= reach; d++) {
    if (mostlyWall(span(box.r0, box.r1).map((r) => [b.c1 + d, r]))) { box.c1 = b.c1 + d - 1; break; }
  }
  for (let d = 1; d <= reach; d++) {
    if (mostlyWall(span(box.c0, box.c1).map((c) => [c, b.r0 - d]))) { box.r0 = b.r0 - d + 1; break; }
  }
  for (let d = 1; d <= reach; d++) {
    if (mostlyWall(span(box.c0, box.c1).map((c) => [c, b.r1 + d]))) { box.r1 = b.r1 + d - 1; break; }
  }
  return box;
}

/**
 * Traces the edges of a mask into closed rings of cell-corner points (column, row), with
 * collinear points removed. Rings run with the mask on their left in (column, row) space.
 */
function traceRings(mask: Uint8Array, w: number, h: number): [number, number][][] {
  const on = (c: number, r: number): boolean => c >= 0 && r >= 0 && c < w && r < h && mask[r * w + c] === 1;
  // Directed edges keyed by start corner; corner id = r * (w + 1) + c
  const W1 = w + 1;
  const out = new Map<number, number[]>();
  const add = (c0: number, r0: number, c1: number, r1: number) => {
    const k = r0 * W1 + c0;
    const list = out.get(k);
    const v = r1 * W1 + c1;
    if (list) list.push(v);
    else out.set(k, [v]);
  };
  for (let r = 0; r < h; r++) {
    for (let c = 0; c < w; c++) {
      if (!on(c, r)) continue;
      if (!on(c, r - 1)) add(c + 1, r, c, r); // top edge, run west
      if (!on(c - 1, r)) add(c, r, c, r + 1); // left edge, run south
      if (!on(c, r + 1)) add(c, r + 1, c + 1, r + 1); // bottom edge, run east
      if (!on(c + 1, r)) add(c + 1, r + 1, c + 1, r); // right edge, run north
    }
  }
  const rings: [number, number][][] = [];
  const take = (from: number, prevDir: [number, number] | null): number | undefined => {
    const list = out.get(from);
    if (!list || !list.length) return undefined;
    if (list.length === 1 || !prevDir) {
      const v = list.shift()!;
      if (!list.length) out.delete(from);
      return v;
    }
    // Two edges leave this corner (cells touching diagonally): turn left, which keeps them apart
    const fc = from % W1;
    const fr = (from - fc) / W1;
    let pick = 0;
    let bestTurn = -Infinity;
    list.forEach((v, idx) => {
      const vc = v % W1;
      const vr = (v - vc) / W1;
      const d: [number, number] = [vc - fc, vr - fr];
      // In (column, row) space with rows pointing down, a left turn has a negative cross product
      const turn = -(prevDir[0] * d[1] - prevDir[1] * d[0]);
      if (turn > bestTurn) { bestTurn = turn; pick = idx; }
    });
    const v = list.splice(pick, 1)[0];
    if (!list.length) out.delete(from);
    return v;
  };
  while (out.size) {
    const start = out.keys().next().value as number;
    const pts: number[] = [start];
    let cur = start;
    let prev: [number, number] | null = null;
    for (let guard = 0; guard < 4 * (w + 1) * (h + 1); guard++) {
      const nxt = take(cur, prev);
      if (nxt === undefined) break;
      const cc = cur % W1, cr = (cur - cc) / W1, nc = nxt % W1, nr = (nxt - nc) / W1;
      prev = [nc - cc, nr - cr];
      cur = nxt;
      if (cur === start) break;
      pts.push(cur);
    }
    const ring = pts.map((p): [number, number] => [p % W1, Math.floor(p / W1)]);
    // Drop collinear corners
    const simple = ring.filter((p, i) => {
      const a = ring[(i - 1 + ring.length) % ring.length];
      const b = ring[(i + 1) % ring.length];
      return (p[0] - a[0]) * (b[1] - p[1]) - (p[1] - a[1]) * (b[0] - p[0]) !== 0;
    });
    if (simple.length >= 4) rings.push(simple);
  }
  return rings;
}

const ringArea = (ring: [number, number][]): number => {
  let s = 0;
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i];
    const b = ring[(i + 1) % ring.length];
    s += a[0] * b[1] - b[0] * a[1];
  }
  return s / 2;
};

/** Closes gaps, fills enclosed pockets (a bed frame's middle) and drops thin strips */
function cleanFurniture(mask: Uint8Array, wall: Uint8Array, free: Uint8Array, w: number, h: number, cell: number): Uint8Array {
  const T = PLAN_TUNING;
  const n = w * h;
  let fur = mask;
  const close = Math.max(0, Math.round(T.closeM / cell / 2));
  if (close) fur = erode(dilate(fur, w, h, close), w, h, close, 0);
  for (let i = 0; i < n; i++) if (wall[i]) fur[i] = 0;
  const maxHole = Math.round(T.maxHoleM2 / (cell * cell));
  const empty = new Uint8Array(n);
  for (let i = 0; i < n; i++) empty[i] = fur[i] || wall[i] ? 0 : 1;
  for (const pocket of components(empty, w, h, false).groups) {
    if (pocket.length > maxHole) continue;
    const open = pocket.some((i) => {
      if (free[i]) return true;
      const c = i % w;
      const r = (i - c) / w;
      return c === 0 || r === 0 || c === w - 1 || r === h - 1 ||
        wall[i - 1] === 1 || wall[i + 1] === 1 || wall[i - w] === 1 || wall[i + w] === 1;
    });
    if (!open) for (const i of pocket) fur[i] = 1;
  }
  const opn = Math.max(0, Math.round(T.openM / cell / 2));
  if (opn) fur = dilate(erode(fur, w, h, opn, 1), w, h, opn);
  for (let i = 0; i < n; i++) if (wall[i] || free[i]) fur[i] = 0;
  return fur;
}

/** Shared masks behind a plan; exported for the minimap's tag fitting */
export interface PlanMasks {
  w: number;
  h: number;
  free: Uint8Array;
  /** Room floor after the outline is smoothed (1 = inside the walls) */
  floor: Uint8Array;
}

/** Builds the floor plan for a grid, or null when the grid holds nothing to draw */
export function buildFloorPlan(grid: NavGrid): FloorPlan | null {
  return buildFloorPlanWithMasks(grid)?.plan ?? null;
}

export function buildFloorPlanWithMasks(grid: NavGrid): { plan: FloorPlan; masks: PlanMasks } | null {
  const w = grid.width;
  const h = grid.height;
  const cell = grid.cell_m;
  if (!(w > 0 && h > 0 && cell > 0)) return null;
  const n = w * h;
  const T = PLAN_TUNING;

  const freeBytes = decodeBase64ToBytes(grid.free_bits_b64 || '');
  const free = new Uint8Array(n);
  let freeCount = 0;
  for (let i = 0; i < n; i++) {
    free[i] = (i >> 3) < freeBytes.length ? bit(freeBytes, i) : 0;
    freeCount += free[i];
  }

  // Margin around the scene bounds: the grid adds agent_radius_m on every side
  let pad = Math.round((grid.agent_radius_m || 0) / cell);
  if (2 * pad >= w || 2 * pad >= h) pad = 0;
  const inside = (i: number): boolean => {
    const c = i % w;
    const r = (i - c) / w;
    return c >= pad && r >= pad && c < w - pad && r < h - pad;
  };

  // 1. Obstacles: occupied and solid cells
  const occ = new Uint8Array(n);
  const solid = new Uint8Array(n);
  let bandMasks: Uint8Array[] | null = null;
  let source: FloorPlan['source'] = 'free_bits';
  const L = grid.layers;
  const layerBytes = L ? decodeBase64ToBytes(L.occupied_bits_b64 || '') : null;
  if (L && layerBytes && layerBytes.length * 8 >= L.count * n && L.dy_m > 0) {
    const eps = 1e-6;
    const lo = Math.max(0, Math.ceil((T.bandLoM - L.y0_m) / L.dy_m - eps));
    const hi = Math.min(L.count - 1, Math.floor((T.bandHiM - L.y0_m) / L.dy_m + eps) - 1);
    const bandN = hi - lo + 1;
    if (bandN > 0) {
      source = 'layers';
      const solidN = Math.max(T.minSlices, Math.ceil(T.solidShare * bandN));
      for (let i = 0; i < n; i++) {
        let k = 0;
        for (let l = lo; l <= hi; l++) k += bit(layerBytes, l * n + i);
        occ[i] = k >= T.minSlices ? 1 : 0;
        solid[i] = k >= solidN ? 1 : 0;
      }
      bandMasks = T.furnitureBands.map(({ loM, hiM, minSlices }) => {
        const a = Math.max(0, Math.ceil((loM - L.y0_m) / L.dy_m - eps));
        const b = Math.min(L.count - 1, Math.floor((hiM - L.y0_m) / L.dy_m + eps) - 1);
        const m = new Uint8Array(n);
        for (let i = 0; i < n; i++) {
          let k = 0;
          for (let l = a; l <= b; l++) k += bit(layerBytes, l * n + i);
          m[i] = k >= minSlices ? 1 : 0;
        }
        return m;
      });
    }
  }
  if (source === 'free_bits') {
    if (!freeCount) return null;
    // Walkable bits grown back by the body radius; everything else inside the bounds is an obstacle
    const grown = dilate(free, w, h, Math.max(1, pad));
    for (let i = 0; i < n; i++) occ[i] = grown[i] ? 0 : 1;
  }

  // 2. Wall: the margin, plus solid cells joined to it. Solid islands inside stay furniture (tall)
  const wall = new Uint8Array(n);
  const stack: number[] = [];
  for (let i = 0; i < n; i++) {
    if (!inside(i)) { wall[i] = 1; stack.push(i); }
  }
  while (stack.length) {
    const i = stack.pop()!;
    const c = i % w;
    const r = (i - c) / w;
    const near = [c > 0 ? i - 1 : -1, c < w - 1 ? i + 1 : -1, r > 0 ? i - w : -1, r < h - 1 ? i + w : -1];
    for (const j of near) {
      if (j >= 0 && !wall[j] && solid[j] && !free[j]) { wall[j] = 1; stack.push(j); }
    }
  }

  // 3. Floor: the largest open area, with short wall steps flattened. Walkable cells always stay in
  let floor: Uint8Array = new Uint8Array(n);
  for (let i = 0; i < n; i++) floor[i] = wall[i] ? 0 : 1;
  const floorParts = components(floor, w, h, false).groups;
  if (!floorParts.length) return null;
  const main = floorParts.reduce((a, b) => (b.length > a.length ? b : a));
  floor = new Uint8Array(n);
  for (const i of main) floor[i] = 1;
  const jog = Math.max(1, Math.round(T.jogM / cell / 2));
  floor = erode(dilate(floor, w, h, jog), w, h, jog, 0); // close: fill notches
  floor = dilate(erode(floor, w, h, jog, 0), w, h, jog); // open: cut thin spurs
  for (let i = 0; i < n; i++) if (free[i]) floor[i] = 1;

  const rings = traceRings(floor, w, h)
    .map((ring) => ({ ring, a: ringArea(ring) }))
    .filter((r) => Math.abs(r.a) * cell * cell >= T.minBlobM2)
    .sort((p, q) => Math.abs(q.a) - Math.abs(p.a));
  if (!rings.length) return null;
  const outline = rings.map(({ ring }) =>
    ring.map(([c, r]) => ({ x: grid.origin[0] + c * cell, z: grid.origin[1] + r * cell }))
  );

  // 4. Furniture, one height band at a time from the top down. High bands come first because tall
  // pieces (bunks, shelves) separate cleanly there; lower bands then add what is not yet covered
  const minCells = Math.max(1, Math.round(T.minBlobM2 / (cell * cell)));
  const reach = Math.max(0, Math.round(T.wallSnapM / cell));
  const claimed = new Uint8Array(n);
  const boxes: PlanBox[] = [];
  for (const band of bandMasks ?? [occ]) {
    let fur: Uint8Array = new Uint8Array(n);
    for (let i = 0; i < n; i++) fur[i] = band[i] && !wall[i] && !claimed[i] ? 1 : 0;
    fur = cleanFurniture(fur, wall, free, w, h, cell);
    for (const blob of components(fur, w, h, true).groups) {
      if (blob.length < minCells) continue;
      for (const fitted of fitBlob(blob, w, solid, minCells, T.maxSplits)) {
        const trimmed = trimToFree(snapToWalls(fitted, floor, w, h, reach), free, w);
        if (!trimmed || area(trimmed) < minCells) continue;
        // Mostly on top of a box found in a higher band: the same object
        let covered = 0;
        for (let r = trimmed.r0; r <= trimmed.r1; r++) {
          for (let c = trimmed.c0; c <= trimmed.c1; c++) covered += claimed[r * w + c];
        }
        if (covered > area(trimmed) * 0.5) continue;
        for (let r = trimmed.r0; r <= trimmed.r1; r++) {
          for (let c = trimmed.c0; c <= trimmed.c1; c++) claimed[r * w + c] = 1;
        }
        boxes.push({
          id: boxes.length,
          minX: grid.origin[0] + trimmed.c0 * cell,
          minZ: grid.origin[1] + trimmed.r0 * cell,
          maxX: grid.origin[0] + (trimmed.c1 + 1) * cell,
          maxZ: grid.origin[1] + (trimmed.r1 + 1) * cell,
          tall: fitted.cells > 0 && fitted.solid / fitted.cells >= T.tallShare,
        });
      }
    }
  }

  return { plan: { outline, boxes, source }, masks: { w, h, free, floor } };
}
