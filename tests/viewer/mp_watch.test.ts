/**
 * Namma Space multiplayer: Watch (laptop camera follows the AR phone)
 */

import { describe, it, expect } from 'vitest';
import { THIRD_BACK_M, THIRD_MAX_Y_M, THIRD_UP_M, WatchController, findAutoWatch, watchCamera } from '../../viewer/src/net/watch.js';
import type { Pose5 } from '../../viewer/src/net/protocol.js';

const P: Pose5 = [3, 1.5, 4, 0.7, -0.2];

describe('watchCamera', () => {
  it('first person is exactly the player camera', () => {
    expect(watchCamera(P, 'first', 0)).toEqual({ x: 3, y: 1.5, z: 4, yaw: 0.7, pitch: -0.2 });
  });
  it('third person sits behind and above, and looks at the player', () => {
    const c = watchCamera(P, 'third', 0.7);
    // Behind = opposite the facing direction (forward is (-sin yaw, -cos yaw))
    expect(c.x).toBeCloseTo(3 + Math.sin(0.7) * THIRD_BACK_M, 6);
    expect(c.z).toBeCloseTo(4 + Math.cos(0.7) * THIRD_BACK_M, 6);
    expect(c.y).toBeCloseTo(Math.min(1.5 + THIRD_UP_M, THIRD_MAX_Y_M), 6);
    // Same heading as the player, tilted down at them
    expect(c.yaw).toBeCloseTo(0.7, 6);
    expect(c.pitch).toBeLessThan(0);
  });
  it('third person stays under a low ceiling (eye + 1.3 m would be above a 2.6 m room)', () => {
    const c = watchCamera([0, 1.5, 0, 0, 0], 'third', 0);
    expect(c.y).toBeCloseTo(THIRD_MAX_Y_M, 6);
    expect(c.pitch).toBeLessThan(0);
    // A phone held very high still gets a camera just above it
    expect(watchCamera([0, 2.4, 0, 0, 0], 'third', 0).y).toBeCloseTo(2.6, 6);
  });
  it('third person stays inside the room and still faces the player', () => {
    const c = watchCamera([0, 1.5, 0, 0, 0], 'third', 0, { minX: -5, maxX: 5, minZ: -5, maxZ: 1 });
    expect(c.z).toBe(1); // wanted 2.2, clamped to the wall
    expect(c.yaw).toBeCloseTo(0, 6);
  });
});

describe('WatchController', () => {
  it('follows the peer pose and gives nothing before a pose or when stopped', () => {
    const w = new WatchController();
    expect(w.camera(P, 0.016)).toBeNull();
    w.start('p2');
    expect(w.camera(null, 0.016)).toBeNull();
    const c = w.camera(P, 0.016)!;
    expect(c.yaw).toBeCloseTo(0.7, 6);
    w.toggleMode();
    expect(w.mode).toBe('first');
    expect(w.camera([9, 1.4, 9, 1, 0], 0.016)).toMatchObject({ x: 9, z: 9, yaw: 1 });
    w.stop();
    expect(w.camera(P, 0.016)).toBeNull();
  });
  it('smooths a jumpy heading in third person and takes the shortest way round', () => {
    const w = new WatchController();
    w.start('p2');
    w.camera([0, 1.5, 0, 3.0, 0], 0.016);
    const c = w.camera([0, 1.5, 0, -3.0, 0], 0.016)!; // 6.28 - 6 = 0.28 rad apart through pi
    expect(Math.abs(Math.abs(c.yaw) - Math.PI)).toBeLessThan(0.3);
  });
  it('stops when the watched player leaves, and ignores other leavers', () => {
    const w = new WatchController();
    w.start('p2');
    expect(w.peerLeft('p9')).toBe(false);
    expect(w.watching).toBe('p2');
    expect(w.peerLeft('p2')).toBe(true);
    expect(w.watching).toBeNull();
  });
  it('finds the AR phone by name', () => {
    expect(findAutoWatch([{ id: 'a', name: 'Asha' }, { id: 'b', name: 'AR phone' }])).toBe('b');
    expect(findAutoWatch([{ id: 'a', name: 'Asha' }])).toBeNull();
  });
});
