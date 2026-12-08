/**
 * Namma Space AR: steady alignment, nearest mark pair, scale fit
 */

import { describe, it, expect } from 'vitest';
import {
  AlignmentSmoother,
  DEADBAND_M,
  checkTaps,
  sceneToAr,
  solveAlignment,
  arToScene,
  type Alignment,
} from '../../viewer/src/ar/align.js';
import { nearestPair, type MarkPair } from '../../viewer/src/ar/marks.js';

const A = { x: 0, z: 0 };
const B = { x: 4, z: 0 };
const REFS = [A, B];

/** Taps for marks A, B when the room sits shifted by (dx, dz) in AR space, optionally wobbled */
function solve(dx = 0, dz = 0, wob = 0): Alignment {
  return solveAlignment(A, B, { x: dx, y: 0, z: dz }, { x: dx + 4, y: 0, z: dz + wob });
}

function run(sm: AlignmentSmoother, raws: Alignment[], stepMs = 16): Alignment {
  let t = 0;
  let out = sm.current;
  for (const r of raws) {
    t += stepMs;
    out = sm.update(t, r, REFS);
  }
  return out;
}

describe('steady alignment (dead band, easing, glitch rejection)', () => {
  it('starts on the raw alignment', () => {
    const sm = new AlignmentSmoother();
    const out = sm.update(0, solve(1, 2), REFS);
    expect(out.t.x).toBeCloseTo(solve(1, 2).t.x);
    expect(out.theta).toBeCloseTo(solve(1, 2).theta);
  });

  it('ignores small anchor wobble (dead band)', () => {
    const sm = new AlignmentSmoother();
    sm.update(0, solve(), REFS);
    // B end wobbles 1 cm sideways: turn of 0.14 deg, shift of 0.5 cm at the marks
    const out = run(sm, Array.from({ length: 60 }, (_, i) => solve(0, 0, i % 2 ? 0.01 : -0.01)));
    expect(out.theta).toBeCloseTo(0, 6);
    expect(out.t.x).toBeCloseTo(0, 6);
    expect(out.t.z).toBeCloseTo(0, 6);
  });

  it('follows a real move, eased rather than snapped, and arrives', () => {
    const sm = new AlignmentSmoother();
    sm.update(0, solve(), REFS);
    const first = sm.update(16, solve(0.1, 0), REFS);
    expect(first.t.x).toBeGreaterThan(0);
    expect(first.t.x).toBeLessThan(0.05); // one frame covers only a small part
    const end = run(sm, Array.from({ length: 80 }, () => solve(0.1, 0)));
    expect(end.t.x).toBeCloseTo(0.1, 2);
    expect(DEADBAND_M).toBeLessThan(0.1);
  });

  it('drops a one-frame jump but accepts one seen twice', () => {
    const sm = new AlignmentSmoother();
    sm.update(0, solve(), REFS);
    const raws = [solve(), solve(1.5, 0), solve(), solve(), solve()];
    const out = run(sm, raws);
    expect(out.t.x).toBeCloseTo(0, 6);
    const real = run(sm, Array.from({ length: 120 }, () => solve(1.5, 0)));
    expect(real.t.x).toBeCloseTo(1.5, 1);
  });

  it('reset shows the next raw alignment at once', () => {
    const sm = new AlignmentSmoother();
    sm.update(0, solve(), REFS);
    sm.reset();
    expect(sm.update(16, solve(2, 0), REFS).t.x).toBeCloseTo(2);
  });

  it('eases the turn the short way round', () => {
    const sm = new AlignmentSmoother();
    const a1 = solveAlignment(A, B, { x: 0, y: 0, z: 0 }, { x: 4 * Math.cos(3.1), y: 0, z: -4 * Math.sin(3.1) });
    sm.update(0, a1, REFS);
    const a2 = solveAlignment(A, B, { x: 0, y: 0, z: 0 }, { x: 4 * Math.cos(-3.1), y: 0, z: -4 * Math.sin(-3.1) });
    const out = sm.update(16, a2, REFS);
    // about 0.18 rad apart through pi; must not sweep through 0
    expect(Math.abs(out.theta)).toBeGreaterThan(2.9);
  });
});

describe('nearest mark pair', () => {
  const pair = (n: number, x: number): MarkPair => ({
    n,
    labelA: `${n}A`,
    labelB: `${n}B`,
    a: { x, z: 0 },
    b: { x: x + 4, z: 0 },
    distanceM: 4,
  });
  const pairs = [pair(1, 0), pair(2, 20), pair(3, 40)];

  it('picks the pair whose middle is nearest', () => {
    expect(nearestPair(pairs, { x: 23, z: 3 })?.n).toBe(2);
    expect(nearestPair(pairs, { x: 100, z: 0 })?.n).toBe(3);
    expect(nearestPair(pairs, { x: -5, z: 0 })?.n).toBe(1);
  });

  it('falls back: one pair, no position, no pairs', () => {
    expect(nearestPair([pairs[1]], { x: 0, z: 0 })?.n).toBe(2);
    expect(nearestPair(pairs, null, pairs[2])?.n).toBe(3);
    expect(nearestPair(pairs, null)?.n).toBe(1);
    expect(nearestPair([], { x: 0, z: 0 })).toBeNull();
  });
});

describe('scale fit (?fitscale=1)', () => {
  const tapsAt = (d: number) => [{ x: 0, y: 0, z: 0 }, { x: d, y: 0, z: 0 }] as const;

  it('is off by default: a 5% gap fails', () => {
    const [a, b] = tapsAt(4.2);
    expect(checkTaps(A, B, a, b).ok).toBe(false);
  });

  it('fits 3-10% and still fails above 10%; within tolerance needs no scale', () => {
    const [a, b] = tapsAt(4.2);
    const c = checkTaps(A, B, a, b, true);
    expect(c.ok).toBe(true);
    expect(c.ok && c.scale).toBeCloseTo(1.05);
    const [a2, b2] = tapsAt(4.5);
    expect(checkTaps(A, B, a2, b2, true).ok).toBe(false);
    const [a3, b3] = tapsAt(4.1);
    const c3 = checkTaps(A, B, a3, b3, true);
    expect(c3.ok && c3.scale).toBeUndefined();
  });

  it('a scaled solve puts both marks on the taps and round-trips', () => {
    const al = solveAlignment(A, B, { x: 1, y: 0, z: 1 }, { x: 5.2, y: 0, z: 1 }, undefined, 1.05);
    const pa = sceneToAr(al, { x: 0, y: 0, z: 0 });
    const pb = sceneToAr(al, { x: 4, y: 0, z: 0 });
    expect(pa.x).toBeCloseTo(1);
    expect(pb.x).toBeCloseTo(5.2);
    const back = arToScene(al, pb);
    expect(back.x).toBeCloseTo(4);
    expect(back.z).toBeCloseTo(0);
  });
});
