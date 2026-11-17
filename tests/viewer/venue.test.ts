import { describe, it, expect } from 'vitest';
import * as THREE from 'three';
import { validateVenue, roomAt, namesFromRoom, roomTag, poiRoom, baseName, type Venue } from '../../viewer/src/venue/venue.js';
import { buildVenueGroup, wallNormal, wallShade } from '../../viewer/src/venue/venue_scene.js';
import { searchPois } from '../../viewer/src/nav/search.js';
import type { POI } from '../../viewer/src/contracts/types.js';

const ID = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];

function venue(): Venue {
  return {
    schema: 'venue/1',
    scene_id: 'scn_tworoomjoina',
    name: 'Test',
    rooms: [
      { key: 'k720', label: 'K-720', kind: 'scan', primary: true, placement: ID, footprint: [-2.9, -1.7, 2.9, 1.7], door: { x: -2.9, z: 0, width_m: 0.87, height_m: 1.77 } },
      { key: 'room2', label: 'Room 2', kind: 'stand_in', placement: ID, footprint: [-11.1, -0.9, -6.4, 0.9], door: { x: -6.4, z: 0, width_m: 0.88, height_m: 2 } },
    ],
    corridor: { path: [[-2.9, 0], [-6.4, 0]], width_m: 1.5, height_m: 3 },
    geometry: {
      corridor: {
        floors: [[-6.1, -0.75, -3.1, 0.75]],
        ceilings: [[-6.1, -0.75, -3.1, 0.75, 3]],
        walls: [[-6.1, -0.75, -3.1, -0.75, 0, 3], [-3.1, 0.75, -6.1, 0.75, 0, 3]],
        height_m: 3,
      },
      stand_ins: [{ key: 'room2', label: 'Room 2', floors: [[-11.1, -0.9, -6.4, 0.9]], walls: [[-11.1, 0.9, -11.1, -0.9, 0, 3.04]], height_m: 3.04, label_at: [-8.7, 2.4, 0] }],
    },
  };
}

function poi(name: string, room?: string, extra: Partial<POI> = {}): POI {
  return {
    schema_version: 1,
    poi_id: `poi_${name.toLowerCase().replace(/[^a-z]/g, '').padEnd(12, 'a').slice(0, 12)}`,
    scene_id: 'scn_tworoomjoina',
    name,
    category: 'furniture',
    position: { x: 0, y: 1.2, z: 0 },
    ...(room ? { metadata: { room } } : {}),
    ...extra,
  };
}

describe('venue file', () => {
  it('accepts a good venue and rejects a wrong scene or broken geometry', () => {
    expect(validateVenue(venue(), 'scn_tworoomjoina')).toEqual([]);
    expect(validateVenue(venue(), 'scn_other0000000').join()).toMatch(/does not match/);
    const bad = venue() as unknown as { geometry: { corridor: { walls: unknown[] } } };
    bad.geometry.corridor.walls = [[1, 2, 3]];
    expect(validateVenue(bad, 'scn_tworoomjoina').join()).toMatch(/walls/);
    expect(validateVenue(null, 'x')).toEqual(['venue.json must be an object']);
  });

  it('a second scanned room needs its splats and transform', () => {
    const v = venue();
    v.rooms[1] = { ...v.rooms[1], kind: 'scan' };
    expect(validateVenue(v, 'scn_tworoomjoina').join()).toMatch(/world_from_splat/);
  });

  it('finds the room under a point; the corridor is in no room', () => {
    expect(roomAt(venue(), 0, 0)?.key).toBe('k720');
    expect(roomAt(venue(), -9, 0)?.key).toBe('room2');
    expect(roomAt(venue(), -4.5, 0)).toBeNull();
  });
});

describe('place names by room', () => {
  const list = [poi('Bunk 1', 'K-720'), poi('Door', 'Room 2'), poi('Room 2', 'Room 2'), poi('K-720', 'K-720'), poi('Lamp')];

  it('keeps names in the room you are in and prefixes the other room', () => {
    const inK = namesFromRoom(list, 'K-720').map(p => p.name);
    expect(inK).toEqual(['Bunk 1', 'Room2_Door', 'Room 2', 'K-720', 'Lamp']);
    const inR2 = namesFromRoom(list, 'Room 2').map(p => p.name);
    expect(inR2).toEqual(['K720_Bunk 1', 'Door', 'Room 2', 'K-720', 'Lamp']);
  });

  it('keeps the real name searchable and for the minimap letter', () => {
    const [bunk] = namesFromRoom(list, 'Room 2');
    expect(bunk.aliases).toContain('Bunk 1');
    expect(baseName(bunk)).toBe('Bunk 1');
    expect(poiRoom(bunk)).toBe('K-720');
    expect(searchPois(namesFromRoom(list, 'Room 2'), 'bunk')[0].poi.name).toBe('K720_Bunk 1');
    expect(roomTag('K-720')).toBe('K720');
  });

  it('search narrows by room name', () => {
    const two = [poi('Door', 'K-720'), poi('Door', 'Room 2', { poi_id: 'poi_doorroomtwoa' })];
    expect(searchPois(two, 'door room 2')[0].poi.metadata?.room).toBe('Room 2');
    expect(searchPois(two, 'k720 door')[0].poi.metadata?.room).toBe('K-720');
  });
});

describe('venue geometry', () => {
  it('builds the corridor and stand-in as a few meshes', () => {
    const g = buildVenueGroup(venue());
    expect(g.getObjectByName('corridor-walls')).toBeInstanceOf(THREE.Mesh);
    const walls = g.getObjectByName('corridor-walls') as THREE.Mesh;
    expect(walls.geometry.getAttribute('position').count).toBe(12); // 2 walls x 2 triangles
    expect(g.getObjectByName('stand-in-room2')).toBeTruthy();
    const floor = g.getObjectByName('corridor-floor') as THREE.Mesh;
    floor.geometry.computeVertexNormals();
    expect(floor.geometry.getAttribute('normal').getY(0)).toBeCloseTo(1); // faces up
  });

  it('wall normals point into the open side and shade by direction', () => {
    const w: [number, number, number, number, number, number] = [-6.1, -0.75, -3.1, -0.75, 0, 3]; // south wall, open side north (+z)
    expect(wallNormal(w)).toEqual({ x: -0, z: 1 });
    const s = wallShade(w);
    expect(s).toBeGreaterThan(0.72);
    expect(s).toBeLessThanOrEqual(1);
  });
});
