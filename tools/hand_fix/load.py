import sys, json, numpy as np
sys.path.insert(0, __import__('os').environ.get('AR_DIR','.'))
from pipeline import floaters as F
from pathlib import Path
SC = Path(__import__('os').environ['SCENE_DIR'])
def load(ply=__import__('os').environ.get('HAND_WORK','hand_work')+'/full_in.ply'):
    data, names = F.read_ply(Path(ply))
    man = json.loads((SC/'manifest.json').read_text())
    m = F.manifest_matrix(man)
    return data, names, m, F.Scene.from_splat(data, names, m), man
