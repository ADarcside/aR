/**
 * Namma Space AR: two-point alignment (AR build spec, "Alignment algorithm"). Pure maths.
 *
 * The scene and the phone's AR space are both right-handed, +Y up, in metres, and the scene floor
 * is y = 0, so only a turn about the vertical (theta) and a shift (t) are unknown:
 *
 *     p_AR = R_y(theta) * p_scene + t
 *
 * R_y is three.js's Y rotation: (x, z) -> (x cos + z sin, -x sin + z cos). It turns a floor
 * direction with angle phi = atan2(z, x) into phi - theta, so theta = phiScene - phiAR. The unit
 * tests check this against three.js itself.
 */

import { wrapAngle } from '../net/interp.js';

export interface Vec3 {
  x: number;
  y: number;
  z: number;
}

export interface FloorPoint {
  x: number;
  z: number;
}

/** p_AR = scale * R_y(theta) * p_scene + t (scale is 1 unless the optional scale fit is on) */
export interface Alignment {
  theta: number;
  t: Vec3;
  /** Uniform scale of the scan; missing means 1 */
  scale?: number;
}

/** Allowed difference between the tapped distance and the marks' distance: the larger of these */
export const DIST_TOL_M = 0.05;
export const DIST_TOL_FRAC = 0.03;
/** Largest height difference between the two taps (both are on the floor) (m) */
export const HEIGHT_TOL_M = 0.1;

/** Largest scale error the optional scale fit accepts; beyond it the tag is misplaced, not the scan scaled */
export const SCALE_FIT_MAX_FRAC = 0.1;

export type TapCheck =
  | { ok: true; tappedM: number; expectedM: number; scale?: number }
  | { ok: false; reason: 'distance'; tappedM: number; expectedM: number }
  | { ok: false; reason: 'height'; heightDiffM: number };

/** Step 1: do the two taps match the two marks? */
export function checkTaps(sA: FloorPoint, sB: FloorPoint, aA: Vec3, aB: Vec3, fitScale = false): TapCheck {
  const expectedM = Math.hypot(sB.x - sA.x, sB.z - sA.z);
  const tappedM = Math.hypot(aB.x - aA.x, aB.z - aA.z);
  const heightDiffM = Math.abs(aB.y - aA.y);
  if (heightDiffM > HEIGHT_TOL_M) return { ok: false, reason: 'height', heightDiffM };
  const tol = Math.max(DIST_TOL_M, DIST_TOL_FRAC * expectedM);
  if (Math.abs(tappedM - expectedM) > tol) {
    // Optional scale fit (?fitscale=1): a 3-10% difference means the scan scale is a little off
    if (fitScale && expectedM > 0 && Math.abs(tappedM - expectedM) <= SCALE_FIT_MAX_FRAC * expectedM)
      return { ok: true, tappedM, expectedM, scale: tappedM / expectedM };
    return { ok: false, reason: 'distance', tappedM, expectedM };
  }
  return { ok: true, tappedM, expectedM };
}

/**
 * Steps 2 and 3: the turn and shift that put scene marks sA, sB onto AR taps aA, aB. Midpoints are
 * matched (halves the tap error); height is the taps' average, since the scene floor is y = 0.
 * Writes into `out` (no allocation, so it can run every frame from anchors).
 */
export function solveAlignment(
  sA: FloorPoint,
  sB: FloorPoint,
  aA: Vec3,
  aB: Vec3,
  out: Alignment = { theta: 0, t: { x: 0, y: 0, z: 0 } },
  scale = 1
): Alignment {
  const phiS = Math.atan2(sB.z - sA.z, sB.x - sA.x);
  const phiA = Math.atan2(aB.z - aA.z, aB.x - aA.x);
  const theta = wrapAngle(phiS - phiA);
  const c = Math.cos(theta);
  const s = Math.sin(theta);
  const msx = (sA.x + sB.x) / 2;
  const msz = (sA.z + sB.z) / 2;
  out.theta = theta;
  out.scale = scale;
  out.t.x = (aA.x + aB.x) / 2 - scale * (msx * c + msz * s);
  out.t.z = (aA.z + aB.z) / 2 - scale * (-msx * s + msz * c);
  out.t.y = (aA.y + aB.y) / 2;
  return out;
}

/** Flip: the taps were made in the wrong order. Same as solving with the taps swapped. */
export function flipAlignment(sA: FloorPoint, sB: FloorPoint, aA: Vec3, aB: Vec3, out?: Alignment, scale = 1): Alignment {
  return solveAlignment(sA, sB, aB, aA, out, scale);
}

/** Scene point -> AR point under `al`. */
export function sceneToAr(al: Alignment, p: Vec3, out: Vec3 = { x: 0, y: 0, z: 0 }): Vec3 {
  const c = Math.cos(al.theta);
  const s = Math.sin(al.theta);
  const k = al.scale ?? 1;
  const x = k * (p.x * c + p.z * s) + al.t.x;
  const z = k * (-p.x * s + p.z * c) + al.t.z;
  out.x = x;
  out.y = k * p.y + al.t.y;
  out.z = z;
  return out;
}

/** AR point -> scene point under `al` (the walker's scene position from the phone's). */
export function arToScene(al: Alignment, p: Vec3, out: Vec3 = { x: 0, y: 0, z: 0 }): Vec3 {
  const c = Math.cos(al.theta);
  const s = Math.sin(al.theta);
  const k = al.scale ?? 1;
  const dx = (p.x - al.t.x) / k;
  const dz = (p.z - al.t.z) / k;
  // Inverse of R_y(theta) is R_y(-theta)
  out.x = dx * c - dz * s;
  out.y = (p.y - al.t.y) / k;
  out.z = dx * s + dz * c;
  return out;
}


/** Steady alignment (F2): the numbers below were chosen from the finale plan, see AlignmentSmoother */
/** The alignment only moves when a reference point would shift more than this (m) ... */
export const DEADBAND_M = 0.03;
/** ... or the turn changes by more than this (rad, 0.25 deg = about 4 cm at a pin 10 m away) */
export const DEADBAND_RAD = (0.25 * Math.PI) / 180;
/** A move eases in over about this long (ms) */
export const EASE_MS = 500;
/** A jump larger than this (m, at a reference point) must be seen on two frames in a row to count */
export const JUMP_M = 0.3;
/** Two glitchy frames count as the same jump when they agree within this (m) */
const JUMP_AGREE_M = 0.05;
/** A jump still there after this long (ms) is taken as real even if the frames keep disagreeing */
const JUMP_MAX_HOLD_MS = 300;

function copyAlignment(from: Alignment, to: Alignment): void {
  to.theta = from.theta;
  to.t.x = from.t.x;
  to.t.y = from.t.y;
  to.t.z = from.t.z;
  to.scale = from.scale ?? 1;
}

/** Largest shift (m) between two alignments at the reference points (scene floor points). */
export function alignmentShiftM(a: Alignment, b: Alignment, refs: readonly FloorPoint[]): number {
  let worst = 0;
  for (const r of refs) {
    const p = sceneToAr(a, { x: r.x, y: 0, z: r.z });
    const q = sceneToAr(b, { x: r.x, y: 0, z: r.z });
    worst = Math.max(worst, Math.hypot(p.x - q.x, p.z - q.z));
  }
  return worst;
}

/**
 * Steadies the alignment that is re-solved from the anchors every frame. Raw anchor positions
 * wobble by a few cm, and since the two crosses are close together the turn they imply swings far
 * pins by tens of cm. This keeps the shown alignment still until the anchors have really moved
 * (dead band), then eases to the new value instead of snapping, and ignores a single-frame jump
 * (a tracking glitch). Real losses are handled elsewhere (the "lost the room" screen).
 */
export class AlignmentSmoother {
  /** What is shown */
  readonly current: Alignment = { theta: 0, t: { x: 0, y: 0, z: 0 }, scale: 1 };
  /** Where the easing is heading */
  private readonly target: Alignment = { theta: 0, t: { x: 0, y: 0, z: 0 }, scale: 1 };
  private readonly pending: Alignment = { theta: 0, t: { x: 0, y: 0, z: 0 }, scale: 1 };
  private hasPending = false;
  /** When the jump being held back was first seen (ms) */
  private pendingSince = 0;
  private started = false;
  private lastTime = 0;

  constructor(
    private readonly opts: { deadbandM: number; deadbandRad: number; easeMs: number; jumpM: number } = {
      deadbandM: DEADBAND_M,
      deadbandRad: DEADBAND_RAD,
      easeMs: EASE_MS,
      jumpM: JUMP_M,
    }
  ) {}

  /** Forget everything: the next update shows the raw alignment at once (new taps, Flip). */
  reset(): void {
    this.started = false;
    this.hasPending = false;
  }

  /**
   * Heads for a different alignment (the walker moved on to another pair of marks) without a jump:
   * the shown alignment eases there on the next updates. Does nothing before the first update.
   */
  retarget(raw: Alignment): void {
    if (!this.started) return;
    copyAlignment(raw, this.target);
    this.hasPending = false;
  }

  /** `refs`: scene floor points that stand for the room (the two marks). Returns `current`. */
  update(now: number, raw: Alignment, refs: readonly FloorPoint[]): Alignment {
    if (!this.started) {
      copyAlignment(raw, this.current);
      copyAlignment(raw, this.target);
      this.started = true;
      this.hasPending = false;
      this.lastTime = now;
      return this.current;
    }
    const dt = Math.max(0, Math.min(now - this.lastTime, 250));
    this.lastTime = now;
    let accepted = true;
    const jump = alignmentShiftM(this.target, raw, refs);
    if (jump > this.opts.jumpM) {
      // One odd frame is dropped; the same jump twice in a row is real (e.g. ARCore re-mapped)
      // (a jump that lasts JUMP_MAX_HOLD_MS is real too, so a noisy re-map is never held back for good)
      if (
        this.hasPending &&
        (alignmentShiftM(this.pending, raw, refs) <= JUMP_AGREE_M || now - this.pendingSince >= JUMP_MAX_HOLD_MS)
      ) {
        this.hasPending = false;
      } else {
        if (!this.hasPending) this.pendingSince = now;
        copyAlignment(raw, this.pending);
        this.hasPending = true;
        accepted = false;
      }
    } else {
      this.hasPending = false;
    }
    if (accepted) {
      const dTheta = Math.abs(wrapAngle(raw.theta - this.target.theta));
      const dScale = Math.abs((raw.scale ?? 1) - (this.target.scale ?? 1));
      if (jump > this.opts.deadbandM || dTheta > this.opts.deadbandRad || dScale > 0.005) copyAlignment(raw, this.target);
    }
    // Ease the shown alignment toward the target (about 95% there after easeMs). The easing turns
    // the room about the middle of the marks, not about the AR origin: easing theta and t separately
    // would swing the marks (and every pin) sideways mid-ease when they are far from the origin.
    const k = this.opts.easeMs <= 0 ? 1 : 1 - Math.exp((-3 * dt) / this.opts.easeMs);
    const cur = this.current;
    const tg = this.target;
    let mx = 0;
    let mz = 0;
    for (const r of refs) {
      mx += r.x / refs.length;
      mz += r.z / refs.length;
    }
    const mid = { x: mx, y: 0, z: mz };
    const pc = sceneToAr(cur, mid);
    const pt = sceneToAr(tg, mid);
    cur.theta = wrapAngle(cur.theta + wrapAngle(tg.theta - cur.theta) * k);
    cur.scale = (cur.scale ?? 1) + ((tg.scale ?? 1) - (cur.scale ?? 1)) * k;
    const px = pc.x + (pt.x - pc.x) * k;
    const pz = pc.z + (pt.z - pc.z) * k;
    // t such that the middle of the marks lands on the eased point under the eased turn and scale
    const c = Math.cos(cur.theta);
    const sn = Math.sin(cur.theta);
    const ks = cur.scale ?? 1;
    cur.t.x = px - ks * (mx * c + mz * sn);
    cur.t.z = pz - ks * (-mx * sn + mz * c);
    cur.t.y += (tg.t.y - cur.t.y) * k;
    return cur;
  }
}

/** How long the ring must stay still on a cross before a tap counts (ms) */
export const TAP_STEADY_MS = 600;
/** "Still": the floor points in that time within this distance of their average (m) */
export const TAP_STEADY_RADIUS_M = 0.08;
/** Share of those points allowed outside the radius (jumpy frames in dim light) */
export const TAP_OUTLIER_FRAC = 0.25;

/**
 * Collects the floor point under the ring each frame and gives the averaged point once the ring
 * has been held still on one spot. Phone AR floor points jitter by a few cm frame to frame; a tap
 * uses the average of the last 0.6 s instead of one frame. Fixed buffer, no allocation.
 */
export class TapSampler {
  private static readonly CAP = 90;
  private readonly xs = new Float64Array(TapSampler.CAP);
  private readonly ys = new Float64Array(TapSampler.CAP);
  private readonly zs = new Float64Array(TapSampler.CAP);
  private readonly ts = new Float64Array(TapSampler.CAP);
  private head = 0;
  private count = 0;
  /** False while the ring is off the floor this frame */
  private onFloor = false;

  /**
   * Adds this frame's floor point, or a gap (null) when the ring is not on the floor. A short gap
   * (a frame or two without a floor hit, common in dim light) keeps the earlier points; the window
   * check in steadyPoint still needs the points to cover the whole time.
   */
  push(now: number, p: Vec3 | null): void {
    this.onFloor = Boolean(p);
    if (!p) return;
    this.xs[this.head] = p.x;
    this.ys[this.head] = p.y;
    this.zs[this.head] = p.z;
    this.ts[this.head] = now;
    this.head = (this.head + 1) % TapSampler.CAP;
    this.count = Math.min(this.count + 1, TapSampler.CAP);
  }

  /** The averaged floor point when the ring has been still for TAP_STEADY_MS, else null. */
  steadyPoint(now: number, out: Vec3 = { x: 0, y: 0, z: 0 }): Vec3 | null {
    if (this.count === 0 || !this.onFloor) return null;
    let n = 0;
    let sx = 0;
    let sy = 0;
    let sz = 0;
    let oldest = now;
    for (let k = 0; k < this.count; k++) {
      const i = (this.head - 1 - k + TapSampler.CAP) % TapSampler.CAP;
      if (now - this.ts[i] > TAP_STEADY_MS) break;
      sx += this.xs[i];
      sy += this.ys[i];
      sz += this.zs[i];
      oldest = this.ts[i];
      n++;
    }
    // The samples must cover (almost) the whole window, not just the last frame or two
    if (n < 3 || now - oldest < TAP_STEADY_MS * 0.8) return null;
    const mx = sx / n;
    const mz = sz / n;
    // Jumpy frames are left out of the tap point, as long as there are only a few of them
    let kept = 0;
    let kx = 0;
    let ky = 0;
    let kz = 0;
    for (let k = 0; k < n; k++) {
      const i = (this.head - 1 - k + TapSampler.CAP) % TapSampler.CAP;
      if (Math.hypot(this.xs[i] - mx, this.zs[i] - mz) > TAP_STEADY_RADIUS_M) continue;
      kx += this.xs[i];
      ky += this.ys[i];
      kz += this.zs[i];
      kept++;
    }
    if (kept === 0 || n - kept > n * TAP_OUTLIER_FRAC) return null;
    out.x = kx / kept;
    out.y = ky / kept;
    out.z = kz / kept;
    return out;
  }

  reset(): void {
    this.count = 0;
    this.onFloor = false;
  }
}
