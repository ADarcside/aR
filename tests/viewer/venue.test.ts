import { describe, it, expect } from 'vitest';
import * as THREE from 'three';
import { validateVenue, roomAt, namesFromRoom, roomTag, poiRoom, baseName, type Venue } from '../../viewer/src/venue/venue.js';
import { buildVenueGroup, wallNormal, wallShade } from '../../viewer/src/venue/venue_scene.js';
import { grillPieces, POSTERS, bakeShade } from '../../viewer/src/venue/decor.js';
import { BALCONY_VIEWS } from '../../viewer/src/venue/views/index.js';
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

describe('corridor balcony and decor', () => {
  const withBalcony = (): Venue => {
    const v = venue();
    v.geometry.balcony = {
      floors: [[-5.6, 0.95, -3.6, 2.15]],
      rails: [[-5.6, 2.15, -5.6, 0.95, 0, 1], [-3.6, 0.95, -3.6, 2.15, 0, 1], [-3.6, 2.15, -5.6, 2.15, 0, 1]],
      rail_m: 1,
      view: { kind: 'jungle', edge: [-4.6, 2.15], facing: [0, 1], ground_y: -6 },
    };
    v.geometry.decor = { posters: [{ kind: 'map', x: -4.6, y: 1.55, z: -0.74, w: 0.6, h: 0.85, facing: [0, 1] }], plants: [{ x: -3.9, z: 1.85, r: 0.2 }] };
    return v;
  };

  it('accepts a balcony and rejects one without a view', () => {
    expect(validateVenue(withBalcony(), 'scn_tworoomjoina')).toEqual([]);
    const bad = withBalcony() as unknown as { geometry: { balcony: { view?: unknown } } };
    delete bad.geometry.balcony.view;
    expect(validateVenue(bad, 'scn_tworoomjoina').join()).toMatch(/balcony/);
  });

  it('grill: top and bottom rail plus bars about every 11 cm, waist high', () => {
    const pieces = grillPieces([[0, 0, 2, 0, 0, 1]], 1);
    // 2 rails + bars at 0, 0.11, ... 2.0 (19 gaps -> 19 or 20 bars incl. both ends)
    expect(pieces.length).toBeGreaterThanOrEqual(20);
    const pos = new THREE.Vector3(), q = new THREE.Quaternion(), sc = new THREE.Vector3();
    pieces[0].decompose(pos, q, sc);
    expect(pos.y).toBeCloseTo(1); // top rail at the railing height
    expect(sc.x).toBeGreaterThan(2);
  });

  it('has the jungle view and the three posters; more views can be added by name', () => {
    expect(Object.keys(BALCONY_VIEWS)).toEqual(['jungle']);
    expect(Object.keys(POSTERS).sort()).toEqual(['map', 'namma-space', 'team']);
  });

  it('builds the balcony into the venue group with an update hook', () => {
    const g = buildVenueGroup(withBalcony());
    expect(g.getObjectByName('balcony-grill')).toBeInstanceOf(THREE.InstancedMesh);
    expect(g.getObjectByName('balcony-view-jungle')).toBeTruthy();
    expect(g.getObjectByName('plant')).toBeTruthy();
    expect(typeof g.userData.update).toBe('function');
    expect(() => (g.userData.update as (t: number) => void)(1.5)).not.toThrow();
  });

  it('bakes brighter colour on faces towards the light', () => {
    const geo = bakeShade(new THREE.BoxGeometry(1, 1, 1), new THREE.Color(1, 1, 1));
    const col = geo.getAttribute('color');
    const nrm = geo.getAttribute('normal');
    let top = 0, bottom = 0;
    for (let i = 0; i < col.count; i++) {
      if (nrm.getY(i) > 0.9) top = col.getX(i);
      if (nrm.getY(i) < -0.9) bottom = col.getX(i);
    }
    expect(top).toBeGreaterThan(bottom);
  });
});
