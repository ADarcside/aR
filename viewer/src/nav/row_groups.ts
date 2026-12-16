/**
 * Namma Space: row groups for seat tags (pure logic, no DOM).
 * A hall has dozens of seat tags ("Row H Seat 5"). This module finds the rows among the tags so the 3D view and the
 * minimap can show one marker per row that opens on click, instead of every seat at once.
 * Only seats in rows are grouped (seat-grid metadata, or names like "Row H Seat 5"); every other tag is untouched,
 * so rooms without such names get an empty model and look exactly as before.
 */

import type { POI } from '../contracts/types.js';

type Vec3 = { x: number; y: number; z: number };

export interface RowGroup {
  key: string;
  label: string; // "Row H"
  short: string; // "H"
  members: POI[]; // seats in physical order
  memberShort: Map<string, string>; // poi_id -> "H5"
  head: POI | null;
  ends: [Vec3, Vec3];
  line: { x: number; z: number }[];
  cluster: string;
  rank: number;
}

export interface RowGroupModel {
  groups: RowGroup[];
  roleOf(poiId: string): { group: RowGroup; role: 'member' | 'head' } | undefined;
}

const SEAT_RE = /^\s*(.*?)\s*\brow\s*([a-z]{1,2}|\d{1,3})\b[\s,:\-–]*seat\s*(\d{1,3})\b\s*(.*?)\s*$/i;
const ROW_RE = /^\s*(.*?)\s*\brow\s*([a-z]{1,2}|\d{1,3})\b\s*(.*?)\s*$/i;
const CORNER_RE = /^([A-Za-z]{1,2})\s?(\d{1,3})$/;

export function parseSeatName(name: string): { pre: string; row: string; seat: number; post: string } | null {
  const m = SEAT_RE.exec(name);
  if (!m) return null;
  return { pre: m[1], row: m[2].toUpperCase(), seat: parseInt(m[3], 10), post: m[4] };
}

/** "Row H" or "Row H (Centre)": a row name without a seat */
export function parseRowName(name: string): { pre: string; row: string; post: string } | null {
  if (/\bseat\b/i.test(name)) return null;
  const m = ROW_RE.exec(name);
  if (!m) return null;
  // Only a row name when nothing but block words surround it ("Rowing machine" never reaches here: \brow\b)
  return { pre: m[1], row: m[2].toUpperCase(), post: m[3] };
}

/** Natural order of a row id: A < B < ... < Z < AA; numbers numerically */
export function rowOrder(row: string): number {
  if (/^\d+$/.test(row)) return parseInt(row, 10);
  let n = 0;
  for (const ch of row.toUpperCase()) n = n * 26 + (ch.charCodeAt(0) - 64);
  return n;
}

function median(a: number[]): number {
  if (!a.length) return 0;
  const s = a.slice().sort((x, y) => x - y);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

interface Seat {
  poi: POI;
  seat: number;
  key: string;
  row: string;
  cluster: string;
  block: string;
}

function seatInfo(poi: POI): Seat | null {
  const md = poi.metadata;
  if (md && md.kind === 'seat' && typeof md.row === 'string' && md.row) {
    const row = String(md.row).toUpperCase();
    const seat = Number(md.seat);
    const block = typeof md.block === 'string' ? md.block : '';
    if (Number.isFinite(seat)) {
      return { poi, seat, row, block, key: `${block.toLowerCase()}|${row}|`, cluster: `${block.toLowerCase()}|` };
    }
  }
  const p = parseSeatName(poi.name);
  if (!p) return null;
  const pre = p.pre.toLowerCase();
  const post = p.post.toLowerCase();
  return { poi, seat: p.seat, row: p.row, block: p.pre, key: `${pre}|${p.row}|${post}`, cluster: `${pre}|${post}` };
}

function dist2(a: { x: number; z: number }, b: { x: number; z: number }): number {
  return Math.hypot(a.x - b.x, a.z - b.z);
}

/** Distance from a point to a polyline, extended by `ext` metres beyond each end */
function distToLine(pt: { x: number; z: number }, line: { x: number; z: number }[], ext: number): number {
  if (line.length === 0) return Infinity;
  if (line.length === 1) return dist2(pt, line[0]);
  const a = line[0];
  const b = line[line.length - 1];
  const dx = b.x - a.x;
  const dz = b.z - a.z;
  const len = Math.hypot(dx, dz) || 1;
  const t = ((pt.x - a.x) * dx + (pt.z - a.z) * dz) / len; // metres along the row
  if (t < -ext || t > len + ext) return Infinity;
  return Math.abs((pt.x - a.x) * dz - (pt.z - a.z) * dx) / len;
}

export function buildRowGroups(pois: POI[], minSeats = 3): RowGroupModel {
  const byKey = new Map<string, Seat[]>();
  const seatIds = new Set<string>();
  for (const poi of pois) {
    const s = seatInfo(poi);
    if (!s) continue;
    seatIds.add(poi.poi_id);
    const list = byKey.get(s.key);
    if (list) list.push(s);
    else byKey.set(s.key, [s]);
  }

  interface Draft {
    key: string;
    row: string;
    cluster: string;
    block: string;
    seats: Seat[];
  }
  const drafts: Draft[] = [];

  for (const [key, seats] of byKey) {
    // physical order: seat number
    seats.sort((a, b) => a.seat - b.seat);
    // gap split: one row letter running through two blocks across an aisle
    const steps: number[] = [];
    for (let i = 1; i < seats.length; i++) steps.push(dist2(seats[i - 1].poi.position, seats[i].poi.position));
    const med = median(steps);
    let cur: Seat[] = [seats[0]];
    const parts: Seat[][] = [];
    for (let i = 1; i < seats.length; i++) {
      const step = steps[i - 1];
      if (step > 2.5 * med && step > 1.0) {
        parts.push(cur);
        cur = [];
      }
      cur.push(seats[i]);
    }
    parts.push(cur);
    parts.forEach((p, i) => {
      drafts.push({
        key: i === 0 ? key : `${key}#${i}`,
        row: p[0].row,
        cluster: p[0].cluster,
        block: p[0].block,
        seats: p,
      });
    });
  }

  const kept = drafts.filter(d => d.seats.length >= minSeats);
  const groups: RowGroup[] = [];
  const memberOf = new Map<string, RowGroup>();
  const headOf = new Map<string, RowGroup>();

  for (const d of kept) {
    const pts = d.seats.map(s => ({ x: s.poi.position.x, z: s.poi.position.z }));
    const ys = d.seats.map(s => s.poi.position.y);
    const stepList: number[] = [];
    for (let i = 1; i < pts.length; i++) stepList.push(dist2(pts[i - 1], pts[i]));
    const step = median(stepList) || 0.5;
    const push = Math.min(0.5, Math.max(0.25, 0.6 * step));
    const y = median(ys);
    const end = (from: { x: number; z: number }, to: { x: number; z: number }): Vec3 => {
      const dx = to.x - from.x;
      const dz = to.z - from.z;
      const l = Math.hypot(dx, dz) || 1;
      return { x: to.x + (dx / l) * push, y, z: to.z + (dz / l) * push };
    };
    const n = pts.length;
    const g: RowGroup = {
      key: d.key,
      label: `Row ${d.row}`,
      short: d.row,
      members: d.seats.map(s => s.poi),
      memberShort: new Map(d.seats.map(s => [s.poi.poi_id, `${d.row}${s.seat}`])),
      head: null,
      ends: [end(pts[1], pts[0]), end(pts[n - 2], pts[n - 1])],
      line: pts,
      cluster: d.cluster,
      rank: rowOrder(d.row),
    };
    groups.push(g);
    for (const m of g.members) memberOf.set(m.poi_id, g);
  }

  // Hand corner tags ("A1", "H12") join a row only when they sit on its line
  for (const poi of pois) {
    if (seatIds.has(poi.poi_id)) continue;
    const m = CORNER_RE.exec(poi.name.trim());
    if (!m) continue;
    const letter = m[1].toUpperCase();
    const pt = { x: poi.position.x, z: poi.position.z };
    let best: RowGroup | null = null;
    let bestD = Infinity;
    for (const g of groups) {
      if (g.short !== letter) continue;
      const step = g.line.length > 1 ? dist2(g.line[0], g.line[1]) : 0.5;
      const d = distToLine(pt, g.line, step);
      if (d <= 1.0 && d < bestD) {
        best = g;
        bestD = d;
      }
    }
    if (best) {
      best.members.push(poi);
      best.memberShort.set(poi.poi_id, `${letter}${m[2]}`);
      memberOf.set(poi.poi_id, best);
    }
  }

  // A seat typed by hand ("Row H Seat 10", no seat-grid metadata) joins the grid row with the same letter on its line
  for (const d of drafts) {
    if (d.seats.length >= minSeats) continue;
    for (const s of d.seats) {
      const pt = { x: s.poi.position.x, z: s.poi.position.z };
      let best: RowGroup | null = null;
      let bestD = Infinity;
      for (const g of groups) {
        if (g.short !== s.row) continue;
        const step = g.line.length > 1 ? dist2(g.line[0], g.line[1]) : 0.5;
        const dd = distToLine(pt, g.line, step);
        if (dd <= 1.0 && dd < bestD) {
          best = g;
          bestD = dd;
        }
      }
      if (best) {
        best.members.push(s.poi);
        best.memberShort.set(s.poi.poi_id, `${s.row}${s.seat}`);
        memberOf.set(s.poi.poi_id, best);
      }
    }
  }

  // Seats that joined late (hand corner tags, hand seats) go to their place along the row, not the end
  for (const g of groups) {
    const a = g.line[0];
    const b = g.line[g.line.length - 1];
    const dx = b.x - a.x;
    const dz = b.z - a.z;
    const along = (p: POI) => (p.position.x - a.x) * dx + (p.position.z - a.z) * dz;
    g.members.sort((p, q) => along(p) - along(q));
  }

  // Rows that run side by side over the same stretch belong to one block, whatever their block name says
  // (a seat grid that tags the last rows as block "Row H" would otherwise split the block in two)
  mergeClusters(groups);

  // Head tags ("Row H"): matched to the nearest row line within 1.5 m
  for (const poi of pois) {
    if (seatIds.has(poi.poi_id) || memberOf.has(poi.poi_id)) continue;
    const md = poi.metadata;
    let row: string | null = null;
    if (md && md.kind === 'row' && typeof md.row === 'string') row = String(md.row).toUpperCase();
    else {
      const p = parseRowName(poi.name);
      if (p) row = p.row;
    }
    if (!row) continue;
    const pt = { x: poi.position.x, z: poi.position.z };
    let best: RowGroup | null = null;
    let bestD = Infinity;
    for (const g of groups) {
      if (g.short !== row || g.head) continue;
      const d = distToLine(pt, g.line, 1.5);
      if (d <= 1.5 && d < bestD) {
        best = g;
        bestD = d;
      }
    }
    if (best) {
      best.head = poi;
      headOf.set(poi.poi_id, best);
    }
  }

  groups.sort((a, b) => (a.cluster < b.cluster ? -1 : a.cluster > b.cluster ? 1 : a.rank - b.rank));

  return {
    groups,
    roleOf(id: string) {
      const m = memberOf.get(id);
      if (m) return { group: m, role: 'member' as const };
      const h = headOf.get(id);
      if (h) return { group: h, role: 'head' as const };
      return undefined;
    },
  };
}

/** Joins the clusters of rows that are near-parallel, within 2.5 m of each other and overlap along their length */
function mergeClusters(groups: RowGroup[]): void {
  const parent = groups.map((_, i) => i);
  const find = (i: number): number => (parent[i] === i ? i : (parent[i] = find(parent[i])));
  const geo = groups.map(g => {
    const a = g.line[0];
    const b = g.line[g.line.length - 1];
    const len = Math.hypot(b.x - a.x, b.z - a.z) || 1;
    return { a, ux: (b.x - a.x) / len, uz: (b.z - a.z) / len, len, mx: (a.x + b.x) / 2, mz: (a.z + b.z) / 2 };
  });
  for (let i = 0; i < groups.length; i++) {
    for (let j = i + 1; j < groups.length; j++) {
      const p = geo[i];
      const q = geo[j];
      if (Math.abs(p.ux * q.ux + p.uz * q.uz) < 0.9) continue;
      const perp = Math.abs((q.mx - p.a.x) * p.uz - (q.mz - p.a.z) * p.ux);
      if (perp > 2.5) continue;
      // q's span projected onto p's direction must overlap p's span [0, len]
      const qa = (q.a.x - p.a.x) * p.ux + (q.a.z - p.a.z) * p.uz;
      const qb = qa + q.len * (p.ux * q.ux + p.uz * q.uz);
      const lo = Math.min(qa, qb);
      const hi = Math.max(qa, qb);
      if (hi < 0 || lo > p.len) continue;
      parent[find(j)] = find(i);
    }
  }
  const name = new Map<number, string>();
  groups.forEach((g, i) => {
    const r = find(i);
    const cur = name.get(r);
    if (cur === undefined || g.cluster < cur) name.set(r, g.cluster);
  });
  groups.forEach((g, i) => (g.cluster = name.get(find(i))!));
}

const EMPTY_MODEL: RowGroupModel = { groups: [], roleOf: () => undefined };

/** Shared state for the 3D view and the minimap */
export class RowGroups {
  private _pois: POI[] | null = null;
  private _model: RowGroupModel = EMPTY_MODEL;
  private _expanded: string | null = null;
  private _changedAt = 0;

  /** Cached by array identity (activePois is replaced, not edited, outside tag mode) */
  model(pois: POI[]): RowGroupModel {
    if (pois !== this._pois) {
      this._pois = pois;
      this._model = buildRowGroups(pois);
      if (this._expanded && !this._model.groups.some(g => g.key === this._expanded)) this._expanded = null;
    }
    return this._model;
  }

  get expanded(): string | null {
    return this._expanded;
  }

  get changedAt(): number {
    return this._changedAt;
  }

  toggle(key: string): void {
    this._expanded = this._expanded === key ? null : key;
    this._changedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
  }

  /** Opens the row of a seat or of a row tag; anything else leaves the state as it is */
  expandFor(poiId: string | null): void {
    if (!poiId) return;
    const r = this._model.roleOf(poiId);
    if (!r || this._expanded === r.group.key) return;
    this._expanded = r.group.key;
    this._changedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
  }

  collapse(): void {
    if (this._expanded === null) return;
    this._expanded = null;
    this._changedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
  }
}

/**
 * Minimap chip spots. Input: each row's pixel line (first and last seat on the map) with its cluster and rank;
 * output: which end the letter chip sits on. Rows further apart than two chips get all chips on one end,
 * closer rows alternate ends so chips never overlap.
 */
export interface RowPx {
  key: string;
  cluster: string;
  rank: number;
  a: { x: number; y: number }; // first seat
  b: { x: number; y: number }; // last seat
}

export function rowChipSpots(rows: RowPx[], chipH: number, chipW = chipH + 2): Map<string, { x: number; y: number }> {
  const out = new Map<string, { x: number; y: number }>();
  const byCluster = new Map<string, RowPx[]>();
  for (const r of rows) {
    const l = byCluster.get(r.cluster);
    if (l) l.push(r);
    else byCluster.set(r.cluster, [r]);
  }
  for (const list of byCluster.values()) {
    list.sort((p, q) => p.rank - q.rank);
    const gaps: number[] = [];
    for (let i = 1; i < list.length; i++) {
      const mp = { x: (list[i].a.x + list[i].b.x) / 2, y: (list[i].a.y + list[i].b.y) / 2 };
      const mq = { x: (list[i - 1].a.x + list[i - 1].b.x) / 2, y: (list[i - 1].a.y + list[i - 1].b.y) / 2 };
      gaps.push(Math.hypot(mp.x - mq.x, mp.y - mq.y));
    }
    // One column of chips on one side (like the row letters of a seating chart) when the rows have room for it;
    // only rows packed closer than a chip alternate ends
    const alternate = gaps.length > 0 && median(gaps) < chipH + 1.5;
    const ends = list.map(r => {
      // "left" end = the end with the smaller x (smaller y for a vertical row)
      const horizontal = Math.abs(r.b.x - r.a.x) >= Math.abs(r.b.y - r.a.y);
      const lo = horizontal ? (r.a.x <= r.b.x ? r.a : r.b) : r.a.y <= r.b.y ? r.a : r.b;
      const hi = lo === r.a ? r.b : r.a;
      return { horizontal, lo, hi };
    });
    const horizontal = ends.filter(e => e.horizontal).length * 2 >= ends.length;
    // chips of one side line up on the outermost end of that side, so a short row does not step in
    const edge = (side: 'lo' | 'hi') => {
      const vals = ends.map(e => (horizontal ? e[side].x : e[side].y));
      return side === 'lo' ? Math.min(...vals) : Math.max(...vals);
    };
    const loEdge = edge('lo');
    const hiEdge = edge('hi');
    const off = (horizontal ? chipW : chipH) / 2 + 4;
    list.forEach((r, i) => {
      const e = ends[i];
      const useHi = alternate && i % 2 === 1;
      const end = useHi ? e.hi : e.lo;
      if (horizontal) out.set(r.key, { x: useHi ? hiEdge + off : loEdge - off, y: end.y });
      else out.set(r.key, { x: end.x, y: useHi ? hiEdge + off : loEdge - off });
    });
  }
  return out;
}
