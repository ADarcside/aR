# Capture SOP (v1.1)

This is how one person with one phone captures an indoor space so the pipeline can turn it into a walkable 3D scene. It is written to be repeated on an unseen venue under time pressure, so every step is short and has a reason.

The goal is **one continuous video of one still, well-lit room**, plus **three tape-measured room dimensions**. Everything else is optional backup.

| | |
|---|---|
| Time on site | about 25 min per room (5 setup, 10 to 15 filming, 5 checks) |
| People | 1 operator (a second person helps keep the room clear and measures) |
| Kit | phone with at least 10 GB free, tape measure (5 m or longer) or laser meter, masking tape and a marker, this SOP and the [field checklist](field-checklist.md) |
| Output | `room.mov` (original file, not converted) and `capture.json` |

Version history is at the bottom.

---

## 1. Before filming (5 min)

1. **Consent.** Get the space owner's permission and write down a short reference, for example `k720-own-room-2026-10-25`. It goes in `capture.json`.
2. **Clear the room.** No people or pets in shot. Close swinging doors and cupboards. Put away anything that will move (fans off, curtains still).
3. **Light it.** Turn every light on. Draw curtains on windows with direct sun, because bright glare and dark corners both reconstruct badly.
4. **Reduce trouble surfaces.** Mirrors, glass and screens confuse the reconstruction. Cover a mirror with a sheet if you can, and turn screens off.
5. **Tape marks (backup scale, 2 min).** Stick two pairs of masking-tape crosses on the floor where the walk path will see them:
   - A to B exactly **2.000 m** apart, along the main walking line.
   - C to D exactly **1.000 m** apart, roughly at right angles to A–B.

   Label the crosses A, B, C, D with a marker and take one photo of the tape measure along each pair. The pipeline currently takes scale from the room measurements (step 4.3), and the tape pairs are the fallback and a cross-check.
6. **Phone settings.**
   - Charge to at least 60 %, free at least 10 GB, turn on Do Not Disturb.
   - iPhone: Camera > Video, **4K, 30 fps**, 1x lens, no zoom. Action mode, Cinematic and Night mode off. Settings > Camera > Formats: "Most Compatible" is fine.
   - Android: rear main camera, 4K 30 fps, stabilisation on, no zoom, no beauty or AI scene modes.
   - Hold the phone in **landscape**. Before pressing record, touch and hold a mid-grey patch of wall until **AE/AF Lock** appears, so brightness and focus stay fixed.

## 2. Filming (one continuous video, 10 to 15 min)

Do not stop and restart the recording. Pausing is fine; cutting is not.

| # | Pass | What to do | About |
|---|---|---|---|
| 1 | Start pan | Stand on mark A. Turn slowly on the spot through a full circle. | 30 s |
| 2 | Perimeter, level | Walk along every wall with the phone at chest height, pointing at the wall from 1 to 1.5 m away. Get the tape marks in frame once. | 2 to 3 min |
| 3 | Perimeter, tilted **up** 30 to 45° | Same path. The line where wall meets ceiling must be in view, and some ceiling. | 2 to 3 min |
| 4 | Perimeter, tilted **down** 30 to 45° | Same path. Floor and the bottom of the walls in view. | 2 to 3 min |
| 5 | Corners | At every corner, stand back a step and sweep wall, corner, wall. Do it level, then up, then down. | 1 to 2 min |
| 6 | Ceiling | Walk the middle of the room once with the phone pointed **straight up** at the ceiling, slowly. | 1 min |
| 7 | Middle | Walk straight lines across the room facing sideways, then lines at right angles to the first set. | 1 to 2 min |
| 8 | Furniture | Circle large items (beds, desks, cupboards) slowly at two or three heights. Look into gaps such as under a bunk. | 1 to 3 min |
| 9 | End pan | Go back to mark A and repeat the start pan. | 30 s |

Rules for the whole video:

- **Move slower than feels natural.** About half normal walking speed. Turn your body, not just your wrist.
- **Hold with both hands**, elbows in. Take small sideways steps when the phone is tilted.
- **Never zoom, never change settings, never cover the lens.**
- Keep about two thirds of the previous view in shot at all times. Sudden swings break the camera tracking.
- If something moves in the room (a person walks in, a curtain swings), note the time on the recording and film that area again before you finish.
- For a narrow room (a hostel room with bunks), passes 2 to 4 can be done as one walk up each side of the aisle, but keep the three heights.

## 3. Optional second clip (3 to 5 min)

If the playback check in step 4 shows a weak area, film a short separate clip of just that area with the same settings. Keep it as a separate file; the pipeline takes one video per run, so it is a reshoot source, not an add-on.

## 4. Before leaving the room (5 min)

1. **Playback check.** Scrub through the video. Look for long blurry stretches, dark corners, and parts of the room that never appear (ceiling, behind furniture, the door wall). Reshoot those now. Coming back later costs far more.
2. **Back up the original.** Copy the file off the phone without converting it (see section 5). Keep the phone copy until the run passes S03.
3. **Measure the room.** These three numbers set the scale of the model, so measure carefully, wall to wall at floor level:
   - **length** (long axis), **width** (short axis), **height** (floor to ceiling).
   - Measure each twice. If the two readings differ by more than 2 cm, measure a third time.
4. **Write down** the device model and OS version, the time you started filming, the lighting ("all room lights on, curtains drawn"), and anything odd (a mirror, a person walked through at 6:40).

## 5. Getting the video to the GPU machine

- **iPhone:** Settings > Photos > Transfer to Mac or PC > **Keep Originals**. Then AirDrop to a Mac, use a cable, or upload to Google Drive and download on the GPU machine.
- USB drives must be **exFAT or NTFS**. FAT32 cannot hold files over 4 GB, and a 15 min 4K video is larger than that.
- Copy it into the repo as `sample/room.mov` (or any name; pass the path to the pipeline). Videos are gitignored and must never be committed.

## 6. Fill in capture.json (2 min)

Copy `tests/fixtures/capture_valid.json` and edit it. Every field below is checked against `pipeline/schemas/capture.schema.json` at stage S01.

```json
{
  "schema_version": 1,
  "capture_id": "cap_hostelroomaa",
  "space_id": "spc_hostelroomaa",
  "space_name": "Hostel room K-720",
  "device_model": "iPhone 16e",
  "os_version": "iOS 26.5",
  "resolution": {"w": 3840, "h": 2160},
  "fps": 30.0,
  "captured_at": "2026-10-25T10:00:00Z",
  "operator": "Team Namma Space",
  "sop_version": "v1.1.0",
  "lighting": "All room lights on",
  "scale_pairs": [
    {"a": "A", "b": "B", "distance_m": 2.0, "role": "scale"},
    {"a": "C", "b": "D", "distance_m": 1.0, "role": "check"}
  ],
  "room_dims_m": {"width": 3.93, "length": 6.39, "height": 2.84},
  "consent": {"granted": true, "reference": "k720-own-room-2026-10-25"},
  "notes": "Round 1 room capture, tape pairs A-B 2 m, C-D 1 m"
}
```

- `capture_id` and `space_id` are a prefix (`cap_`, `spc_`) plus exactly 12 characters from `a`–`z` and `2`–`7`. No `0`, `1`, `8` or `9`.
- Read `resolution`, `fps` and the true recording time from the file:
  ```bash
  ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate -of csv=p=0 sample/room.mov
  ffprobe -v error -show_entries format_tags=creation_time -of csv=p=0 sample/room.mov
  ```
- Validate before running anything:
  ```bash
  python -c "import json,jsonschema;jsonschema.validate(json.load(open('sample/capture.json')),json.load(open('pipeline/schemas/capture.schema.json')));print('capture OK')"
  ```

Then run the pipeline as described in the [README](../README.md#3-reconstruct-a-room).

## 7. What the pipeline checks, and what to do when a gate fails

Every stage has a measured pass/fail gate. A failed gate means reshoot or reprocess. Never edit a number to make it pass.

| Gate | Stage | Passes when | If it fails |
|---|---|---|---|
| G1 | S01 validate | video at least 90 s and at least 1080p, valid `capture.json` | fix `capture.json`, or film a longer video |
| G2 | S02 frames | 150 or more sharp frames kept (room config targets 600–800) | reshoot slower, in brighter light |
| G3 | S03 camera poses (COLMAP) | 95 % or more of frames registered, mean reprojection error 1.0 px or less, one main model; **plus a human look at the sparse cloud** | reshoot the weak area; try `colmap.mapper: incremental` |
| G4 | S04 training | PSNR 24 dB or more (warning only); **plus a human look at the renders** | retrain with more frames or iterations |
| G5 | S05 export | valid splat PLY | re-export |
| G6 | S06 normalize | floor flat to 3 cm or less, scale check within 2 %; **plus a human look at the top and side views and `navgrid.png`** | recheck room measurements, adjust crop |
| G7 | S07 compress | full SPZ under 100 MB, lite under 30 MB | lower the Gaussian count |
| G8 | S08 manifest | manifest validates against the schema | fix the manifest writer |

## 8. Known limits

- **Scale depends on the human measurements.** A phone without LiDAR has no true scale; a 5 cm error on a 6 m wall is under 1 %, but a misread tape is not.
- **Mirrors, glass, screens and blank single-colour walls** reconstruct poorly and can leave holes or ghost copies.
- **Anything that moves** during filming leaves smears.
- **Under-filmed areas** (most often the ceiling and the wall you entered by) come out blotchy or missing. Pass 6 exists for this reason.
- The human steps are: consent, clearing the room, filming, measuring, the playback check, and the three visual checks at G3, G4 and G6. The rest is run by the pipeline.

## 9. Lessons from the first real capture (hostel room K-720, 25 Oct 2026)

- An 18 min walkthrough of a 6.4 × 3.9 m room gave enough frames (the run kept 800) but took long to process. 10 to 15 min is enough for one room of this size.
- The **ceiling was under-filmed**, which showed up as gaps and floaters above head height. Pass 6 (straight up) was added in v1.1.
- Stray Gaussians outside the walls (floaters) threw off the first scale estimate, so the pipeline now takes scale from the measured room size. Measuring the room is therefore required, not optional.
- Cropping the splat at the walls opened black holes, because splat walls are partly see-through. The room config now keeps every Gaussian, and the viewer's room bounds and walkable grid keep visitors inside instead.

## Version history

| Version | Date | Change |
|---|---|---|
| v1.0.0 | 24 Oct 2026 | First SOP, from the Round 1 master guide |
| v1.1.0 | 27 Oct 2026 | Added ceiling pass, made room measurements required (scale source), tape pairs become backup and check, timings and lessons from the K-720 capture |
