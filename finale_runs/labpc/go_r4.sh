#!/usr/bin/env bash
. ~/ns_env.sh; export PATH=$PATH:$HOME/aR/notebooks/ns-env/bin
cd ~/aR
python -m pipeline.run_pipeline --video runs/aud_lab/r4/no_video --capture runs/aud_lab/r4/capture.json --run-dir runs/aud_lab/r4 --config runs/aud_lab/lab_r4.yaml --stages ${STAGES:-s04,s05,s06,s06x,s07,s08}
echo EXIT $?
