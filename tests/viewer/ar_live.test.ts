/**
 * Namma Space AR: live twin link (phone pose to the laptop) and ?live= parsing
 */

import { describe, it, expect } from 'vitest';
import { solveAlignment, sceneToAr, type Alignment } from '../../viewer/src/ar/align.js';
import { LiveLink, livePoseFromAr } from '../../viewer/src/ar/live_link.js';
import { liveSpec } from '../../viewer/src/ar/live_spec.js';

/** Room turned 30 degrees and shifted in AR space */
function alignment(): Alignment {
  const sA = { x: 1, z: 2 };
  const sB = { x: 5, z: 2 };
  const th = (30 * Math.PI) / 180;
  const f = (p: { x: number; z: number }) => ({ x: p.x * Math.cos(th) + p.z * Math.sin(th) + 3, y: 0.01, z: -p.x * Math.sin(th) + p.z * Math.cos(th) - 2 });
  return solveAlignment(sA, sB, f(sA), f(sB));
}

describe('livePoseFromAr', () => {
  it('puts the phone at its scene position and height', () => {
    const al = alignment();
    const cam = sceneToAr(al, { x: 3, y: 1.4, z: 4 });
    const r = livePoseFromAr(al, cam, { x: 0, y: 0, z: -1 })!;
    expect(r.pose[0]).toBeCloseTo(3, 5);
    expect(r.pose[2]).toBeCloseTo(4, 5);
    expect(r.pose[1]).toBeCloseTo(1.4, 5);
    expect(r.e).toBeCloseTo(1.4, 5);
  });

  it('yaw follows the viewer convention: forward is (-sin yaw, -cos yaw), pitch up is positive', () => {
    const al = alignment();
    // A scene direction (1, 0, 0) (east) has yaw -90 degrees in the viewer
    const cam = sceneToAr(al, { x: 2, y: 1.5, z: 2 });
    const east = sceneToAr(al, { x: 3, y: 1.5, z: 2 });
    const fwd = { x: east.x - cam.x, y: 0, z: east.z - cam.z };
    const r = livePoseFromAr(al, cam, fwd)!;
    expect(r.pose[3]).toBeCloseTo(-Math.PI / 2, 5);
    expect(Math.sin(r.pose[3]) * -1).toBeCloseTo(1, 5); // -sin(yaw) = x of forward
    // North in the scene (-z) is yaw 0
    const north = sceneToAr(al, { x: 2, y: 1.5, z: 1 });
    const r2 = livePoseFromAr(al, cam, { x: north.x - cam.x, y: 0, z: north.z - cam.z })!;
    expect(r2.pose[3]).toBeCloseTo(0, 5);
    // Looking up
    const up = livePoseFromAr(al, cam, { x: 0, y: 1, z: 0 })!;
    expect(up.pose[4]).toBeCloseTo(Math.PI / 2, 5);
    const down = livePoseFromAr(al, cam, { x: 0, y: -1, z: 0 })!;
    expect(down.pose[4]).toBeCloseTo(-Math.PI / 2, 5);
  });

  it('is null without a tracked camera, and drops a silly height', () => {
    const al = alignment();
    expect(livePoseFromAr(al, null, { x: 0, y: 0, z: -1 })).toBeNull();
    expect(livePoseFromAr(al, { x: 0, y: 0, z: 0 }, null)).toBeNull();
    const high = sceneToAr(al, { x: 0, y: 9, z: 0 });
    expect(livePoseFromAr(al, high, { x: 0, y: 0, z: -1 })!.e).toBeUndefined();
  });
});

describe('liveSpec', () => {
  it('needs a valid code and a relay', () => {
    expect(liveSpec(new URLSearchParams(''), 'wss://r')).toBeNull();
    expect(liveSpec(new URLSearchParams('live=ABC'), 'wss://r')).toBeNull();
    expect(liveSpec(new URLSearchParams('live=k7q-x2m'), 'wss://r')).toEqual({ code: 'K7QX2M', relayUrl: 'wss://r' });
    expect(liveSpec(new URLSearchParams('live=K7QX2M'), undefined, false)).toBeNull();
    expect(liveSpec(new URLSearchParams('live=K7QX2M'), undefined, true)?.relayUrl).toBe('ws://127.0.0.1:8787');
  });
  it('?relay= wins, but only for ws(s) URLs', () => {
    expect(liveSpec(new URLSearchParams('live=K7QX2M&relay=wss://mine'), 'wss://r')?.relayUrl).toBe('wss://mine');
    expect(liveSpec(new URLSearchParams('live=K7QX2M&relay=javascript:x'), 'wss://r')?.relayUrl).toBe('wss://r');
  });
});

class FakeWS {
  static last: FakeWS | null = null;
  readyState = 0;
  sent: Record<string, unknown>[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(public url: string) {
    FakeWS.last = this;
    setTimeout(() => {
      this.readyState = 1;
      this.onopen?.();
    }, 0);
  }
  send(d: string) {
    this.sent.push(JSON.parse(d));
  }
  close() {
    this.readyState = 3;
  }
  serverSays(m: unknown) {
    this.onmessage?.({ data: JSON.stringify(m) });
  }
}

const tick = () => new Promise(r => setTimeout(r, 5));
const mk = (scene = 'scn_x') =>
  new LiveLink({ code: 'K7QX2M', relayUrl: 'wss://relay', scene, WebSocketImpl: FakeWS as unknown as typeof WebSocket });

describe('LiveLink', () => {
  it('joins as "AR phone" without creating, and sends no pose before alignment', async () => {
    const link = mk();
    link.start();
    await tick();
    const ws = FakeWS.last!;
    expect(ws.url).toBe('wss://relay/room/K7QX2M');
    expect(ws.sent[0]).toMatchObject({ t: 'hello', name: 'AR phone', scene: 'scn_x', create: false });
    ws.serverSays({ t: 'welcome', you: 'p1', slot: 1, scene: 'scn_x', cap: 4, peers: [] });
    expect(link.text).toBe('Live: K7QX2M · online');
    const al = alignment();
    const cam = sceneToAr(al, { x: 2, y: 1.5, z: 2 });
    link.frame(null, cam, { x: 0, y: 0, z: -1 }, 1000); // not aligned
    link.frame(al, null, null, 1200); // tracking lost
    expect(ws.sent.filter(m => m.t === 's')).toHaveLength(0);
    link.frame(al, cam, { x: 0, y: 0, z: -1 }, 1400);
    const s = ws.sent.filter(m => m.t === 's');
    expect(s).toHaveLength(1);
    expect((s[0].p as number[])[0]).toBeCloseTo(2, 2);
    link.stop();
  });

  it('sends a labelled ping (short label) and stays quiet offline', async () => {
    const link = mk();
    expect(link.ping(1, 2, 'drift 18cm')).toBe(false); // not started: no throw
    link.start();
    await tick();
    const ws = FakeWS.last!;
    ws.serverSays({ t: 'welcome', you: 'p1', slot: 1, scene: 'scn_x', cap: 4, peers: [] });
    expect(link.ping(1, 2, 'drift 18cm')).toBe(true);
    expect(ws.sent.at(-1)).toMatchObject({ t: 'ping', x: 1, z: 2, label: 'drift 18cm' });
    link.stop();
  });

  it('closes when the room is another scene', async () => {
    const link = mk('scn_mine');
    link.start();
    await tick();
    FakeWS.last!.serverSays({ t: 'welcome', you: 'p1', slot: 1, scene: 'scn_other', cap: 4, peers: [] });
    expect(link.status).toBe('closed');
    expect(link.text).toContain('other scene');
    link.frame(alignment(), { x: 0, y: 1.5, z: 0 }, { x: 0, y: 0, z: -1 }, 5000); // does not throw or send
    expect(FakeWS.last!.sent.filter(m => m.t === 's')).toHaveLength(0);
  });

  it('no room yet: says what to do, and asks for the largest room if it ever re-creates one', async () => {
    const link = mk();
    link.start();
    await tick();
    expect(FakeWS.last!.sent[0]).toMatchObject({ t: 'hello', cap: 6, create: false });
    FakeWS.last!.serverSays({ t: 'error', code: 'not_found' });
    expect(link.status).toBe('closed');
    expect(link.text).toContain('create it on the laptop');
    link.stop();
  });

  it('a socket that cannot be made only shows offline', () => {
    const link = new LiveLink({
      code: 'K7QX2M',
      relayUrl: 'wss://relay',
      scene: 's',
      WebSocketImpl: class {
        constructor() {
          throw new Error('blocked');
        }
      } as unknown as typeof WebSocket,
    });
    expect(() => link.start()).not.toThrow();
    expect(link.status).toBe('offline');
    expect(() => link.frame(alignment(), { x: 0, y: 1.5, z: 0 }, { x: 0, y: 0, z: -1 }, 1)).not.toThrow();
    link.stop();
  });
});
