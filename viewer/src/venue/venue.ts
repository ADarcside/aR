/**
 * Namma Space: venue file (venue.json next to the manifest, optional)
 * Written by pipeline/venue.py when two rooms are joined through a generated corridor. The manifest
 * already carries the combined grid, tags and bounds, so the viewer only needs this file for what it
 * draws on top of the first room's splats: the other rooms' splats (placed at load time, files never
 * rewritten), stand-in boxes for rooms not trained yet, and the corridor walls, floor and ceiling.
 * No file (or a broken one) means a plain one-room scene, exactly as before.
 */

import type { Asset, Mat4 } from '../contracts/types.js';

/** [x0, z0, x1, z1] floor rectangle, optionally followed by its height y (ceilings) */
export type VenueRect = [number, number, number, number] | [number, number, number, number, number];
/** [ax, az, bx, bz, y0, y1]: a wall quad from a to b, facing the open side on the left of a -> b */
export type VenueWall = [number, number, number, number, number, number];

export interface VenueRoom {
  key: string;
  label: string;
  kind: 'scan' | 'stand_in';
  placement: Mat4;
  door: { x: number; z: number; width_m: number; height_m: number };
  /** Floor rectangle in the venue frame: [minX, minZ, maxX, maxZ] */
  footprint: [number, number, number, number];
  /** The first room: its splats are the manifest's own */
  primary?: boolean;
  /** Other scanned rooms: their splat files and the world_from_splat that already includes the placement */
  world_from_splat?: Mat4;
  splats?: { full?: Asset; lite?: Asset };
}

export interface VenueStandIn {
  key: string;
  label: string;
  floors: VenueRect[];
  walls: VenueWall[];
  height_m: number;
  label_at: [number, number, number];
}

export interface Venue {
  schema: 'venue/1';
  scene_id: string;
  name: string;
  rooms: VenueRoom[];
  corridor: { path: [number, number][]; width_m: number; height_m: number };
  geometry: {
    corridor: { floors: VenueRect[]; ceilings: VenueRect[]; walls: VenueWall[]; height_m: number };
    stand_ins: VenueStandIn[];
    /** Corridor balcony: floor outside the wall, railing (grill) edges, and the view it looks out on */
    balcony?: {
      floors: VenueRect[];
      rails: VenueWall[];
      rail_m: number;
      view: { kind: string; edge: [number, number]; facing: [number, number]; ground_y: number };
    };
    /** Posters on the wall facing the balcony and potted plants (decorative) */
    decor?: { posters: VenuePoster[]; plants: { x: number; z: number; r: number }[] };
  };
}

export interface VenuePoster {
  kind: string;
  x: number;
  y: number;
  z: number;
  w: number;
  h: number;
  facing: [number, number];
}

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);
const isNums = (v: unknown, n: number[]): boolean =>
  Array.isArray(v) && n.includes(v.length) && v.every(x => typeof x === 'number' && Number.isFinite(x));

/** Problems with a parsed venue.json (empty when it is usable). */
export function validateVenue(data: unknown, sceneId: string): string[] {
  const errs: string[] = [];
  if (!isObj(data)) return ['venue.json must be an object'];
  if (data.schema !== 'venue/1') errs.push('schema must be venue/1');
  if (data.scene_id !== sceneId) errs.push(`scene_id ${String(data.scene_id)} does not match the manifest (${sceneId})`);
  if (!Array.isArray(data.rooms) || data.rooms.length < 2) errs.push('rooms must list at least two rooms');
  else {
    data.rooms.forEach((r, i) => {
      if (!isObj(r) || typeof r.key !== 'string' || typeof r.label !== 'string') errs.push(`rooms[${i}] needs key and label`);
      else {
        if (r.kind !== 'scan' && r.kind !== 'stand_in') errs.push(`rooms[${i}].kind must be scan or stand_in`);
        if (!isNums(r.placement, [16])) errs.push(`rooms[${i}].placement must be 16 numbers`);
        if (!isNums(r.footprint, [4])) errs.push(`rooms[${i}].footprint must be [minX, minZ, maxX, maxZ]`);
        if (r.kind === 'scan' && !r.primary) {
          if (!isNums(r.world_from_splat, [16])) errs.push(`rooms[${i}].world_from_splat must be 16 numbers`);
          if (!isObj(r.splats) || !(isObj(r.splats.full) || isObj(r.splats.lite))) errs.push(`rooms[${i}].splats needs full or lite`);
        }
      }
    });
  }
  const g = isObj(data.geometry) ? data.geometry : null;
  const c = g && isObj(g.corridor) ? g.corridor : null;
  if (!c) errs.push('geometry.corridor is missing');
  else {
    if (!Array.isArray(c.floors) || !c.floors.every(f => isNums(f, [4]))) errs.push('geometry.corridor.floors must be [x0, z0, x1, z1] lists');
    if (!Array.isArray(c.ceilings) || !c.ceilings.every(f => isNums(f, [5]))) errs.push('geometry.corridor.ceilings must be [x0, z0, x1, z1, y] lists');
    if (!Array.isArray(c.walls) || !c.walls.every(w => isNums(w, [6]))) errs.push('geometry.corridor.walls must be [ax, az, bx, bz, y0, y1] lists');
  }
  const b = g && isObj(g.balcony) ? g.balcony : null;
  if (g && g.balcony !== undefined) {
    const v = b && isObj(b.view) ? b.view : null;
    if (!b || !Array.isArray(b.rails) || !b.rails.every(w => isNums(w, [6])) || !Array.isArray(b.floors) || !v || typeof v.kind !== 'string' || !isNums(v.edge, [2]) || !isNums(v.facing, [2])) {
      errs.push('geometry.balcony needs floors, rails and a view (kind, edge, facing)');
    }
  }
  if (g && !Array.isArray(g.stand_ins)) errs.push('geometry.stand_ins must be a list');
  else if (g) {
    (g.stand_ins as unknown[]).forEach((s, i) => {
      if (!isObj(s) || !Array.isArray(s.walls) || !s.walls.every(w => isNums(w, [6])) || !Array.isArray(s.floors) || !isNums(s.label_at, [3])) {
        errs.push(`geometry.stand_ins[${i}] needs floors, walls and label_at`);
      }
    });
  }
  return errs;
}

/** Fetches venue.json beside the manifest; null when there is none or it can't be used (warned). */
export async function fetchVenue(url: string, sceneId: string): Promise<Venue | null> {
  try {
    const res = await fetch(url, { cache: 'no-cache' });
    if (!res.ok) return null;
    const text = await res.text();
    if (text.trimStart().startsWith('<')) return null; // dev servers answer missing files with index.html
    const data: unknown = JSON.parse(text);
    const errs = validateVenue(data, sceneId);
    if (errs.length) {
      console.warn('[Viewer] venue.json ignored:', errs.join('; '));
      return null;
    }
    return data as Venue;
  } catch (err) {
    console.warn('[Viewer] venue.json could not be read:', err);
    return null;
  }
}

/** The room a place belongs to (set by the venue tool), or undefined in a one-room scene. */
export function poiRoom(poi: { metadata?: Record<string, unknown> }): string | undefined {
  const room = poi.metadata?.room;
  return typeof room === 'string' && room.trim() ? room : undefined;
}

/** The room whose floor contains (x, z), or null (corridor, doorway, outside). */
export function roomAt(venue: Venue, x: number, z: number): VenueRoom | null {
  for (const room of venue.rooms) {
    const [x0, z0, x1, z1] = room.footprint;
    if (x >= x0 && x <= x1 && z >= z0 && z <= z1) return room;
  }
  return null;
}

/** "K-720" -> "K720", "Room 2" -> "Room2": the prefix for another room's places */
export function roomTag(label: string): string {
  return label.replace(/[^A-Za-z0-9]+/g, '');
}

const squash = (s: string): string => s.toLowerCase().replace(/[^a-z0-9]+/g, '');

/**
 * Place names as a visitor in `here` sees them: places in this room keep their names, places in
 * another room read "Room2_Bed" style. A place named after its own room ("Room 2") stays as it is.
 * The real name stays searchable as an alias. Places without a room (one-room scenes) are unchanged.
 */
export function namesFromRoom<T extends { name: string; aliases?: string[]; metadata?: Record<string, unknown> }>(
  pois: T[],
  here: string | null
): T[] {
  return pois.map(p => {
    const room = poiRoom(p);
    if (!room || room === here || squash(p.name).startsWith(squash(room))) return p;
    return { ...p, name: `${roomTag(room)}_${p.name}`, aliases: [...(p.aliases ?? []), p.name], metadata: { ...p.metadata, base_name: p.name } };
  });
}

/** The place's own name without another room's prefix (the minimap's dot letter uses it). */
export function baseName(poi: { name: string; metadata?: Record<string, unknown> }): string {
  const b = poi.metadata?.base_name;
  return typeof b === 'string' && b ? b : poi.name;
}
