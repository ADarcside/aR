# Hand fixes for the auditorium hall (manual modelling allowed, 18 Dec 2026)

Post-finale only. Replaces the smeared ceiling with a modelled 0.6 m tile ceiling and downlights,
removes smear hanging in front of the upper side walls, adds backing planes behind the side/back walls
and stage floor, crops outside the hall. Hall-specific numbers (wall planes, ceiling height, lights) are
at the top of handfix.py and match the v6/v7 frame (same coordinates).

    export AR_DIR=~/aR SCENE_DIR=<published scene dir with manifest.json, full.spz, grid.json, pois.json> HAND_WORK=<work dir> NEW_ID=scn_xxxxxxxxxxxx
    mkdir -p $HAND_WORK && npx -y @playcanvas/splat-transform@3.10.1 $SCENE_DIR/full.spz $HAND_WORK/full_in.ply
    python tools/hand_fix/handfix.py $HAND_WORK/fixed.ply
    python tools/hand_fix/pack.py $HAND_WORK/fixed.ply          # -> $HAND_WORK/out/$NEW_ID
    python tools/hand_fix/v1.py $HAND_WORK/fixed.ply $HAND_WORK/after.jpg   # 9 check views (CPU)
