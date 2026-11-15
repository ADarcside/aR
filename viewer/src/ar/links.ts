/**
 * Namma Space AR: links between the AR page and the normal viewer.
 *   ar.html?scene=<scene id>&to=<place id>   opens AR for that room (going to that place)
 * Exit goes back to the viewer page next to ar.html with the same room and place, so the visitor
 * lands where they left. Pure functions, unit tested.
 */

/** Link parameters the two pages share; everything else stays behind */
const KEEP_PARAMS = ['scene', 'to', 'from'];

/** The normal viewer's address for this AR page address, keeping only scene, to and from. */
export function viewerUrlFromAr(href: string): string {
  const u = new URL(href);
  // ar.html, or "ar" where the host serves pages without the extension
  u.pathname = u.pathname.replace(/\/ar(\.html)?$/, '/');
  const kept = new URLSearchParams();
  for (const p of KEEP_PARAMS) {
    const v = u.searchParams.get(p);
    if (v) kept.set(p, v);
  }
  u.search = kept.toString();
  u.hash = '';
  return u.toString();
}

/** The place the AR page was opened for (?to=), or null */
export function arTarget(href: string): string | null {
  return new URL(href).searchParams.get('to')?.trim() || null;
}
