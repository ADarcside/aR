#!/usr/bin/env bash
# IMG_2685 alternative: add appearance (vocab-tree, 50 nn) links to the sequential matches, lookalike filter, incremental mapper
. ~/ns_env.sh; cd ~/aR/runs/aud2; t0=$(date +%s)
colmap vocab_tree_matcher --database_path colmap.db --VocabTreeMatching.vocab_tree_path $HOME/.cache/colmap/vocab_tree_faiss_flickr100K_words256K.bin --VocabTreeMatching.num_images 50 --FeatureMatching.use_gpu 0 > logs/vt_match.log 2>&1 || { echo VT_FAIL; exit 1; }
echo "vt matching $(( $(date +%s)-t0 ))s"
python3 ~/aR/runs/aud_lab/tvg_filter.py . 4
mkdir -p colmap/sparse_vt
colmap mapper --database_path colmap.db --image_path frames --output_path colmap/sparse_vt > logs/vt_mapper.log 2>&1
for d in colmap/sparse_vt/*/; do colmap model_converter --input_path $d --output_path $d --output_type TXT >/dev/null 2>&1; echo "$d $(grep -v '^#' $d/images.txt | awk 'NR%2==1' | wc -l) images"; done
echo "VT_DONE $(( $(date +%s)-t0 ))s"
