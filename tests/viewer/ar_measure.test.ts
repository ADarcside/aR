/**
 * Namma Space AR: measure mode (error in cm at the tape crosses)
 */

import { describe, it, expect } from 'vitest';
import { solveAlignment, sceneToAr } from '../../viewer/src/ar/align.js';
import { CSV_HEADER, MEASURE_GATE_M, MeasureLog, marksFromPois, measureText, nearestMark } from '../../viewer/src/ar/measure.js';
import type { POI } from '../../viewer/src/contracts/types.js';

const poi = (name: string, x: number, z: number): POI =>
  ({ schema_version: 1, poi_id: name, scene_id: 's', name, category: 'other', position: { x, y: 0, z } }) as POI;

const POIS = [poi('Mark 1A', 0, 0), poi('Mark 1B', 4, 0), poi('Mark 2A', 12, 0), poi('Mark 2B', 16, 0), poi('Meeting Room', 3, 3), poi('Mark 3A', 20, 0)];
const MARKS = marksFromPois(POIS);
const al = solveAlignment({ x: 0, z: 0 }, { x: 4, z: 0 }, { x: 5, y: 0, z: 5 }, { x: 5, y: 0, z: 9 });

describe('marks list', () => {
  it('takes complete pairs only, as 1A 1B 2A 2B', () => {
    expect(MARKS.map(m => m.label)).toEqual(['1A', '1B', '2A', '2B']);
  });
});

describe('nearestMark', () => {
  it('picks the nearest cross', () => {
    expect(nearestMark(MARKS, { x: 11.5, z: 0.2 })?.mark.label).toBe('2A');
    expect(nearestMark(MARKS, { x: 4.1, z: 0 })?.mark.label).toBe('1B');
  });
  it('ignores aims farther than the gate', () => {
    expect(nearestMark(MARKS, { x: 8, z: 0 })).toBeNull();
    expect(nearestMark(MARKS, { x: 4 + MEASURE_GATE_M - 0.01, z: 0 })?.mark.label).toBe('1B');
    expect(nearestMark(MARKS, { x: 4 + MEASURE_GATE_M + 0.01, z: 0 })).toBeNull();
  });
});

describe('MeasureLog', () => {
  it('error is the floor distance between the aimed spot and the cross, with a known alignment', () => {
    const log = new MeasureLog();
    // Aim 14 cm east of Mark 2B in the scene
    const ar = sceneToAr(al, { x: 16.14, y: 0, z: 0 });
    const r = log.measure(ar, al, MARKS, { x: 0, z: 0 }, 'steady', 5000);
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(r.row.mark).toBe('2B');
    expect(r.row.errorCm).toBe(14);
    expect(r.row.distanceFromStartM).toBe(16);
    expect(r.row.timeS).toBe(0);
    expect(measureText(r.row)).toBe('Off by 14 cm from Mark 2B, 16.0 m from the start');
  });

  it('no mark within the gate gives no row', () => {
    const log = new MeasureLog();
    const ar = sceneToAr(al, { x: 8, y: 0, z: 0 });
    expect(log.measure(ar, al, MARKS, null, 'steady', 0)).toEqual({ ok: false, reason: 'no-mark' });
    expect(log.rows).toHaveLength(0);
  });

  it('a scaled scan counts real (AR) metres', () => {
    const scaled = solveAlignment({ x: 0, z: 0 }, { x: 4, z: 0 }, { x: 0, y: 0, z: 0 }, { x: 4.2, y: 0, z: 0 }, undefined, 1.05);
    const ar = sceneToAr(scaled, { x: 0.1, y: 0, z: 0 });
    const r = new MeasureLog().measure(ar, scaled, MARKS, null, 'raw', 0);
    expect(r.ok && r.row.errorCm).toBe(11); // 0.1 scene units x 1.05 = 10.5 cm
    expect(r.ok && r.row.alignMode).toBe('raw');
    expect(r.ok && r.row.scale).toBe(1.05);
  });

  it('CSV has the agreed columns and one line per result', () => {
    const log = new MeasureLog();
    log.measure(sceneToAr(al, { x: 0.05, y: 0, z: 0 }), al, MARKS, { x: 0, z: 0 }, 'steady', 1000);
    log.measure(sceneToAr(al, { x: 4, y: 0, z: 0.12 }), al, MARKS, { x: 0, z: 0 }, 'steady', 31000);
    const lines = log.csv().trim().split('\n');
    expect(lines[0]).toBe(CSV_HEADER);
    expect(CSV_HEADER).toBe('time_s,mark,error_cm,distance_from_start_m,align_mode,scale');
    expect(lines).toHaveLength(3);
    expect(lines[1]).toBe('0,1A,5,0,steady,1');
    expect(lines[2]).toBe('30,1B,12,4,steady,1');
    log.clear();
    expect(log.rows).toHaveLength(0);
  });
});
