/**
 * Namma Space AR: measure mode (?measure=1 or ?debug=1). Pure maths and the result list.
 *
 * Aim the ring at a tape cross, hold steady, tap: the error is how far the phone's floor point
 * (turned into scene metres by the alignment in force) is from the nearest tagged cross. The list
 * of results is the accuracy table for the pitch, copied out as CSV.
 */

import { arToScene, type Alignment, type FloorPoint, type Vec3 } from './align.js';
import type { POI } from '../contracts/types.js';
import { findMarkPairs, type MarkPair } from './marks.js';

/** A cross farther than this from the aimed spot is ignored ("aim at a cross") */
export const MEASURE_GATE_M = 1.5;

export interface MeasureMark {
  /** Label like "2B" */
  label: string;
  x: number;
  z: number;
}

/** Every paired mark as a flat list (Mark 1A, 1B, 2A ...) */
export function marksFromPairs(pairs: MarkPair[]): MeasureMark[] {
  const out: MeasureMark[] = [];
  for (const p of pairs) {
    out.push({ label: p.labelA, x: p.a.x, z: p.a.z }, { label: p.labelB, x: p.b.x, z: p.b.z });
  }
  return out;
}

/** The marks of the tag set (only complete pairs count) */
export function marksFromPois(pois: POI[]): MeasureMark[] {
  return marksFromPairs(findMarkPairs(pois).pairs);
}

/** The mark nearest the scene point, or null when none is within the gate */
export function nearestMark(marks: readonly MeasureMark[], at: FloorPoint, gateM = MEASURE_GATE_M): { mark: MeasureMark; distM: number } | null {
  let best: MeasureMark | null = null;
  let bestD = Infinity;
  for (const m of marks) {
    const d = Math.hypot(m.x - at.x, m.z - at.z);
    if (d < bestD) {
      bestD = d;
      best = m;
    }
  }
  return best && bestD <= gateM ? { mark: best, distM: bestD } : null;
}

export interface MeasureRow {
  /** Seconds since the first measure of the session */
  timeS: number;
  mark: string;
  errorCm: number;
  /** Scene distance from the start mark (first mark of the first pair) to this mark (m) */
  distanceFromStartM: number;
  alignMode: 'raw' | 'steady';
  scale: number;
}

export type MeasureResult = { ok: true; row: MeasureRow } | { ok: false; reason: 'no-mark' };

export class MeasureLog {
  readonly rows: MeasureRow[] = [];
  private _t0: number | null = null;

  /**
   * One measurement. `floorAr` is the steady floor point (AR space); `alignment` the one in force.
   * `start` is the scene position the distances are counted from.
   */
  measure(
    floorAr: Vec3,
    alignment: Alignment,
    marks: readonly MeasureMark[],
    start: FloorPoint | null,
    alignMode: 'raw' | 'steady',
    nowMs: number
  ): MeasureResult {
    const at = arToScene(alignment, floorAr);
    const hit = nearestMark(marks, at);
    if (!hit) return { ok: false, reason: 'no-mark' };
    this._t0 ??= nowMs;
    const s = start ?? { x: hit.mark.x, z: hit.mark.z };
    // The error is on the floor plane, in scene metres; a scaled scan (?fitscale=1) counts scaled metres
    const row: MeasureRow = {
      timeS: Math.round((nowMs - this._t0) / 100) / 10,
      mark: hit.mark.label,
      errorCm: Math.round(hit.distM * (alignment.scale ?? 1) * 100),
      distanceFromStartM: Math.round(Math.hypot(hit.mark.x - s.x, hit.mark.z - s.z) * 10) / 10,
      alignMode,
      scale: Math.round((alignment.scale ?? 1) * 1000) / 1000,
    };
    this.rows.push(row);
    return { ok: true, row };
  }

  clear(): void {
    this.rows.length = 0;
    this._t0 = null;
  }

  csv(): string {
    return measureCsv(this.rows);
  }
}

export const CSV_HEADER = 'time_s,mark,error_cm,distance_from_start_m,align_mode,scale';

export function measureCsv(rows: readonly MeasureRow[]): string {
  const lines = [CSV_HEADER];
  for (const r of rows) lines.push([r.timeS, r.mark, r.errorCm, r.distanceFromStartM, r.alignMode, r.scale].join(','));
  return lines.join('\n') + '\n';
}

/** "Off by 14 cm from Mark 2B, 11.8 m from the start" */
export function measureText(row: MeasureRow): string {
  return `Off by ${row.errorCm} cm from Mark ${row.mark}, ${row.distanceFromStartM.toFixed(1)} m from the start`;
}
