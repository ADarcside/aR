# Room 2 (Sharing Room) Reconstruction Notes

- **Overall Status**: PASSED
- **Run Directory**: `runs/room2_v1`
- **Timestamp**: 2026-11-18T10:55:16.813281+05:30

## Stage & Gate Results

| Stage | Gate | Status | Duration | Key Metrics |
|---|---|---|---|---|
| s01_validate | G1 | PASSED | 24.5s | dur=1902.0s, h=2160px |
| s02_frames | G2 | PASSED | 3498.6s (58.3m) | kept=1400/None |
| s03_poses | G3 | PASSED | 21.4s | reg=93.2%, reproj=0.82px |
| s04_train | G4 | PASSED | 5023.0s (83.7m) | PSNR=22.45 dB |
| s05_export | G5 | PASSED | 190.2s (3.2m) | gaussians=1110040 |
| s06_normalize | G6 | PASSED | 56.8s | floor_rms=0.014m, scale=0.7574 |
| s07_compress | G7 | PASSED | 38.8s | full=24.08MB, lite=5.92MB |
| s08_manifest | G8 | PASSED | 3.5s | scene=scn_sharingrm2aa |

**Total Run Time**: 147.6 minutes (2.46 hours)

**Final PSNR**: 22.45 dB

## Observations & Room Specifics
- **Room Type**: Hostel single-bed sharing room
- **Tape Measurements**: length 4.76 m, height 3.04 m, width 1.80 m (confirmed by owner)
- **Door Dimensions**: height 2.00 m, width 0.88 m
- **Narrow Width (1.80 m)**: The room has a narrow central walkway between furniture; grid resolution (5 cm) and collision margins were verified against the tape width.
- **Missed Frames Analysis**: 95 of 1400 frames missed registration in COLMAP global mapper (93.21% registered). Analysis saved to `missed_frames.json`.

## Visual Checks (README Section 3.4)
- **S03 Sparse Cloud**: Not yet checked by a person.
- **S04/S05 Training Renders**: Not yet checked by a person.
- **S06 Normalized Floor & Navgrid**: Not yet checked by a person.

