#!/usr/bin/env bash
. ~/ns_env.sh
until grep -q "^next:" ~/aR/runs/aud2t.log || ! pgrep -f "turn_frames.py --run" >/dev/null; do sleep 30; done
grep -q "^next:" ~/aR/runs/aud2t.log || { echo TURN_FAILED; exit 1; }
cd ~/aR/runs/aud2t
python3 ~/aR/runs/aud_lab/tvg_filter_times.py . 0
mkdir -p sparse_glob
t0=$(date +%s)
colmap global_mapper --database_path database.db --image_path frames --output_path sparse_glob > logs/global.log 2>&1
for d in sparse_glob/*/; do colmap model_converter --input_path $d --output_path $d --output_type TXT >/dev/null 2>&1; echo "$d $(grep -v '^#' $d/images.txt | awk 'NR%2==1' | wc -l) images"; done
echo "GLOBAL_DONE $(( $(date +%s)-t0 ))s"
