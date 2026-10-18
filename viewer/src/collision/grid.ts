/**
 * Namma Space: Grid Collision Provider
 * Decodes NavGrid 2D binary occupancy bitmap (free_bits_b64) and provides cell lookup.
 * Follows SPEC.md Section 7 & Section 9.
 */

import type { CollisionProvider, Bounds } from '../types.js';
import type { NavGrid } from '../contracts/types.js';

export function decodeBase64ToBytes(b64: string): Uint8Array {
  // Strip whitespace/newlines if present
  const cleanB64 = b64.replace(/\s+/g, '');
  if (typeof atob === 'function') {
    const binary = atob(cleanB64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) {
      bytes[i] = binary.charCodeAt(i);
    }
    return bytes;
  } else if (typeof Buffer !== 'undefined') {
    return new Uint8Array(Buffer.from(cleanB64, 'base64'));
  }
  throw new Error('No base64 decoding mechanism available in this runtime');
}

export class GridCollisionProvider implements CollisionProvider {
  private readonly _navgrid: NavGrid;
  private readonly _bytes: Uint8Array;
  private readonly _bounds: Bounds;
  private readonly _bitOrderMsb: boolean;

  constructor(navgrid: NavGrid, options?: { bitOrder?: 'msb' | 'lsb' }) {
    this._navgrid = navgrid;
    this._bytes = decodeBase64ToBytes(navgrid.free_bits_b64);
    this._bitOrderMsb = (options?.bitOrder ?? 'msb') === 'msb';

    const minX = navgrid.origin[0];
    const minZ = navgrid.origin[1];
    const maxX = minX + navgrid.width * navgrid.cell_m;
    const maxZ = minZ + navgrid.height * navgrid.cell_m;

    this._bounds = {
      minX: Math.min(minX, maxX),
      maxX: Math.max(minX, maxX),
      minZ: Math.min(minZ, maxZ),
      maxZ: Math.max(minZ, maxZ),
    };
  }

  isFree(x: number, z: number): boolean {
    const relX = x - this._navgrid.origin[0];
    const relZ = z - this._navgrid.origin[1];

    if (relX < 0 || relZ < 0) return false;

    const col = Math.floor(relX / this._navgrid.cell_m);
    const row = Math.floor(relZ / this._navgrid.cell_m);

    if (col < 0 || col >= this._navgrid.width || row < 0 || row >= this._navgrid.height) {
      return false;
    }

    const index = row * this._navgrid.width + col;
    const byteIndex = index >> 3; // index / 8

    if (byteIndex >= this._bytes.length) {
      return false;
    }

    const byte = this._bytes[byteIndex];
    const bitOffset = index & 7; // index % 8

    if (this._bitOrderMsb) {
      // MSB bit order: bit 0 is at bit 7 (0x80)
      return ((byte >> (7 - bitOffset)) & 1) === 1;
    } else {
      // LSB bit order: bit 0 is at bit 0 (0x01)
      return ((byte >> bitOffset) & 1) === 1;
    }
  }

  bounds(): Bounds {
    return { ...this._bounds };
  }

  get navgrid(): NavGrid {
    return this._navgrid;
  }
}
