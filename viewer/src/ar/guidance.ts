/**
 * Namma Space AR: route guidance (AR build spec, "Guidance algorithm"). Pure maths, no WebXR or
 * drawing, so it is unit tested.
 *
 * Coordinates are scene floor metres (x, z), +Y up, right-handed like three.js: a walker facing
 * -Z has +X on their right. For a heading d, "right" is (-d.z, d.x), so a turn from leg d1 to leg
 * d2 is to the right when the signed angle atan2(d1.x * d2.z - d1.z * d2.x, d1 . d2) is positive.
 */

import type { Point2 } from '../nav/astar.js';

/** Turns smaller than this are "go straight", and are not corners (degrees) */
export const CORNER_MIN_DEG = 30;
/** Leaving the route by more than this triggers a new route (m) */
export const OFF_ROUTE_M = 0.8;
/** Route upkeep at most this often (ms), or sooner after moving REPLAN_MOVE_M */
export const UPKEEP_MS = 500;
export const REPLAN_MOVE_M = 0.3;
/** Arrived: remaining route under this for ARRIVE_HOLD_MS (m, ms) */
export const ARRIVE_M = 1.0;
export const ARRIVE_HOLD_MS = 500;
/** Start facing: the first leg this far from where the phone faces means "turn around" (degrees) */
export const TURN_AROUND_START_DEG = 100;
/** Arrows sit this far ahead on a straight run with no corner coming (m) */
export const STRAIGHT_AHEAD_M = 3;

export type Turn = 'straight' | 'slight-left' | 'slight-right' | 'left' | 'right' | 'around';

/** Signed turn from heading d1 to heading d2, in degrees: positive is right, negative is left. */
export function signedTurnDeg(d1: Point2, d2: Point2): number {
  const cross = d1.x * d2.z - d1.z * d2.x;
  const dot = d1.x * d2.x + d1.z * d2.z;
  return (Math.atan2(cross, dot) * 180) / Math.PI;
}

/** The spec's turn table for a signed angle (degrees, positive right). */
export function turnFor(deg: number): Turn {
  const a = Math.abs(deg);
  if (a < CORNER_MIN_DEG) return 'straight';
  if (a > 135) return 'around';
  const right = deg > 0;
  if (a <= 60) return right ? 'slight-right' : 'slight-left';
  return right ? 'right' : 'left';
}

/** Where a point lies against a route: the nearest spot on it, and how far along that is */
export interface RouteProjection {
  /** Segment index (from points[seg] to points[seg + 1]) */
  seg: number;
  /** Nearest spot on the route */
  x: number;
  z: number;
  /** Distance from the point to the route (m) */
  offM: number;
  /** Route length left after the nearest spot (m) */
  remainingM: number;
}

/** Nearest spot on the route to p, and the length left from there. */
export function projectOnRoute(points: Point2[], p: Point2): RouteProjection {
  let best: RouteProjection = { seg: 0, x: points[0].x, z: points[0].z, offM: Infinity, remainingM: 0 };
  let bestT = 0;
  for (let i = 0; i + 1 < points.length; i++) {
    const a = points[i];
    const b = points[i + 1];
    const dx = b.x - a.x;
    const dz = b.z - a.z;
    const len2 = dx * dx + dz * dz;
    const t = len2 > 0 ? Math.min(1, Math.max(0, ((p.x - a.x) * dx + (p.z - a.z) * dz) / len2)) : 0;
    const x = a.x + t * dx;
    const z = a.z + t * dz;
    const off = Math.hypot(p.x - x, p.z - z);
    // Ties go to the later segment, so standing on a corner counts as past it
    if (off <= best.offM + 1e-9) {
      best = { seg: i, x, z, offM: off, remainingM: 0 };
      bestT = t;
    }
  }
  if (points.length === 1) best.offM = Math.hypot(p.x - points[0].x, p.z - points[0].z);
  let rest = 0;
  if (points.length > 1) {
    const a = points[best.seg];
    const b = points[best.seg + 1];
    rest = (1 - bestT) * Math.hypot(b.x - a.x, b.z - a.z);
    for (let i = best.seg + 1; i + 1 < points.length; i++) rest += Math.hypot(points[i + 1].x - points[i].x, points[i + 1].z - points[i].z);
  }
  best.remainingM = rest;
  return best;
}

/** The next real corner after segment `seg`: the first waypoint where the route turns 30° or more. */
export interface NextMove {
  /** Where the arrows go: the corner, or a spot STRAIGHT_AHEAD_M ahead on a straight run */
  x: number;
  z: number;
  /** Route distance from the walker's spot on the route to that corner (m), or to the goal */
  distM: number;
  turn: Turn;
  /** Floor heading of the leg after the corner (unit), the way the arrows point */
  dirX: number;
  dirZ: number;
  /** True when no corner is left: the next thing is the goal itself */
  toGoal: boolean;
}

function unit(dx: number, dz: number): Point2 {
  const l = Math.hypot(dx, dz);
  return l > 1e-9 ? { x: dx / l, z: dz / l } : { x: 0, z: -1 };
}

/** The next move from projection `pr` on `points`. */
export function nextMove(points: Point2[], pr: RouteProjection): NextMove {
  let dist = 0;
  let px = pr.x;
  let pz = pr.z;
  const n = points.length;
  for (let i = pr.seg + 1; i < n; i++) {
    const c = points[i];
    dist += Math.hypot(c.x - px, c.z - pz);
    px = c.x;
    pz = c.z;
    if (i === n - 1) break;
    const inDir = unit(c.x - points[i - 1].x, c.z - points[i - 1].z);
    const outDir = unit(points[i + 1].x - c.x, points[i + 1].z - c.z);
    const deg = signedTurnDeg(inDir, outDir);
    if (Math.abs(deg) >= CORNER_MIN_DEG) {
      return { x: c.x, z: c.z, distM: dist, turn: turnFor(deg), dirX: outDir.x, dirZ: outDir.z, toGoal: false };
    }
  }
  // No corner left: straight to the goal. The arrows sit a little ahead, never past the goal.
  const goal = points[n - 1];
  const last = n > 1 ? unit(goal.x - points[n - 2].x, goal.z - points[n - 2].z) : { x: 0, z: -1 };
  const toGoal = Math.hypot(goal.x - pr.x, goal.z - pr.z);
  const ahead = Math.min(STRAIGHT_AHEAD_M, toGoal);
  const d = toGoal > 1e-6 ? unit(goal.x - pr.x, goal.z - pr.z) : last;
  return { x: pr.x + d.x * ahead, z: pr.z + d.z * ahead, distM: pr.remainingM, turn: 'straight', dirX: d.x, dirZ: d.z, toGoal: true };
}

/** What the follower says each frame */
export interface GuideState {
  /** No route can be found from here (the walker is off the floor map, or the goal is cut off) */
  noRoute: boolean;
  /** Route length left (m) */
  remainingM: number;
  next: NextMove | null;
  /** The phone faces more than TURN_AROUND_START_DEG away from the way to go */
  facingAway: boolean;
  /** True once, on the frame the walker arrives */
  arrivedNow: boolean;
  /** A new route was planned this frame (for the debug line and tests) */
  replanned: boolean;
}

/** Plans a route from the walker to the goal (NavPlanner.findPath in the app) */
export type RoutePlanner = (from: Point2) => Point2[] | null;

/**
 * Follows one route to one goal: keeps the route fresh (re-route when off it), finds the next
 * move, and says when the walker has arrived. Call update() every frame with the walker's floor
 * position and the floor direction the phone faces.
 */
export class RouteFollower {
  private route: Point2[] | null = null;
  private lastUpkeep = -Infinity;
  private lastUpkeepPos: Point2 = { x: Infinity, z: Infinity };
  private nearSince: number | null = null;
  private arrived = false;
  private readonly state: GuideState = { noRoute: false, remainingM: 0, next: null, facingAway: false, arrivedNow: false, replanned: false };
  /** Number of routes planned so far */
  plans = 0;

  constructor(private readonly plan: RoutePlanner) {}

  get points(): readonly Point2[] | null {
    return this.route;
  }

  get hasArrived(): boolean {
    return this.arrived;
  }

  /** Forgets the route and arrival (new goal, or after Re-align). */
  reset(): void {
    this.route = null;
    this.lastUpkeep = -Infinity;
    this.lastUpkeepPos = { x: Infinity, z: Infinity };
    this.nearSince = null;
    this.arrived = false;
  }

  update(now: number, walker: Point2, facing: Point2 | null): GuideState {
    const s = this.state;
    s.arrivedNow = false;
    s.replanned = false;
    const moved = Math.hypot(walker.x - this.lastUpkeepPos.x, walker.z - this.lastUpkeepPos.z);
    let pr = this.route && this.route.length > 0 ? projectOnRoute(this.route, walker) : null;
    if (!this.route || now - this.lastUpkeep >= UPKEEP_MS || moved >= REPLAN_MOVE_M) {
      this.lastUpkeep = now;
      this.lastUpkeepPos = { x: walker.x, z: walker.z };
      if (!pr || pr.offM > OFF_ROUTE_M) {
        const fresh = this.plan(walker);
        this.plans++;
        s.replanned = true;
        if (fresh && fresh.length > 0) {
          this.route = fresh.length === 1 ? [fresh[0], fresh[0]] : fresh;
          pr = projectOnRoute(this.route, walker);
        } else if (!this.route) {
          s.noRoute = true;
          s.next = null;
          s.facingAway = false;
          return s;
        }
      }
    }
    if (!this.route || !pr) {
      s.noRoute = true;
      s.next = null;
      return s;
    }
    s.noRoute = false;
    s.remainingM = pr.remainingM;
    s.next = nextMove(this.route, pr);
    // Way to go right now: along the current leg (or to the arrows on a straight run)
    if (facing && Math.hypot(facing.x, facing.z) > 1e-6) {
      const way = unit(s.next.x - walker.x, s.next.z - walker.z);
      s.facingAway = Math.abs(signedTurnDeg(unit(facing.x, facing.z), way)) > TURN_AROUND_START_DEG;
    } else {
      s.facingAway = false;
    }
    if (!this.arrived) {
      if (pr.remainingM < ARRIVE_M) {
        this.nearSince ??= now;
        if (now - this.nearSince >= ARRIVE_HOLD_MS) {
          this.arrived = true;
          s.arrivedNow = true;
        }
      } else {
        this.nearSince = null;
      }
    }
    return s;
  }
}
