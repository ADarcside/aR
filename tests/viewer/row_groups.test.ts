/**
 * Namma Space: seat tags are grouped into rows (pure logic); other rooms get no groups
 */

import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { buildRowGroups, parseSeatName, parseRowName, RowGroups, rowChipSpots } from '../../viewer/src/nav/row_groups.js';
import type { PoiSet, POI } from '../../viewer/src/contracts/types.js';

const load = (p: string) => JSON.parse(readFileSync(fileURLToPath(new URL(p, import.meta.url)), 'utf8')) as PoiSet;
const k720 = load('../../sample/test-capture/pois.json');
const hall = load('../fixtures/hall_pois.json');

const mk = (name: string, x: number, z: number, md?: Record<string, unknown>, y = 1): POI => ({
  schema_version: 1,
  poi_id: `p_${name}_${x}_${z}`,
  scene_id: 's',
  name,
  position: { x, y, z },
  ...(md ? { metadata: md } : {}),
});

function synthHall(withMeta: boolean): POI[] {
  const out: POI[] = [];
  'ABCDEFGHI'.split('').forEach((r, ri) => {
    for (let s = 1; s <= 12; s++) {
      out.push(mk(`Row ${r} Seat ${s}`, -3 + (s - 1) * 0.55, ri * 0.95, withMeta ? { kind: 'seat', row: r, seat: s, block: '' } : undefined, 1 + ri * 0.15));
    }
    out.push(mk(`Row ${r}`, 0.1, ri * 0.95, withMeta ? { kind: 'row', row: r } : undefined, 1 + ri * 0.15));
  });
  out.push(mk('Stage', 0, -3), mk('Exit', 5, 5), mk('Left aisle', -5, 3), mk('Back walkway', 0, 10));
  return out;
}

describe('names', () => {
  it('parse seat forms', () => {
    expect(parseSeatName('row h seat 5')).toMatchObject({ row: 'H', seat: 5 });
    expect(parseSeatName('Row H, Seat 5')).toMatchObject({ row: 'H', seat: 5 });
    expect(parseSeatName('Centre Row H Seat 5')).toMatchObject({ row: 'H', seat: 5, pre: 'Centre' });
    expect(parseSeatName('Row 8 Seat 5')).toMatchObject({ row: '8', seat: 5 });
    for (const n of ['Room 4', 'Bunk 1', 'Rowing machine', 'Seat cushion', 'Row H']) expect(parseSeatName(n)).toBeNull();
    expect(parseRowName('Row H')).toMatchObject({ row: 'H' });
    expect(parseRowName('Row H Seat 5')).toBeNull();
    expect(parseRowName('Rowing machine')).toBeNull();
  });
});

describe('buildRowGroups', () => {
  it('makes no groups for K-720', () => {
    expect(buildRowGroups(k720.pois).groups).toHaveLength(0);
  });
  it('makes no groups for Room 3 names', () => {
    const names = ['Door', 'Bunk 1', 'Bunk 2', 'Table 1', 'Tables 4 & 5', 'Desk 1', 'Window', 'Cupboard 1', 'Bookshelf', 'Posters', 'Mark 1A'];
    expect(buildRowGroups(names.map((n, i) => mk(n, i, 0))).groups).toHaveLength(0);
  });
  for (const withMeta of [true, false]) {
    it(`groups a generated hall (metadata ${withMeta})`, () => {
      const pois = synthHall(withMeta);
      const m = buildRowGroups(pois);
      expect(m.groups).toHaveLength(9);
      for (const g of m.groups) {
        expect(g.members).toHaveLength(12);
        expect(g.head?.name).toBe(g.label);
        expect(g.members[0].position.x).toBeLessThan(g.members[11].position.x);
        const [a, b] = g.ends;
        const d0 = Math.abs(a.x - g.members[0].position.x);
        const d1 = Math.abs(b.x - g.members[11].position.x);
        for (const d of [d0, d1]) {
          expect(d).toBeGreaterThanOrEqual(0.25 - 1e-6);
          expect(d).toBeLessThanOrEqual(0.5 + 1e-6);
        }
      }
      expect(m.groups.map(g => g.short).join('')).toBe('ABCDEFGHI');
      expect(m.roleOf(pois.find(p => p.name === 'Stage')!.poi_id)).toBeUndefined();
    });
  }
  it('groups the real hall: 9 rows, 102 seats, heads', () => {
    const m = buildRowGroups(hall.pois);
    expect(m.groups).toHaveLength(9);
    expect(m.groups.map(g => g.members.length)).toEqual([12, 12, 12, 12, 12, 12, 12, 9, 9]);
    expect(m.groups.every(g => g.head)).toBe(true);
    expect(m.roleOf(hall.pois.find(p => p.name === 'Row F Seat 7')!.poi_id)?.group.short).toBe('F');
  });
  it('real hall names only (metadata removed) give the same groups', () => {
    const stripped = hall.pois.map(p => ({ ...p, metadata: undefined }));
    expect(buildRowGroups(stripped).groups.map(g => g.members.length)).toEqual(buildRowGroups(hall.pois).groups.map(g => g.members.length));
  });
  it('skips rows with two seats and splits across an aisle', () => {
    expect(buildRowGroups([mk('Row A Seat 1', 0, 0), mk('Row A Seat 2', 0.5, 0)]).groups).toHaveLength(0);
    const seats = [1, 2, 3, 4, 5].map(s => mk(`Row A Seat ${s}`, s * 0.5, 0)).concat([6, 7, 8, 9, 10].map(s => mk(`Row A Seat ${s}`, s * 0.5 + 2, 0)));
    const g = buildRowGroups(seats).groups;
    expect(g).toHaveLength(2);
    expect(g[0].members).toHaveLength(5);
  });
  it('joins hand corner tags only on the row line', () => {
    const seats = [2, 3, 4, 5].map(s => mk(`Row A Seat ${s}`, s * 0.55, 0));
    const on = mk('A1', 0.55, 0.1);
    const off = mk('A1', 0.55, 3);
    expect(buildRowGroups([...seats, on]).roleOf(on.poi_id)?.role).toBe('member');
    expect(buildRowGroups([...seats, off]).roleOf(off.poi_id)).toBeUndefined();
  });
});

describe('RowGroups state', () => {
  const pois = synthHall(true);
  const rg = new RowGroups();
  const m = rg.model(pois);
  const seat = pois.find(p => p.name === 'Row C Seat 3')!;
  it('opens by seat or row tag, ignores others, toggles, one at a time', () => {
    rg.expandFor(pois.find(p => p.name === 'Stage')!.poi_id);
    rg.expandFor(null);
    expect(rg.expanded).toBeNull();
    rg.expandFor(seat.poi_id);
    expect(rg.expanded).toBe(m.groups[2].key);
    rg.expandFor(pois.find(p => p.name === 'Stage')!.poi_id);
    expect(rg.expanded).toBe(m.groups[2].key);
    rg.toggle(m.groups[2].key);
    expect(rg.expanded).toBeNull();
    rg.toggle(m.groups[0].key);
    rg.toggle(m.groups[1].key);
    expect(rg.expanded).toBe(m.groups[1].key);
  });
  it('caches the model by array identity and drops a stale open row', () => {
    expect(rg.model(pois)).toBe(m);
    rg.model(pois.filter(p => !p.name.startsWith('Row B')));
    expect(rg.expanded).toBeNull();
  });
});

describe('rowChipSpots', () => {
  // Row lines as the minimap would draw them: hall 6.2 m wide, 9 rows 0.95 m apart, map side px
  for (const side of [140, 180, 220, 360]) {
    it(`chips do not overlap at ${side}px`, () => {
      const scale = (side - 30) / 8.6; // px per metre, hall depth 8.6 m is the longer side
      const rows = 'ABCDEFGHI'.split('').map((r, i) => ({
        key: r,
        cluster: '|',
        rank: i,
        a: { x: 10 + 0, y: 12 + i * 0.95 * scale },
        b: { x: 10 + 6.2 * scale, y: 12 + i * 0.95 * scale },
      }));
      const chipH = side >= 220 ? 12 : 11;
      const spots = rowChipSpots(rows, chipH);
      const arr = [...spots.values()];
      expect(arr).toHaveLength(9);
      for (let i = 0; i < arr.length; i++)
        for (let j = i + 1; j < arr.length; j++) {
          const sepY = Math.abs(arr[i].y - arr[j].y);
          const sepX = Math.abs(arr[i].x - arr[j].x);
          expect(sepY >= chipH + 1.5 || sepX >= chipH + 4).toBe(true);
        }
    });
  }
});

describe('rebuild fixes', () => {
  it('rows H and I of the real hall join the block of rows A-G (block name "Row H" is a seat-grid quirk)', () => {
    const m = buildRowGroups(hall.pois);
    const clusters = new Set(m.groups.map(g => g.cluster));
    expect(m.groups.map(g => g.short).sort().join('')).toBe('ABCDEFGHI');
    expect(clusters.size).toBe(1);
  });

  it('blocks across an aisle stay separate clusters', () => {
    const pois: POI[] = [];
    for (const [blk, x0] of [['Left', -6], ['Right', 2]] as const)
      for (const r of 'ABC')
        for (let s = 1; s <= 6; s++) pois.push(mk(`${blk} Row ${r} Seat ${s}`, x0 + s * 0.5, 'ABC'.indexOf(r) * 0.9));
    const m = buildRowGroups(pois);
    expect(m.groups).toHaveLength(6);
    expect(new Set(m.groups.map(g => g.cluster)).size).toBe(2);
  });

  it('a seat typed by hand joins the grid row with the same letter, in its place along the row', () => {
    const pois = synthHall(true);
    pois.push(mk('Row H Seat 13', -3 + 12 * 0.55, 7 * 0.95)); // past seat 12, no metadata
    pois.push(mk('H0', -3 - 0.55, 7 * 0.95)); // hand corner tag before seat 1
    const m = buildRowGroups(pois);
    const h = m.groups.find(g => g.short === 'H')!;
    expect(h.members).toHaveLength(14);
    expect(h.memberShort.get(h.members[0].poi_id)).toBe('H0');
    expect(h.memberShort.get(h.members[13].poi_id)).toBe('H13');
  });

  it('minimap chips stand in one aligned column when rows have room', () => {
    const rows = 'ABCDEFGHI'.split('').map((r, i) => ({
      key: r,
      cluster: '|',
      rank: i,
      a: { x: 20 + (i >= 7 ? 15 : 0), y: 12 + i * 13.7 },
      b: { x: 180 - (i >= 7 ? 15 : 0), y: 12 + i * 13.7 },
    }));
    const spots = [...rowChipSpots(rows, 11, 13).values()];
    expect(new Set(spots.map(s => s.x)).size).toBe(1);
    expect(spots[0].x).toBeLessThan(20);
  });
});
