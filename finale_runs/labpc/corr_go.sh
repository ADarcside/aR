#!/usr/bin/env bash
. ~/ns_env.sh; export PATH=$PATH:$HOME/aR/notebooks/ns-env/bin; cd ~/aR
python -m pipeline.finale runs/corr/corridor.mov runs/corr/capture.json corr --run-dir runs/corr/run --config runs/corr/corr.yaml --max-width 1600 --no-preview
echo EXIT $?
