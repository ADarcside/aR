import { describe, expect, it } from 'vitest';
import { AGREE_GIVE_UP_MS, FloorHeight, SettleMeter, WARM_MAX_MS, WarmUp, progressBar } from '../../viewer/src/ar/warmup.js';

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
  it('a person standing still who sweeps the ring 1 m across the floor gets through', () => {
    const w = new WarmUp();
    for (let t = 0; t < 3500; t += 16) w.update(t, true, true, { x: 0.05, y: 1.4, z: 0 }, { x: Math.sin(t / 500) * 0.8, y: 0, z: -1 });
    expect(w.ready()).toBe(true);
  });
  it('never blocks longer than WARM_MAX_MS with steady tracking (still phone, no sweep)', () => {
    const w = new WarmUp();
    let t = 0;
    for (; t < WARM_MAX_MS - 100; t += 16) w.update(t, true, true, { x: 0, y: 1, z: 0 }, { x: 0, y: 0, z: -1 });
    expect(w.ready()).toBe(false);
    for (; t < WARM_MAX_MS + 100; t += 16) w.update(t, true, true, { x: 0, y: 1, z: 0 }, { x: 0, y: 0, z: -1 });
    expect(w.ready()).toBe(true);
    expect(w.progress(t)).toBe(1);
  });
  it('the time escape still needs tracking', () => {
    const w = new WarmUp();
    for (let t = 0; t < WARM_MAX_MS * 2; t += 16) w.update(t, false, false, null, null);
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

describe('FloorHeight.tapY', () => {
  it('median when agreeing, null when the ring is not still', () => {
    const f = new FloorHeight();
    for (let i = 0; i < 30; i++) f.push(-1.3);
    expect(f.tapY(0, -1.31)).toBeCloseTo(-1.3, 5);
    expect(f.tapY(0, null)).toBeNull();
  });
  it('two floor patches flickering under a still ring: own height after the give-up time, not stuck', () => {
    const f = new FloorHeight();
    let t = 0;
    let y: number | null = null;
    for (; t < AGREE_GIVE_UP_MS - 100; t += 16) {
      f.push(-1.3 + ((t / 16) % 2) * 0.05);
      y = f.tapY(t, -1.275);
    }
    expect(y).toBeNull();
    for (; t < AGREE_GIVE_UP_MS + 100; t += 16) {
      f.push(-1.3 + ((t / 16) % 2) * 0.05);
      y = f.tapY(t, -1.275);
    }
    expect(y).toBe(-1.275);
    // Moving the ring off restarts the wait
    expect(f.tapY(t, null)).toBeNull();
    expect(f.tapY(t + 16, -1.275)).toBeNull();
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

describe('FloorHeight median window', () => {
  it('follows the floor when the map moves it', () => {
    const f = new FloorHeight();
    for (let i = 0; i < 200; i++) f.push(-1.3);
    for (let i = 0; i < 70; i++) f.push(-1.34);
    expect(f.median()).toBeCloseTo(-1.34, 5);
  });
});
