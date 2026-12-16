#!/usr/bin/env python3
"""Add extra photos where the camera turned too fast, then match them to their neighbours in time.

Works on a COPY of a finished S02/S03 run, so the original solve is never touched.
  python turn-frames.py --run <run dir> --video <video> --out <new dir> [--windows "64:16:6 185:7:6"] [--cand-fps 2]
Without --windows it finds the weak spots itself (neighbouring photos that share few matches).
A window is start_second:duration:fps. Needs colmap and ffmpeg on PATH, CPU only.
"""
import argparse,bisect,json,os,shutil,sqlite3,subprocess,sys,collections
from pathlib import Path
ap=argparse.ArgumentParser(); ap.add_argument('--run',required=True); ap.add_argument('--video',required=True); ap.add_argument('--out',required=True)
ap.add_argument('--windows',default=''); ap.add_argument('--cand-fps',type=float,default=2); ap.add_argument('--width',type=int,default=1600)
ap.add_argument('--weak',type=int,default=60,help='fewer inlier matches than this between neighbours = weak spot'); ap.add_argument('--fps',type=float,default=6); ap.add_argument('--pad',type=float,default=2)
ap.add_argument('--find-only',action='store_true'); a=ap.parse_args()
R,O=Path(a.run).resolve(),Path(a.out).resolve(); M=2147483647
T={f['frame_id']:(int(f['source_candidate'].split('_')[1].split('.')[0])-1)/a.cand_fps for f in json.load(open(R/'frames.json'))['frames']}

def graph(db,T):
    c=sqlite3.connect(f'file:{db}?mode=ro',uri=True); n={i:m for i,m in c.execute('select image_id,name from images')}; E={}
    for p,r in c.execute('select pair_id,rows from two_view_geometries where rows>=15'): E[((p-p%M)//M,p%M)]=r
    c.close(); return n,E
def pieces(n,E,T,near,strong):
    up={i:i for i in n}
    def f(x):
        while up[x]!=x: up[x]=up[up[x]]; x=up[x]
        return x
    for (i,j),r in E.items():
        if i in n and j in n and (abs(T[n[i]]-T[n[j]])<=near or r>=strong): up[f(i)]=f(j)
    G=collections.defaultdict(list)
    for i in n: G[f(i)].append(T[n[i]])
    return sorted(G.values(),key=len,reverse=True)
def report(db,T,msg):
    n,E=graph(db,T); g=pieces(n,E,T,25,10**9); print(f'{msg}: {len(g)} piece(s) when only neighbours within 25 s are trusted; sizes {[len(x) for x in g[:12]]}')
    for x in g[:12]: print('   ',len(x),'photos,',round(min(x)),'to',round(max(x)),'s')
def weak(db,T):
    n,E=graph(db,T); id_={m:i for i,m in n.items()}; al=sorted((t,m) for m,t in T.items() if m in id_); W=[]
    for k in range(1,len(al)):
        best=0                                        # strongest link that crosses this gap
        for x in range(max(0,k-3),k):
            for y in range(k,min(len(al),k+3)):
                i,j=sorted((id_[al[x][1]],id_[al[y][1]])); best=max(best,E.get((i,j),0))
        if best<a.weak: W.append([max(0,al[k-1][0]-a.pad),al[k][0]+a.pad])
    out=[]
    for s,e in W:
        if out and s<=out[-1][1]: out[-1][1]=max(e,out[-1][1])
        else: out.append([s,e])
    return [(s,e-s,a.fps) for s,e in out]
report(R/'colmap.db',T,'before')
W=[tuple(map(float,w.split(':'))) for w in a.windows.split()] or weak(R/'colmap.db',T)
print('windows:',' '.join(f'{s:g}:{d:g}:{f:g}' for s,d,f in W) or 'none'); 
if a.find_only or not W: sys.exit(0)

(O/'frames').mkdir(parents=True,exist_ok=False); (O/'new').mkdir(); (O/'logs').mkdir()
src=sqlite3.connect(f"file:{R/'colmap.db'}?mode=ro",uri=True); dst=sqlite3.connect(O/'database.db'); src.backup(dst); dst.close(); src.close()   # safe copy, includes the -wal file
for m in T: os.symlink((R/'frames'/m).resolve(),O/'frames'/m)
def cut(k):
    s,d,f=W[k]; subprocess.run(['ffmpeg','-nostdin','-v','error','-ss',str(s),'-t',str(d),'-i',a.video,'-vf',f'fps={f},scale={a.width}:-2:flags=area','-q:v','2','-start_number','0',str(O/'new'/f's{k:03d}_%05d.jpg')],check=True)
from concurrent.futures import ThreadPoolExecutor
list(ThreadPoolExecutor(4).map(cut,range(len(W))))
have=sorted(T.values()); new={}
for p in sorted((O/'new').glob('*.jpg')):
    s,_,f=W[int(p.name[1:4])]; t=s+int(p.name[5:10])/f; m=f'x{round(t*1000):07d}.jpg'; j=bisect.bisect(have,t)
    if m in new or min(abs(t-h) for h in have[max(0,j-1):j+1])<.05: p.unlink(); continue
    os.replace(p,O/'frames'/m); new[m]=t
al=sorted({**T,**new}.items(),key=lambda q:q[1]); ix={m:i for i,(m,_) in enumerate(al)}; P=set()
for m in new:
    for d in (1,2,3,4,5,6,7,8,11,15,20,28):
        for j in (ix[m]-d,ix[m]+d):
            if 0<=j<len(al): P.add(tuple(sorted((m,al[j][0]))))
(O/'new.txt').write_text('\n'.join(new)+'\n'); (O/'pairs.txt').write_text('\n'.join(' '.join(p) for p in sorted(P))+'\n'); json.dump(dict(al),open(O/'times.json','w'))
print(len(new),'extra photos,',len(P),'pairs to match,',len(al),'photos in all')
c=sqlite3.connect(O/'database.db'); cam,model=c.execute('select camera_id from images limit 1').fetchone()[0],c.execute('select model from cameras limit 1').fetchone()[0]; c.close()
model={0:'SIMPLE_PINHOLE',1:'PINHOLE',2:'SIMPLE_RADIAL',3:'RADIAL',4:'OPENCV'}[model]
def run(name,*x):
    with open(O/'logs'/f'{name}.log','w') as l: subprocess.run(['colmap',*map(str,x)],check=True,stdout=l,stderr=l)
run('features','feature_extractor','--database_path',O/'database.db','--image_path',O/'frames','--image_list_path',O/'new.txt','--ImageReader.existing_camera_id',cam,'--ImageReader.camera_model',model,'--FeatureExtraction.use_gpu',0)
run('match','matches_importer','--database_path',O/'database.db','--match_list_path',O/'pairs.txt','--match_type','pairs','--FeatureMatching.use_gpu',0)
T=dict(al); report(O/'database.db',T,'after')
print('next: mkdir -p',O/'sparse','&& colmap global_mapper --database_path',O/'database.db','--image_path',O/'frames','--output_path',O/'sparse')
