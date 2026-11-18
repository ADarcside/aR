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

## S06 bounds from measured box (Brief 28)

Re-ran S06–S08 using `pipeline/config/room_room2_box.yaml` (`normalize.bounds_mode: measured_box`, `normalize.bounds_pad_m: 0.15`, `grid.agent_radius_m: 0.15`, `grid.min_free_m2: 0.3`).

### What Happened
- **Camera Path Center**: The world camera path `path_cams` spans from $X = -11.15\text{ m}$ (corridor outliers) to $X = +8.88\text{ m}$ (bulk $X \in [-4.11, 4.29]$). Computing the center along length placed the $4.76\text{ m}$ box at $X \in [-3.514, 1.246]$, $Z \in [-0.988, 0.812]$.
- **Door Omission**: The entrance doorway sits at $X \in [3.6, 4.3]\text{ m}$, $Z \in [-0.3, 0.1]\text{ m}$. Because the box upper bound stopped at $X = 1.246\text{ m}$, the door was completely excluded from the grid bounds.
- **Corridor Leakage**: The box covered the corridor ($X < -0.5\text{ m}$), generating 4.84 m² of walkable floor in the corridor/exterior area.
- **Cleanups**:
  - **Floaters**: FAIL (verify gate caught changed max 7.338% vs 5.0% threshold due to corridor/room boundary contrast; candidate removal safely aborted and input PLY left unchanged).
  - **Floor Backing**: PASS (backing=107,310 Gaussians / 10.73 m², removed 123,399 below-floor Gaussians, hole max 0.0%, 287.5s).
  - **Floor Repaint**: PASS (218,700 sheet points, 95.7% painted from photos, 55,890 floor-skin Gaussians replaced).
- **Compression (S07)**: `full.spz` 22.14 MB (1,149,451 Gaussians), `lite.spz` 5.42 MB (287,438 Gaussians).

### Before / After Metrics Comparison

| Metric | Narrow Run (`b36e3cf`) | Measured Box (`room_room2_box.yaml`) | Target Criteria |
|---|---|---|---|
| `bounds_xz` | minX=-4.327, maxX=4.292<br>minZ=0.868, maxZ=1.817 | minX=-3.514, maxX=1.246<br>minZ=-0.988, maxZ=0.812 | Measured room box |
| `grid_free_m2` | 1.27 m² | 7.76 m² | $\ge 3.0\text{ m}²$ |
| `door_connected_area_m2` | 0.0 m² | 0.0 m² (door outside bounds) | $\ge 3.0\text{ m}²$ |
| `door_reached` | False (aisle: -1.90 to -0.16) | False (box maxX 1.25 < door 3.60) | True (within 0.5m of door) |
| `corridor_leakage_m2` | 0.0 m² | 4.84 m² ($X < -0.5\text{ m}$) | 0.0 m² |
| `grid_path_free_pct` | 12.8% | 87.1% | $\ge 50\%$ |
| `floaters` | PASS (33,652 removed) | FAIL (0 removed, verify 7.34%) | PASS |
| `floor` | PASS (70,513 removed) | PASS (123,399 removed) | PASS |
| `floor_paint` | PASS (68.2%) | PASS (95.7%) | PASS |
| `full.spz` | 24.25 MB | 22.14 MB | $\le 100\text{ MB}$ |
| `lite.spz` | 5.92 MB | 5.42 MB | $\le 30\text{ MB}$ |

### Evaluation Summary
Success criteria for Brief 28 were not fully met: while `grid_free_m2` and `grid_path_free_pct` passed, the door was excluded by the camera-path-centered box, corridor leakage occurred at $X < -0.5$, and floaters failed verification. Per Brief 28 instructions ("If not met, report the numbers and stop; do not keep lowering thresholds"), execution is stopped and numbers reported.



