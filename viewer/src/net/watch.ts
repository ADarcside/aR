/**
 * Namma Space multiplayer: Watch. The laptop's camera follows another player, for the AR demo:
 * the phone (named "AR phone", ar/live_link.ts) walks the room, the laptop shows the 3D twin.
 *
 * Third person (default): behind and above the player, looking at them, so the avatar, its
 * path and the ping markers are in view. First person: exactly the player's camera, to put next to
 * a mirror of the phone's screen. The camera is set every frame from the smoothed peer pose, so
 * keyboard and mouse input cannot move it; Esc or the button stops.
 *
 * Pure maths here (pose in, pose out) plus a small controller; multiplayer.ts owns the wiring.
 */

import type { Pose3D } from '../types.js';
import type { Pose5 } from './protocol.js';
import { lerpAngle } from './interp.js';

export type WatchMode = 'third' | 'first';

/** The name ?watch=1 follows (same as ar/live_link.ts AR_PHONE_NAME, kept here so the AR chunk is not pulled in) */
export const WATCH_AUTO_NAME = 'AR phone';

/** Third-person camera: metres behind and above the watched player's eye */
export const THIRD_BACK_M = 2.2;
export const THIRD_UP_M = 1.3;
/**
 * Highest the third-person camera goes (m above the scan floor). Manifests carry no ceiling height and
 * small rooms are about 2.6 m high (Room 3: 2.61 m), so eye + 1.3 m would put the camera in or above the
 * ceiling and show the room from outside. Never lower than just above the player's eye.
 */
export const THIRD_MAX_Y_M = 2.3;
/** How quickly the third-person view follows the player's turning (per second); smooths a jittery phone */
const YAW_FOLLOW_PER_S = 4;

export interface Bounds {
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
}

/**
 * Camera pose that watches a player at `p` (their eye pose). `yaw` is the (smoothed) direction used
 * for the third-person offset. Third person is clamped inside `bounds` and looks at the player.
 */
export function watchCamera(p: Pose5, mode: WatchMode, yaw: number, bounds?: Bounds): Pose3D {
  if (mode === 'first') return { x: p[0], y: p[1], z: p[2], yaw: p[3], pitch: p[4] };
  let x = p[0] + Math.sin(yaw) * THIRD_BACK_M;
  let z = p[2] + Math.cos(yaw) * THIRD_BACK_M;
  if (bounds) {
    x = Math.min(bounds.maxX, Math.max(bounds.minX, x));
    z = Math.min(bounds.maxZ, Math.max(bounds.minZ, z));
  }
  const y = Math.min(p[1] + THIRD_UP_M, Math.max(p[1] + 0.2, THIRD_MAX_Y_M));
  // Look at the player's head from where the camera really ended up (after the clamp)
  const dx = p[0] - x;
  const dz = p[2] - z;
  const horiz = Math.hypot(dx, dz);
  const lookYaw = horiz > 0.05 ? Math.atan2(-dx, -dz) : yaw;
  return { x, y, z, yaw: lookYaw, pitch: Math.atan2(p[1] - y, Math.max(horiz, 0.3)) };
}

/** Which player ?watch=1 follows: the first one named "AR phone" */
export function findAutoWatch(peers: Iterable<{ id: string; name: string }>): string | null {
  for (const p of peers) if (p.name === WATCH_AUTO_NAME) return p.id;
  return null;
}

export class WatchController {
  private _id: string | null = null;
  private _mode: WatchMode = 'third';
  private _yaw = 0;
  private _haveYaw = false;

  get watching(): string | null {
    return this._id;
  }

  get mode(): WatchMode {
    return this._mode;
  }

  start(id: string): void {
    if (this._id !== id) this._haveYaw = false;
    this._id = id;
  }

  stop(): void {
    this._id = null;
    this._haveYaw = false;
  }

  /** The watched player left */
  peerLeft(id: string): boolean {
    if (this._id !== id) return false;
    this.stop();
    return true;
  }

  toggleMode(): WatchMode {
    this._mode = this._mode === 'third' ? 'first' : 'third';
    return this._mode;
  }

  /**
   * The camera for this frame, or null when not watching or the player has no pose yet.
   * `shown` is the player's smoothed pose (PeerManager's `shown`).
   */
  camera(shown: Pose5 | null, dt: number, bounds?: Bounds): Pose3D | null {
    if (!this._id || !shown) return null;
    if (!this._haveYaw) {
      this._yaw = shown[3];
      this._haveYaw = true;
    } else {
      this._yaw = lerpAngle(this._yaw, shown[3], 1 - Math.exp(-Math.max(0, dt) * YAW_FOLLOW_PER_S));
    }
    return watchCamera(shown, this._mode, this._yaw, bounds);
  }
}
