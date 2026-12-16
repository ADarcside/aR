#!/usr/bin/env bash
# Fold-safe COLMAP solve (workstation recipe, done by hand around the pipeline):
#   CPU SIFT -> sequential matching (time order) + vocab-tree loop detection -> drop lookalike links (tvg_filter.py) -> incremental mapper
# usage: solve.sh <run_dir> <candidate_fps>
set -u
. ~/ns_env.sh
R=$(realpath "$1"); FPS=$2; cd "$R"; mkdir -p logs colmap/sparse
VT=$HOME/.cache/colmap/vocab_tree_faiss_flickr100K_words256K.bin
t0=$(date +%s)
colmap feature_extractor --database_path colmap.db --image_path frames --ImageReader.camera_model SIMPLE_RADIAL \
  --ImageReader.single_camera 1 --FeatureExtraction.use_gpu 0 > logs/solve_features.log 2>&1 || { echo FEATURES_FAIL; exit 1; }
echo "features $(( $(date +%s)-t0 ))s"
colmap sequential_matcher --database_path colmap.db --SequentialMatching.overlap 20 --SequentialMatching.quadratic_overlap 1 \
  --SequentialMatching.loop_detection 1 --SequentialMatching.loop_detection_period 10 --SequentialMatching.loop_detection_num_images 50 \
  --SequentialMatching.vocab_tree_path "$VT" --FeatureMatching.use_gpu 0 > logs/solve_match.log 2>&1 || { echo MATCH_FAIL; exit 1; }
echo "matching $(( $(date +%s)-t0 ))s"
python3 /home/aditya/aR/runs/aud_lab/tvg_filter.py "$R" "$FPS"
colmap mapper --database_path colmap.db --image_path frames --output_path colmap/sparse > logs/solve_mapper.log 2>&1 || { echo MAPPER_FAIL; exit 1; }
for d in colmap/sparse/*/; do colmap model_converter --input_path $d --output_path $d --output_type TXT >/dev/null 2>&1
  echo "$d $(grep -v '^#' $d/images.txt | awk 'NR%2==1' | wc -l) images"; done
echo "SOLVE_DONE $(( $(date +%s)-t0 ))s"
