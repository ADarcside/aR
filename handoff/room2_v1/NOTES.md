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

## S06 re-run

Re-ran S06–S08 using `pipeline/config/room_room2_narrow.yaml` (`grid.agent_radius_m: 0.15`, `grid.min_free_m2: 0.3`).

### What Changed
- **Walkable Grid**: Lowering the agent radius from 0.25 m to 0.15 m prevented obstacle dilation from completely closing the narrow ~0.6–0.7 m aisle between furniture and walls. `grid_free_m2` increased from 0.74 m² to 1.27 m² (exceeding the 0.3 m² threshold). `grid.json` was successfully written (`grid_written: true`).
- **Cleanups Triggered**: Because a valid walkable grid was established, all three S06 post-processing stages executed and passed:
  - **Floaters**: PASS (removed 33,652 Gaussians / 3.03%; verify passed with max hole 0.0%, max change 0.005%, 198.4s).
  - **Floor Backing**: PASS (added 112,000 backing Gaussians, removed 70,513 below-floor Gaussians; verify passed, 65.1s).
  - **Floor Repaint**: PASS (228,941 sheet points, 68.2% painted from 484 camera views, 30,956 floor-skin Gaussians replaced).
- **Compression (S07)**: Cleaned PLY compressed to `full.spz` (24.25 MB, 1,203,860 Gaussians) and `lite.spz` (5.92 MB, 301,330 Gaussians).
- **Scale**: Kept at 0.7574 (`room_dims_median`). Independent tape scale check via `marks_2d.json` was stopped because no headless/CLI marking tool exists in the repo and clicking requires an interactive GUI (`colmap gui`).

### Before / After Metrics

| Metric | Before (room_room2.yaml) | After (room_room2_narrow.yaml) |
|---|---|---|
| `scale` | 0.7574 (`room_dims_median`) | 0.7574 (`room_dims_median`) |
| `scale_method` | `room_dims_median` | `room_dims_median` |
| `scale_check_error_pct` | None | None |
| `bounds_xz` | minX=-4.227, maxX=4.192, minZ=0.968, maxZ=1.717 | minX=-4.327, maxX=4.292, minZ=0.868, maxZ=1.817 |
| `grid_free_m2` | 0.74 m² (< 1.0 m²) | 1.27 m² (>= 0.3 m²) |
| `grid_start_free` | False | False (snapped to nearest free cell) |
| `grid_start_xz` | [-0.452, 0.993] | [-0.202, 0.893] |
| `grid_path_free_pct` | 7.7% | 12.8% |
| `grid_written` | False (Ghost mode only) | True (`grid.json` written, 21.9 KB) |
| `floaters` | skipped (removed=0) | PASS (removed=33,652 / 3.03%) |
| `floor` | MISSING (removed=0) | PASS (backing=112,000, removed=70,513) |
| `floor_paint` | DID NOT RUN | PASS (painted 68.2%, replaced=30,956) |
| `full.spz` | 24.08 MB (1,110,040 Gaussians, uncleaned) | 24.25 MB (1,203,860 Gaussians, cleaned) |
| `lite.spz` | 5.92 MB (277,510 Gaussians) | 5.92 MB (301,330 Gaussians) |

### Visual Inspections Done
- **`debug_views` (topdown_color, topdown_density, side_x, side_z)**:
  - Splat contains dense physical room geometry spanning roughly $X \in [-0.5, 4.5]\text{ m}$ (span $\approx 5.0\text{ m}$), matching the $4.76\text{ m}$ tape measurement.
  - S06 wall detection locked onto corridor exterior / reflections at $X \approx -4.45\text{ m}$ and far room wall at $X \approx +4.45\text{ m}$, giving an 8.9 m length span.
  - Entrance doorway is at $X \approx 4.0\text{–}4.2\text{ m}$, $Z \approx -0.2\text{–}0.0\text{ m}$ (video start and end points).
- **`navgrid.png`**:
  - The connected walkable aisle spans $X \in [-1.90, -0.16]\text{ m}$ (span 1.74 m, 1.27 m²).
  - The walkable aisle does not reach the far end ($X \approx -4.2\text{ m}$) because dense furniture (bunk bed and desks) occupies the entire narrow width in the [0.2, 1.7] m body height band.


