/** Namma Space AR: the ?live= switch (kept apart from live_link.ts so the link code loads only when asked for). */

import { parseRoomCode } from '../net/protocol.js';

export interface LiveSpec {
  code: string;
  relayUrl: string;
}

/** ?live=CODE plus the relay (?relay=, else VITE_MP_URL, else the dev relay); null when not asked for or no relay */
export function liveSpec(params: URLSearchParams, envUrl?: string, dev = false): LiveSpec | null {
  const code = parseRoomCode(params.get('live'));
  if (!code) return null;
  const fromUrl = params.get('relay');
  const relayUrl = fromUrl && /^wss?:\/\//.test(fromUrl) ? fromUrl : envUrl || (dev ? 'ws://127.0.0.1:8787' : '');
  return relayUrl ? { code, relayUrl } : null;
}
