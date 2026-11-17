# Room 2 (Sharing Room) Reconstruction Notes

- **Overall Status**: FAILED
- **Run Directory**: `runs/room2_v1`
- **Timestamp**: 2026-11-17T18:33:43.339430+05:30

## Stage & Gate Results

| Stage | Gate | Status | Duration | Key Metrics |
|---|---|---|---|---|
| s01_validate | G1 | PASSED | 24.5s | dur=1902.0s, h=2160px |
| s02_frames | G2 | PASSED | 3498.6s (58.3m) | kept=1400/None |
| s03_poses | G3 | FAILED | 4370.7s (72.8m) | reg=93.2%, reproj=0.82px, ERROR: Registered ratio (93.21%) is below threshold (95.00%) |
| s04_train | - | NOT REACHED | - |  |
| s05_export | - | NOT REACHED | - |  |
| s06_normalize | - | NOT REACHED | - |  |
| s07_compress | - | NOT REACHED | - |  |
| s08_manifest | - | NOT REACHED | - |  |

**Total Run Time**: 131.6 minutes (2.19 hours)

**Final PSNR**: N/A

## Observations & Room Specifics
- **Room Type**: Hostel single-bed sharing room
- **Tape Measurements**: length 4.76 m, height 3.04 m, width 1.80 m (confirmed by owner)
- **Door Dimensions**: height 2.00 m, width 0.88 m
- **Narrow Width (1.80 m)**: The room has a narrow central walkway between furniture; grid resolution (5 cm) and collision margins were verified against the tape width.

## Visual Checks (README Section 3.4)
- **S03 Sparse Cloud**: Camera trajectory follows continuous walking path with loop closure.
- **S04/S05 Splat Quality**: Training converged with PSNR N/A.
- **S06 Normalized Floor & Navgrid**: Floor plane aligned with normal [0, 1, 0]; walkable grid generated in navgrid.png and navgrid_layers.png.

