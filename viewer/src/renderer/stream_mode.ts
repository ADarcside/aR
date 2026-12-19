/**
 * Experimental streaming switches. Everything here is OFF unless asked for.
 *   ?lod=1     Spark builds a level-of-detail tree from the normal full.spz (no build step, no lite step)
 *   ?stream=1  Spark pages in chunked .rad files from <scene>/stream/ (made by scripts/build_stream.sh);
 *              falls back to the normal path when the files are missing
 *   VITE_STREAM=1 (build time, test builds only) makes ?stream=1 the default; ?stream=0 turns it off again
 *   ?lodscale=0.5..2  detail multiplier for either mode (tuning only)
 */
export type StreamMode = 'off' | 'lod' | 'stream';

/** Chunked LOD file next to the manifest: build-lod names the header after its input (full.spz -> full-lod.rad) */
export const STREAM_FOLDER = 'stream';
export const STREAM_HEADER = 'full-lod.rad';

export function parseStreamMode(search: string, envDefault?: string): StreamMode {
  const p = new URLSearchParams(search);
  const stream = p.get('stream');
  const lod = p.get('lod');
  if (stream === '1') return 'stream';
  if (stream === '0') return lod === '1' ? 'lod' : 'off';
  if (lod === '1') return 'lod';
  return envDefault === '1' ? 'stream' : 'off';
}

/** ?lodscale, clamped to 0.5..2; null when absent or not a number */
export function parseLodScale(search: string): number | null {
  const raw = new URLSearchParams(search).get('lodscale');
  if (raw === null) return null;
  const v = Number(raw);
  return Number.isFinite(v) ? Math.min(2, Math.max(0.5, v)) : null;
}
