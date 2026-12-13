/**
 * Namma Space AR: warm-up gate, floor height agreement and map-settling readout. Pure maths, no
 * WebXR calls, one object per concern, all fed from the per-frame info the session already gives.
 */

type P = { x: number; y: number; z: number };

/** Warm-up: seconds of tracking, floor hits and phone movement needed before the first tap (ms, count, m) */
export const WARM_MIN_MS = 3000;
export const WARM_MIN_HITS = 20;
export const WARM_MIN_SPREAD_M = 1;
/** Tracking must have been unbroken this long to count as steady (ms) */
export const WARM_TRACK_MS = 1000;

/**
 * "Sweep the floor" gate. Ready after tracking is steady, WARM_MIN_MS since the first frame, at
 * least WARM_MIN_HITS floor hits, and the phone has moved WARM_MIN_SPREAD_M (largest distance from
 * where it started). Call update() once per frame.
 */
export class WarmUp {
  private start = -1;
  private trackSince = -1;
  private hits = 0;
  private origin: P | null = null;
  private spread = 0;
  private ok = false;

  update(now: number, tracking: boolean, floorHit: boolean, camera: P | null): void {
    if (this.start < 0) this.start = now;
    if (tracking) {
      if (this.trackSince < 0) this.trackSince = now;
    } else this.trackSince = -1;
    if (floorHit) this.hits++;
    if (camera) {
      if (!this.origin) this.origin = { x: camera.x, y: camera.y, z: camera.z };
      this.spread = Math.max(this.spread, Math.hypot(camera.x - this.origin.x, camera.y - this.origin.y, camera.z - this.origin.z));
    }
    this.ok =
      this.trackSince >= 0 &&
      now - this.trackSince >= WARM_TRACK_MS &&
      now - this.start >= WARM_MIN_MS &&
      this.hits >= WARM_MIN_HITS &&
      this.spread >= WARM_MIN_SPREAD_M;
  }

  ready(): boolean {
    return this.ok;
  }

  /** 0..1, the weakest of the needs (drives the progress bar) */
  progress(now: number): number {
    if (this.start < 0) return 0;
    return Math.min(1, (now - this.start) / WARM_MIN_MS, this.hits / WARM_MIN_HITS, this.spread / WARM_MIN_SPREAD_M);
  }

  reset(): void {
    this.start = -1;
    this.trackSince = -1;
    this.hits = 0;
    this.origin = null;
    this.spread = 0;
    this.ok = false;
  }
}

/** A text bar, e.g. "▰▰▰▱▱▱▱▱ 40%" */
export function progressBar(frac: number, cells = 8): string {
  const f = Math.max(0, Math.min(1, frac));
  const n = Math.round(f * cells);
  return `${'▰'.repeat(n)}${'▱'.repeat(cells - n)} ${Math.round(f * 100)}%`;
}

/** Floor-height agreement: last AGREE_N hits within AGREE_M, point within NEAR_M of the median */
export const AGREE_N = 15;
export const AGREE_M = 0.03;
export const NEAR_M = 0.04;
/** Hits kept for the median */
const KEEP = 240;
/** Hits needed before the median is trusted */
export const MIN_FOR_MEDIAN = 15;

export class FloorHeight {
  private readonly ys = new Float64Array(KEEP);
  private head = 0;
  private count = 0;

  push(y: number): void {
    this.ys[this.head] = y;
    this.head = (this.head + 1) % KEEP;
    this.count = Math.min(this.count + 1, KEEP);
  }

  /** Median floor height so far, or null before MIN_FOR_MEDIAN hits */
  median(): number | null {
    if (this.count < MIN_FOR_MEDIAN) return null;
    const a = Array.from(this.ys.subarray(0, this.count)).sort((p, q) => p - q);
    const m = a.length >> 1;
    return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
  }

  /** True when the newest AGREE_N hits agree and the newest is near the median */
  agrees(): boolean {
    const med = this.median();
    if (med === null || this.count < AGREE_N) return false;
    let lo = Infinity;
    let hi = -Infinity;
    for (let k = 0; k < AGREE_N; k++) {
      const y = this.ys[(this.head - 1 - k + KEEP) % KEEP];
      lo = Math.min(lo, y);
      hi = Math.max(hi, y);
    }
    const last = this.ys[(this.head - 1 + KEEP) % KEEP];
    return hi - lo <= AGREE_M && Math.abs(last - med) <= NEAR_M;
  }

  reset(): void {
    this.head = 0;
    this.count = 0;
  }
}

/** Map settling: how far the held marks moved in the last WINDOW_MS (cm); settled under SETTLED_CM */
export const SETTLE_WINDOW_MS = 2000;
export const SETTLED_CM = 1;

export class SettleMeter {
  private readonly hist: { t: number; p: number[] }[] = [];

  /** Records the marks' current positions as a flat [x,z,x,z..] list; returns cm moved over the window, or null */
  push(now: number, p: number[]): number | null {
    this.hist.push({ t: now, p });
    while (this.hist.length > 2 && now - this.hist[1].t >= SETTLE_WINDOW_MS) this.hist.shift();
    const old = this.hist[0];
    if (now - old.t < SETTLE_WINDOW_MS * 0.9 || old.p.length !== p.length) return null;
    let worst = 0;
    for (let i = 0; i + 1 < p.length; i += 2) worst = Math.max(worst, Math.hypot(p[i] - old.p[i], p[i + 1] - old.p[i + 1]));
    return worst * 100;
  }

  reset(): void {
    this.hist.length = 0;
  }
}
