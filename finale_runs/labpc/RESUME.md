# Lab PC jobs (16 Dec 2026, written 23:10 IST). Resume by hand if Claude is gone.

Env for every command: `. ~/ns_env.sh; export PATH=$PATH:$HOME/aR/notebooks/ns-env/bin; cd ~/aR`
Disk stop line: 8 GB free (`df -h /`). Nothing here is published; publish only with the owner's yes.

## 1. New hall IMG_2685, fully automatic route  (runs/aud2)
- Video `runs/aud2/IMG_2685.MOV`, frames `runs/aud2/frames` (1,800), COLMAP db `runs/aud2/colmap.db`.
- Running: `runs/aud2/vt_chain.sh` (vocab-tree matching DONE, lookalike filter DONE, incremental mapper RUNNING -> `runs/aud2/colmap/sparse_vt/<n>`). Log `runs/aud2/vt_chain.log` ends with `VT_DONE`.
- Re-run mapper only: `colmap mapper --database_path runs/aud2/colmap.db --image_path runs/aud2/frames --output_path runs/aud2/colmap/sparse_vt`
- Then CHECK before training: largest model under sparse_vt; top-down must fit 16.05 x 9.72 m and position-vs-time must show no ~1 m row jumps.
- If good: move the largest model to `runs/aud2/colmap/sparse/0`, then
  `python -m pipeline.finale runs/aud2/IMG_2685.MOV runs/aud2/capture.json aud2 --run-dir runs/aud2 --config runs/aud2/aud2.yaml --max-width 1600 --no-preview`
  (aud2.yaml has colmap.reuse_existing: true, so S03 keeps the model). Scale: crocs A-B 5.73 / C-D 1.28 via `python -m pipeline.tools.marks add ...` in runs/aud2/train_full before S06, or room dims.

## 2. Safety-net hall (old 3-clip capture, workstation v4 solve)  (runs/aud_lab/r5)
- Trained already (30k, densify 0.0008, PSNR 19.9 on its held-out set). S06-S08 RUNNING: log `runs/aud_lab/r5b.log` ends with `EXIT 0`.
- Re-run: `cd ~/aR/runs/aud_lab && STAGES=s06,s06x,s07,s08 ./go_r5.sh`  (config `lab_r5.yaml`, pinned to `v4in/hall_pin.json`)
- Output: `runs/aud_lab/r5/publish/` (spz, manifest), `navgrid.json`.

## 3. Corridor rebuild  (runs/corr) — keep in the queue (owner's rule)
- Joined video `runs/corr/corridor.mov` (599 s), capture `runs/corr/capture.json` (L 19.74, W 13.52, H 3.55; A-B 5.93, C-D 1.88), config `runs/corr/corr.yaml`.
- Running (nice 19): `runs/corr/go.sh` -> `python -m pipeline.finale ... --run-dir runs/corr/run --no-preview`. Log `runs/corr/go.log` ends with `EXIT`.
- Resume after a stop: run `runs/corr/go.sh` again (finale resumes passed stages; S04 checkpoints are in run/train_full/splatfacto_run/.../nerfstudio_models).
- Output: `runs/corr/run/publish/full/`.

## Training checkpoints
Splatfacto saves nerfstudio_models/step-*.ckpt every 2,000 steps. To continue a killed training: add
`--load-dir <run>/splatfacto_run/splatfacto/<date>/nerfstudio_models` to the ns-train command in `<run>/logs/ns_train.log` (see runs/room3_v5af/resume_cmd.txt for an example).

## Helper scripts (runs/aud_lab)
`solve.sh` (sequential+loop, filter, incremental), `tvg_filter.py` / `tvg_filter_times.py` (drop lookalike links 20/60/150 at 4/25 s), `path_check.py` (top-down + position vs time), `tools/turn_frames.py` (workstation's extra photos at fast turns).
