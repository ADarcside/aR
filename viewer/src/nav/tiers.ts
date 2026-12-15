/**
 * Namma Space: tiered-hall support (auditorium rows and stairs). Off by default.
 * On only when the page has ?tiers=1 (or the build has VITE_TIERS=1) AND grid.json carries floor_heights.
 * With it off nothing else in the viewer changes.
 */

import type { NavGrid } from '../contracts/types.js';
import { decodeBase64ToBytes } from '../collision/grid.js';

export function tiersFlag(): boolean {
  try {
    if (typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('tiers') === '1') return true;
  } catch { /* no window (tests) */ }
  return (import.meta as { env?: Record<string, string> }).env?.VITE_TIERS === '1';
}

/** Floor height per cell in metres, NaN = unknown; null when the grid has none. */
export function decodeFloorHeights(grid: NavGrid): Float32Array | null {
  const fh = grid.floor_heights;
  if (!fh) return null;
  const bytes = decodeBase64ToBytes(fh.b64);
  const n = grid.width * grid.height;
  const out = new Float32Array(n).fill(NaN);
  const cells = Math.min(n, bytes.length >> 1);
  for (let i = 0; i < cells; i++) {
    const v = bytes[2 * i] | (bytes[2 * i + 1] << 8);
    if (v !== 65535) out[i] = fh.y0_m + v * fh.dy_m;
  }
  return out;
}
