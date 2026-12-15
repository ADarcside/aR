# Finale runbook: video to live link (Round 3)

One command, any Linux CUDA box (HP Omen in WSL2, a rented cloud GPU, the lab PC):

```bash
scripts/finale.sh --setup                                   # once, with internet: COLMAP FAISS vocab tree (loop detection)
scripts/finale.sh <video> <capture.json> <run_name>         # S01-S08 + fixer, preview scene first
# as soon as the preview is ready (finale.sh prints it), while the full scene trains:
scripts/publish_scene.sh runs/<run_name>/publish/preview/<scene_id> --site ~/namma-space --name "LHC 101" --kind "Lecture hall" --push
#   -> open /round2/?scene=<scene_id>, tag the POIs, press Save (tags go live into round2/<scene_id>/pois.json)
# when the full scene is done: same scene id, so the live tags stay and the manifest is matched to them
scripts/publish_scene.sh runs/<run_name>/publish/full/<scene_id> --site ~/namma-space --dry-run
scripts/publish_scene.sh runs/<run_name>/publish/full/<scene_id> --site ~/namma-space --push
```

`<scene_id>` is the folder name inside `publish/full/` (derived from `capture_id` in capture.json, as always).

## What finale.sh does

| Step | Config / stage | Notes |
|---|---|---|
| Base | S01 validate, S02 frames, S03 poses | `pipeline/config/finale.yaml` (CPU only, user decision 10 Dec): 800-1000 frames at 1600 px, CPU SIFT + vocabulary-tree matcher + global mapper (Room 3, 1,000 frames: poses 77 min, size check passed). Run `scripts/finale.sh --setup` once with internet for the tree file. `finale_gpu.yaml` = SiftGPU variant, benchmarked but not used |
| Preview | S04 at 7,000 steps, S05-S08, fixer off | copied to `runs/<run_name>/publish/preview/<scene_id>/`; publish it and tag on it while the full scene trains |
| Full | S04 at 20,000 steps (`--iterations`), S05, S06 **pinned** to the preview's transform (through the shared COLMAP poses, so tags land within cm), **S06x fixer**, S07, S08 | copied to `runs/<run_name>/publish/full/<scene_id>/`; a local `pois.json` from the preview is copied across |

It prints per-stage times, gate rows and free disk, and stops below 8 GB free (checked before each phase; S02's
temporary full-size frames need about 16 GB on top for a 55 min 4K video, so start with 25 GB+ free).
Re-running the same command resumes: a passed S03 (same config) is kept, and a passed S04/S05 with the same
training settings is kept even if you changed an S06 setting, so only S06-S08 run again.

Tiered hall with taped floor marks (crocs, tape; no ArUco), `--config pipeline/config/finale_hall.yaml`: run with
`--poses-only` first. It stops after S03 and prints the G3x fold check plus the `marks add` and `s03x_posecheck`
commands; add the marks, re-check, then re-run the same command without `--poses-only` (S01-S03 are kept).

Two-machine path (laptop without a GPU, GPU box elsewhere):
`scripts/finale.sh <video> <capture.json> <run_name> --frames-only` (laptop, packs `frames.tar`), upload the tar (~1-2 GB), then
`scripts/finale.sh <video> <capture.json> <run_name> --from-frames frames.tar` on the GPU box. Pull `runs/<run_name>/publish/` back (50-100 MB).

## The automatic fixer (stage S06x)

Removal only, no painting; held-out photos decide; every removal is checked in the walk-through (holes, changed pixels) and put back if it fails. If the fixer errors, `clean.ply` stays as S06 wrote it.
Look at `runs/<run_name>/train_full/autofix/sheet.png` (about 5 minutes). To undo clusters 3 and 7:

```bash
python -m pipeline.stages.s06x_autofix --run-dir runs/<run_name>/train_full --restore 3,7
python -m pipeline.run_pipeline --video <video> --capture <capture.json> --run-dir runs/<run_name>/train_full \
    --config runs/<run_name>/train_full/config.yaml --stages s07,s08
```
Switch it off for a run: `--no-autofix`, or `autofix.enabled: false` in the config.

## Publish rules the script keeps

Pulls the site clone first (Save in the viewer commits straight to GitHub). Adds `round2/<scene_id>/` and one `rooms.json` entry; every other room stays; live tags (`pois.json`) are never overwritten (`--replace-tags` to force) and the new manifest's pois hash is set to match them; replaced files go to `trash/publish-<date>/`; a scene id equal to a live room (`scn_hostelroom3f`, `scn_hostelroomac`) is refused; nothing is pushed without `--push`. `--rebuild` rebuilds the viewer with the live settings (`VITE_AR=1`, Save-to-live, Play with friends, default room K-720), old shell to `trash/` (only needed when viewer code changed). `--smoke <round2 URL>` checks the live files about a minute after a push. Keeping NSIITB `round-2` in sync with aR `main` is still a separate code merge step, not part of a scene publish.

## Path C: film, upload to Drive, the lab PC processes (nobody at VIT)

On finale day: film, upload the clip to Google Drive (share: "anyone with the link"), and a Remote Control session on the lab PC pulls it and runs everything:

```bash
pip install gdown                    # once, on the lab PC
scripts/finale.sh "https://drive.google.com/file/d/ID/view" "https://drive.google.com/file/d/ID2/view" hall1
```
The video and `capture.json` may each be a Drive link; they land in `runs/<run_name>/inputs/` (a re-run reuses them). Then `scripts/publish_scene.sh` as usual.

**Which to upload (default): the frames, not the video.** On the laptop run `scripts/finale.sh <video> <capture.json> <run_name> --frames-only` (S01-S02, about 10-15 minutes) and upload the resulting `frames.tar` (roughly 0.2-1 GB at 1600 px) instead of a 5-10 GB 4K clip, which is far faster on IIT Wi-Fi. The lab PC then runs `--from-frames <Drive link to frames.tar>`. Upload the raw video as a second, background upload only if you want a backup. If the laptop is busy or fails, upload the video and let the lab PC do S01-S02 (slower upload, simplest).

**Risks (nobody at VIT to fix them):**
- The lab PC reboots or loses power: Remote Control stays down until someone restarts `claude remote-control` in tmux. Ask a VIT friend to check the machine on the evening of 15 Dec; leave it on.
- Remote Control pauses on the plan usage limit: keep usage low in the days before.
- Upload time from IIT Wi-Fi: measure it in the dry run and use a phone hotspot as a backup. Drive links need "anyone with the link"; a restricted file fails.
- If any of these goes wrong, the HP Omen on site is the backup (Path A); keep it set up and tested.

Test this week with a real large clip: upload it to Drive, run the command above from a Remote Control session, and note download speed (printed) and total time.
