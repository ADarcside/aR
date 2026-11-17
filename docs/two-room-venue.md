# Two rooms joined by a corridor

The rooms are captured and trained separately, then joined in one scene with a generated corridor
between their doors. Nothing is captured for the corridor, and no splat file is rewritten.

## Make the joined scene

1. Put the first room's published scene in `viewer/public/scn_hostelroomac/` (K-720, copied from
   namma-space `round2/scn_hostelroomac/`).
2. Run:
   ```
   python -m pipeline.venue compose pipeline/config/venues/k720-room2.json --out viewer/public/scn_tworoomjoina
   ```
3. Open `http://localhost:5173/?scene=scn_tworoomjoina` (`npm run dev` in `viewer/`).
   `?venue=off` shows the joined grid and tags without the corridor drawing.

The output folder has the usual `manifest.json`, `grid.json`, `pois.json`, the first room's splats,
and `venue.json`: the other rooms' splats with their placement, plus the corridor and stand-in
geometry. `scripts/build_site.sh` copies `venue.json` with the scene.

## The venue config

`pipeline/config/venues/k720-room2.json`:

- `rooms[0]` is the first room. Its frame is the venue frame. It must be a scan (`scene_dir`).
- `rooms[1]` is either `stand_in` (a box of the measured size, until the scan is trained) or
  `scene_dir` (the trained scene).
- Each room's `door` is in that room's own frame: centre on the inner wall face (`x`, `z`), `out`
  pointing out of the room, plus the measured door width and height.
- `corridor.end` is where the second room's door goes in the venue frame, and `in` is the direction
  you walk to go into that room. The tool turns and moves the room to fit. `via` adds corner points.
- Tags listed under a room's `pois` are added in that room's frame (the stand-in has a few so search
  and routes can be tested).

Current layout (the rooms are in different hostels, so the corridor is made up): a short straight
corridor, the two doors facing each other. It is 3.0 m long between wall faces, 1.5 m wide (a usual
hostel corridor width), 3.0 m high (about Room 2's measured 3.04 m storey), with 0.23 m walls
(9-inch brick).

## Corridor balcony and decor

`corridor.balcony` adds a walk-out balcony: `leg` (which corridor leg), `at` (0 to 1 along it),
`toward` (the side it juts out on), `width_m` 2.0, `depth_m` 1.2, `rail_m` 1.0 (a waist-high grill
of vertical bars on the three open sides). It is walkable, routes can end there (search "Balcony"),
and the railing keeps walkers back like a wall.

`view` picks what the balcony looks out on. It is drawn in code (painted layers and cut-out animals,
people and birds that move a little), so there are no image files to download.
- Built: `jungle` (cartoon jungle, hills, river, mountains).
- Future work: `beach`, `mountains`, `prp` (VIT Vellore's PRP building, drawn from a couple of
  photos). To add one, write a view like `viewer/src/venue/views/jungle.ts`, register it in
  `views/index.ts` and in `BALCONY_VIEWS` in `pipeline/venue.py`.
- Future work (user, 17 Nov, decide later): a realistic view, one compressed 360° CC0 photo
  (about 400 KB, 250 KB on phones, loaded only near the corridor), optionally with light motion
  on top (a few birds). A photo can't have walking animals; real moving animals would need video or
  3D models, too heavy. Note: Poly Haven is blocked from the cloud sessions, so the photo would
  have to come from the user's laptop.

`corridor.decor` hangs posters on the wall facing the balcony (`namma-space`, `map`, `team`; painters
in `viewer/src/venue/decor.ts`) and puts potted plants at the balcony's outer corners and by the
doors (`"plants": false` to drop them). Plants block walking where they stand.

## When Room 2's model arrives

1. Put its published scene in `viewer/public/<room2 scene id>/`.
2. In the config, replace Room 2's `stand_in` and `pois` with `"scene_dir": "../../../viewer/public/<room2 scene id>"`.
3. Find Room 2's door in its own frame: the door tag, or the door corners in the viewer
   (Tag mode shows the position under the cursor). Set `door.x`, `door.z` and `door.out`.
4. Re-run the compose command. Tag Room 2 in its own scene first, so its tags come across.

## In the viewer

- Places in the room you are in show their own names. Places in the other room read
  `K720_Bunk 1` or `Room2_Door`, and they swap when you walk into the other room (the corridor keeps
  the last room). Tag mode always shows the real names. Search finds either form, and the room
  shows next to the category ("study · K-720").
- Move furniture (Rearrange) is off in a joined venue for now.
- K-720's scan shows its door as it was filmed, so walking out means walking through that picture.
