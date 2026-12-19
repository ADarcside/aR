import sys, json, re, shutil; sys.path.insert(0,__import__('os').environ.get('AR_DIR','.'))
from pathlib import Path
from pipeline import floaters as F
src=Path(__import__('os').environ['SCENE_DIR']); NEW=__import__('os').environ.get('NEW_ID','scn_shjimcuroihf')
work=Path(__import__('os').environ.get('HAND_WORK','hand_work'))/'pack_work'; work.mkdir(exist_ok=True)
out=Path(__import__('os').environ.get('HAND_WORK','hand_work'))/'out'/NEW
if out.exists(): shutil.rmtree(out)
st=F.write_published(src,out,Path(sys.argv[1]),work,lite_decimate='10%')
OLD=json.loads((src/'manifest.json').read_text())['scene_id']; t=(out/'manifest.json').read_text(); t=t.replace(OLD,NEW).replace('job_'+OLD[4:],'job_'+NEW[4:]); pt=(out/'pois.json').read_text().replace(OLD,NEW); (out/'pois.json').write_text(pt)
m=json.loads(t); a=m['asset_table'][m['assets']['pois']]
for k,v in (('sha256',F.sha256(out/'pois.json')),('bytes',(out/'pois.json').stat().st_size)):
    o=json.dumps({k:a[k]})[1:-1]; assert t.count(o)==1; t=t.replace(o,json.dumps({k:v})[1:-1])
(out/'manifest.json').write_text(t)
print(json.dumps(st,indent=1)); print(sorted(p.name for p in out.iterdir()))
