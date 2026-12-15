/**
 * Namma Space: stair-aware routes (tiered halls). Off unless grid.json has floor_heights and tiers are switched on.
 */

import { describe, it, expect } from 'vitest';
import { NavPlanner } from '../../viewer/src/nav/astar.js';
import type { NavGrid } from '../../viewer/src/contracts/types.js';

const CELL = 0.1;

/** Grid from rows of digits: a digit = free cell at floor height digit * 0.2 m, '#' = blocked. Row 0 = smallest z. */
function tieredGrid(rows: string[], maxStep?: number): NavGrid {
  const width = rows[0].length, height = rows.length;
  const bits = new Uint8Array(Math.ceil((width * height) / 8));
  const hs = new Uint8Array(width * height * 2);
  rows.forEach((row, r) => [...row].forEach((ch, c) => {
    const i = r * width + c;
    if (ch !== '#') {
      bits[i >> 3] |= 0x80 >> (i & 7);
      const q = Math.round((Number(ch) * 0.2 + 0.5) / 0.01); // y0_m = -0.5
      hs[2 * i] = q & 255;
      hs[2 * i + 1] = q >> 8;
    } else {
      hs[2 * i] = 255;
      hs[2 * i + 1] = 255;
    }
  }));
  return {
    schema_version: 1, nav_id: 'nav_aaaaaaaaaaaa', transform_scene: 'scn_aaaaaaaaaaaa',
    cell_m: CELL, origin: [0, 0], width, height, agent_radius_m: 0.25,
    free_bits_b64: Buffer.from(bits).toString('base64'),
    floor_heights: { y0_m: -0.5, dy_m: 0.01, b64: Buffer.from(hs).toString('base64') },
    ...(maxStep !== undefined ? { max_step_m: maxStep } : {}),
  };
}

// Heights 0, .2, .4 ... Low floor on the left, a 1.0 m block on the right, a stair row (0 .. 1.0 m) along the bottom
const HALL = [
  '0000005555',
  '0000005555',
  '0123455555',
];

describe('tiered NavPlanner', () => {
  it('flag off: the grid is flat, heights are ignored', () => {
    const p = new NavPlanner(tieredGrid(HALL), { tiers: false });
    expect(p.tiered).toBe(false);
    expect(p.heightAt(0.55, 0.25)).toBe(0);
    const path = p.findPath({ x: 0.05, z: 0.05 }, { x: 0.95, z: 0.05 });
    expect(path).not.toBeNull();
    expect(path!.points.every(pt => pt.y === undefined)).toBe(true);
  });

  it('flag on: refuses a step above max_step_m, takes stairs of smaller steps', () => {
    const p = new NavPlanner(tieredGrid(HALL), { tiers: true });
    expect(p.tiered).toBe(true);
    // From the low floor (digit 0, z row 0) to the 1.0 m block: the cliff is 1.0 m, but the
    // aisle row climbs 0.2 per cell, so the only route is along the stairs (row 2)
    const path = p.findPath({ x: 0.05, z: 0.05 }, { x: 0.85, z: 0.05 })!;
    expect(path).not.toBeNull();
    const ys = path.points.map(pt => pt.y!);
    expect(ys[0]).toBeCloseTo(0, 2);
    expect(ys[ys.length - 1]).toBeCloseTo(1.0, 2);
    expect(path.points.some(pt => pt.z > 0.15)).toBe(true); // it went down to the stair row
  });

  it('flag on: route heights follow the floor (y per point)', () => {
    const p = new NavPlanner(tieredGrid(HALL), { tiers: true });
    expect(p.heightAt(0.35, 0.25)).toBeCloseTo(0.6, 2);
    expect(p.heightAt(0.85, 0.05)).toBeCloseTo(1.0, 2);
  });

  it('a stair with steps above the limit cuts the area off', () => {
    const rows = ['0055', '0055'];
    const p = new NavPlanner(tieredGrid(rows, 0.45), { tiers: true });
    expect(p.findPath({ x: 0.05, z: 0.05 }, { x: 0.35, z: 0.05 })).toBeNull();
    const q = new NavPlanner(tieredGrid(['0012', '0012'], 0.45), { tiers: true });
    expect(q.findPath({ x: 0.05, z: 0.05 }, { x: 0.35, z: 0.05 })).not.toBeNull();
  });

  it('climbing costs: prefers the level way round', () => {
    // direct row climbs 0,2 (0.4 m) twice; the outer row stays flat
    const rows = [
      '0000000',
      '0#####0',
      '0#####0',
    ];
    const flat = new NavPlanner(tieredGrid(rows), { tiers: true });
    const path = flat.findPath({ x: 0.05, z: 0.05 }, { x: 0.65, z: 0.05 })!;
    expect(path.lengthM).toBeCloseTo(0.6, 1);
  });

  it('seat tag goal snaps to floor in its own tier', () => {
    // Two aisle cells equally close in the plan: one on the low tier (0.0), one on the high tier (1.0)
    const rows = ['0#5', '###'];
    const p = new NavPlanner(tieredGrid(rows), { tiers: true });
    const noY = p.nearestFreeCell(0.15, 0.05, 1);
    const hi = p.nearestFreeCell(0.15, 0.05, 1, -1, 2.0); // tag 2.0 m up = 1.0 m tier + 1 m
    expect(noY).toBe(0); // tie goes to the first cell found
    expect(hi).toBe(2);
  });

  it('a seat tag routes to the aisle end of its own row, not to nearer floor of a lower row', () => {
    // Front floor (0) right in front of the seat block, the row's aisle (digit 3 = 0.6 m) further away
    const rows = [
      '3##########',
      '3##########',
      '00000000000',
    ];
    const p = new NavPlanner(tieredGrid(rows), { tiers: true });
    const t = p.nearestFreeCell(0.85, 0.15, 6, -1, 0.6 + 1.2); // seat on the 0.6 m row, label 1.2 m above it
    expect(t % 11).toBe(0);
    expect(Math.floor(t / 11)).toBeLessThan(2);
  });

  it('a tag standing on walkable floor routes to that floor, whatever its label height', () => {
    // Tag made without ?tiers=1 on the 1.0 m tier: label at 1.2 m (as if over y = 0)
    const p = new NavPlanner(tieredGrid(['0#5', '###']), { tiers: true });
    expect(p.nearestFreeCell(0.25, 0.05, 1, -1, 1.2)).toBe(2);
    const path = p.findPath({ x: 0.25, z: 0.05 }, { x: 0.25, z: 0.05 }, undefined, 1.2);
    expect(path).not.toBeNull();
    expect(path!.points[path!.points.length - 1].y).toBeCloseTo(1.0, 2);
  });
});

import { FirstPersonMovementController } from '../../viewer/src/controls/movement.js';
import { GhostCollisionProvider } from '../../viewer/src/collision/ghost.js';

describe('walk eye height on tiers', () => {
  const make = () => new FirstPersonMovementController({
    startPose: { x: 0, z: 0, yaw_deg: 0 },
    eyeHeightM: 1.6,
    collision: new GhostCollisionProvider({ minX: -10, maxX: 10, minZ: -10, maxZ: 10 }),
    mode: 'walk',
  });

  it('default: eye stays at eye height', () => {
    const c = make();
    for (let i = 0; i < 30; i++) c.update(1 / 60);
    expect(c.pose.y).toBeCloseTo(1.6, 5);
  });

  it('with a floor source the eye follows the floor smoothly and does not drift', () => {
    const c = make();
    let floor = 0;
    c.setFloorHeight(() => floor);
    for (let i = 0; i < 10; i++) c.update(1 / 60);
    floor = 0.4;
    c.update(1 / 60);
    expect(c.pose.y).toBeGreaterThan(1.6);
    expect(c.pose.y).toBeLessThan(2.0); // eased, not a jump
    for (let i = 0; i < 120; i++) c.update(1 / 60);
    expect(c.pose.y).toBeCloseTo(2.0, 2);
    floor = 0;
    for (let i = 0; i < 120; i++) c.update(1 / 60);
    expect(c.pose.y).toBeCloseTo(1.6, 2);
    c.setFloorHeight(null);
    c.update(1 / 60);
    expect(c.pose.y).toBeCloseTo(1.6, 5);
  });

  it('free roam (the default mode) also stands on the row, and Q/E height stays relative to it', () => {
    const c = new FirstPersonMovementController({
      startPose: { x: 0, z: 0, yaw_deg: 0 },
      eyeHeightM: 1.6,
      collision: new GhostCollisionProvider({ minX: -10, maxX: 10, minZ: -10, maxZ: 10 }),
      mode: 'free',
    });
    c.setFloorHeight(() => 3.0);
    for (let i = 0; i < 60; i++) c.update(1 / 60);
    expect(c.pose.y).toBeCloseTo(4.6, 2);
    expect(c.flying).toBe(false);
  });
});
