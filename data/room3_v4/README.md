# data/room3_v4 — Room 3 v4 (dense, 2,400 frames) for the auto fixer

- `colmap_sparse_0/cameras.txt`: COLMAP intrinsics from S03 (runs/room3_v4/colmap/sparse/0).
- `colmap_sparse_0/images.txt`: COLMAP poses for the 2,364 of 2,400 registered frames, with the POINTS2D lines left empty (still valid COLMAP text). The full file is 485 MB, over GitHub's 100 MB limit.
- `colmap_sparse_0/images_full.txt.gz.part00`, `part01`: the full images.txt with all 2D points, gzipped and split. Rebuild: `cat images_full.txt.gz.part* | gunzip > images_full.txt`.
- `s04/dataparser_transforms.json`: nerfstudio COLMAP-to-splat transform from S04.
- `s04/train.json`: S04 record (`metrics.holdout_every: 8`, the ns-train command, PSNR).
- `s04/holdout_split.json`: how eval frames were picked: registered images in COLMAP image-id order (same as file-name order here), index i % 8 == 0 → eval, else train (nerfstudio `get_train_eval_split_interval`, eval_mode interval, eval_interval 8). 2,068 train, 296 eval.
- `s04/train_frames.txt` (sorted, all training frames), `s04/eval_frames.txt`.
- `s06/transform.json`, `s06/run_report.json`: S06 metrics and run report; `s06/room_box.json`: the room box (`room_box_min/max` are the crop box = room box + 0.3 m pad; `bounds_xz` the walls), scale, floor RMS, size check.
- `frames_every4/`: every 4th frame of runs/room3_v4/frames (sorted file names, starting at frame_000001), original names, 1280 px wide, JPG quality 88 (600 files).
