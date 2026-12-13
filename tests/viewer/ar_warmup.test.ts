import { describe, expect, it } from 'vitest';
import { FloorHeight, SettleMeter, WarmUp, progressBar } from '../../viewer/src/ar/warmup.js';

describe('WarmUp', () => {
  it('needs time, hits, movement and steady tracking', () => {
    const w = new WarmUp();
    let t = 0;
    for (; t < 2500; t += 16) w.update(t, true, true, { x: (t / 2500) * 2, y: 1, z: 0 });
    expect(w.ready()).toBe(false); // under 3 s
    for (; t < 3200; t += 16) w.update(t, true, true, { x: 2, y: 1, z: 0 });
    expect(w.ready()).toBe(true);
  });
  it('stays not ready without movement or without hits', () => {
    const a = new WarmUp();
    const b = new WarmUp();
    for (let t = 0; t < 5000; t += 16) {
      a.update(t, true, true, { x: 0, y: 1, z: 0 });
      b.update(t, true, false, { x: t / 1000, y: 1, z: 0 });
    }
    expect(a.ready()).toBe(false);
    expect(b.ready()).toBe(false);
  });
  it('a tracking drop restarts the steady count', () => {
    const w = new WarmUp();
    for (let t = 0; t < 4000; t += 16) w.update(t, t < 3900 || t > 3950, true, { x: t / 1000, y: 1, z: 0 });
    expect(w.ready()).toBe(false);
  });
  it('progress bar', () => {
    expect(progressBar(0.5)).toBe('▰▰▰▰▱▱▱▱ 50%');
  });
});

describe('FloorHeight', () => {
  it('agrees when steady, not when jumping, snaps to median', () => {
    const f = new FloorHeight();
    for (let i = 0; i < 30; i++) f.push(-1.3 + (i % 2) * 0.01);
    expect(f.agrees()).toBe(true);
    expect(f.median()).toBeCloseTo(-1.3, 1);
    for (let i = 0; i < 15; i++) f.push(-1.3 + (i % 2) * 0.08);
    expect(f.agrees()).toBe(false);
  });
  it('last hit far from the median fails', () => {
    const f = new FloorHeight();
    for (let i = 0; i < 100; i++) f.push(-1.3);
    for (let i = 0; i < 15; i++) f.push(-1.2);
    expect(f.agrees()).toBe(false);
  });
  it('no median early', () => {
    const f = new FloorHeight();
    f.push(0);
    expect(f.median()).toBeNull();
    expect(f.agrees()).toBe(false);
  });
});

describe('SettleMeter', () => {
  it('reports movement over 2 s', () => {
    const m = new SettleMeter();
    let r: number | null = null;
    for (let t = 0; t <= 2500; t += 250) r = m.push(t, [t / 2500 * 0.1, 0, 1, 1]);
    expect(r).not.toBeNull();
    expect(r!).toBeGreaterThan(5);
    const s = new SettleMeter();
    for (let t = 0; t <= 2500; t += 250) r = s.push(t, [0, 0, 1, 1]);
    expect(r).toBe(0);
  });
});
