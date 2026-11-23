# data/room3_v5af — Room 3 anti-fog retrain

Same frames and COLMAP poses as room3_v4; retrained with pipeline/config/room3/lab_dense_antifog.yaml (absgrad, densify-grad-thresh 0.0004, stop-split-at 25000, scale regularisation, bilateral grid), 50,000 steps.
Training hit the old fixed 6 h ns-train limit at step 48,890 and was resumed from the step-48,000 checkpoint to 50,000 (ns-train --load-dir); S04's gate was then run by the stage code on that model (PSNR 22.55 dB, coord 0). S05-S08 ran through run_pipeline (safe zone: floater filter and floor clean-up only, no ceiling/wall sheets).
Files: full.spz (published scene), grid.json (nav grid), transform.json (S06 metrics incl. room box).
