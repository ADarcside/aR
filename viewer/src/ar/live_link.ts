/**
 * Namma Space AR: live twin link (?live=CODE).
 *
 * The phone joins a multiplayer room (made on the laptop with "Play with friends") as a player
 * called "AR phone" and sends where it is in the SCENE every frame it is aligned and tracking. The
 * laptop shows the phone as an avatar in the 3D room and can follow its camera (net/watch.ts).
 * Uses the existing relay protocol only (hello, s, hb, ping): no relay change.
 *
 * Loaded lazily by ar_main.ts only when ?live= is in the link, so plain ar.html is unchanged and
 * works offline. If the socket fails, AR carries on; the pose just stops.
 */

import { arToScene, type Alignment, type Vec3 } from './align.js';
import { MpClient, type ConnState } from '../net/client.js';
import { PoseSender } from '../net/interp.js';
import { cleanName, MAX_ROOM_CAP, type AvatarLook, type Pose5 } from '../net/protocol.js';
import type { LiveSpec } from './live_spec.js';

/** Name the laptop looks for (?watch=1 follows the first player with this name) */
export const AR_PHONE_NAME = 'AR phone';
/** Fixed bright look so the phone's avatar stands out */
export const AR_PHONE_LOOK: AvatarLook = { char: 'robot', colors: ['#00e5ff', '#ffffff', '#ffd600'], hat: 'headphones' };

export type LiveStatus = 'connecting' | 'online' | 'offline' | 'closed';

/** Eye height (m) the relay accepts: 0.2..3; outside that the pose still goes, without it */
const E_MIN = 0.2;
const E_MAX = 3;

/**
 * The phone's camera in scene space, as the viewer's Pose5 (x, y, z, yaw, pitch): yaw 0 looks along
 * -z and grows counter-clockwise (same as the viewer: forward = (-sin yaw, -cos yaw)), pitch up is
 * positive. `e` is the camera height above the scene floor (y = 0). Null when the phone is not tracking.
 */
export function livePoseFromAr(
  al: Alignment,
  camera: Vec3 | null,
  forward: Vec3 | null
): { pose: Pose5; e: number | undefined } | null {
  if (!camera || !forward) return null;
  const p = arToScene(al, camera);
  // Directions turn with the alignment's rotation only (scale does not change them): take the
  // scene-space difference of two points along the view direction
  const q = arToScene(al, { x: camera.x + forward.x, y: camera.y + forward.y, z: camera.z + forward.z });
  const dx = q.x - p.x;
  const dy = q.y - p.y;
  const dz = q.z - p.z;
  const len = Math.hypot(dx, dy, dz);
  if (len < 1e-6) return null;
  const horiz = Math.hypot(dx, dz);
  const yaw = horiz > 1e-4 ? Math.atan2(-dx, -dz) : 0;
  const pitch = Math.asin(Math.max(-1, Math.min(1, dy / len)));
  const e = p.y >= E_MIN && p.y <= E_MAX ? p.y : undefined;
  return { pose: [p.x, p.y, p.z, yaw, pitch], e };
}

export interface LiveLinkOptions extends LiveSpec {
  /** The scene key the laptop viewer uses (?scene=) */
  scene: string;
  /** WebSocket constructor (tests) */
  WebSocketImpl?: typeof WebSocket;
  onStatus?: (status: LiveStatus, detail?: string) => void;
}

export class LiveLink {
  private readonly _opts: LiveLinkOptions;
  private _client: MpClient | null = null;
  private readonly _sender = new PoseSender();
  private _status: LiveStatus = 'connecting';
  private _detail = '';

  constructor(opts: LiveLinkOptions) {
    this._opts = opts;
  }

  get status(): LiveStatus {
    return this._status;
  }

  /** One short line for the overlay, e.g. "Live: K7QX2M · online" */
  get text(): string {
    const why = this._detail === 'not_found' ? 'no room: create it on the laptop, then restart AR' : this._detail;
    const tail = this._status === 'closed' && why ? `closed (${why})` : this._status;
    return `Live: ${this._opts.code} · ${tail}`;
  }

  /** Connects (once). Never throws: a bad socket only shows as offline. */
  start(): void {
    if (this._client) return;
    try {
      this._client = new MpClient({
        relayUrl: this._opts.relayUrl,
        room: this._opts.code,
        scene: this._opts.scene,
        // Only used if the relay forgot the room and the phone re-creates it: never lock others out
        cap: MAX_ROOM_CAP,
        name: AR_PHONE_NAME,
        look: AR_PHONE_LOOK,
        create: false,
        onMessage: m => {
          // The room's scene must be ours, or the poses would land in the wrong room model
          if (m.t === 'welcome' && m.scene !== this._opts.scene) {
            this._setStatus('closed', 'other scene');
            this._client?.close();
          }
        },
        onState: (s: ConnState, detail?: string) => {
          if (this._status === 'closed' && this._detail === 'other scene') return;
          this._sender.reset();
          this._setStatus(s, detail);
        },
        WebSocketImpl: this._opts.WebSocketImpl,
      });
      this._client.connect();
    } catch (err) {
      this._setStatus('offline', String(err));
    }
  }

  /**
   * Call every AR frame. Sends the phone's scene pose only while aligned (`al` not null) and the
   * phone is tracking; otherwise nothing goes out and the avatar stays where it was.
   */
  frame(al: Alignment | null, camera: Vec3 | null, forward: Vec3 | null, nowMs: number): void {
    if (!al || !this._client?.online) return;
    const r = livePoseFromAr(al, camera, forward);
    if (!r) return;
    const out = this._sender.next(r.pose, nowMs, `${r.e === undefined ? '' : Math.round(r.e * 100) / 100}`);
    if (out) this._client.send({ t: 's', p: out, e: r.e === undefined ? undefined : Math.round(r.e * 100) / 100 });
  }

  /** A labelled marker on the laptop at a scene floor spot (drift and measure results) */
  ping(x: number, z: number, label: string): boolean {
    if (!this._client?.online) return false;
    return this._client.send({ t: 'ping', x, y: 0, z, label: cleanName(label).slice(0, 40) });
  }

  stop(): void {
    this._client?.close();
    this._client = null;
  }

  private _setStatus(s: LiveStatus, detail?: string): void {
    this._status = s;
    this._detail = detail ?? '';
    this._opts.onStatus?.(s, detail);
  }
}
