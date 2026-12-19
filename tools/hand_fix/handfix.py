"""Hand fixes for the v6 hall (manual modelling allowed, 18 Dec). Writes a new PLY."""
import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from load import *
from PIL import Image
rng=np.random.default_rng(7)
XL,XR=-4.97,4.75          # wall planes measured (9.72 m apart = tape width)
CEIL_Y=2.97
CZ0,CZ1=-1.2,6.9          # ceiling area replaced
PER=0.6; XOFF=-0.01; ZOFF=0.04
LX=[-3.80,-1.98,0.12,1.98,3.75]; LZ=[-0.12,1.62,3.35,5.10,6.84]

def quat_from_R(R):
    w=np.sqrt(max(0,1+R[0,0]+R[1,1]+R[2,2]))/2
    x=np.copysign(np.sqrt(max(0,1+R[0,0]-R[1,1]-R[2,2]))/2,R[2,1]-R[1,2])
    y=np.copysign(np.sqrt(max(0,1-R[0,0]+R[1,1]-R[2,2]))/2,R[0,2]-R[2,0])
    z=np.copysign(np.sqrt(max(0,1-R[0,0]-R[1,1]+R[2,2]))/2,R[1,0]-R[0,1])
    return np.array([w,x,y,z])

def make_rows(names, m, pos, col, sig, op):
    """world positions, colours, world sigmas (n,3 along world x,y,z) -> PLY rows in splat frame."""
    k=float(np.linalg.norm(m[:3,0])); Rw=m[:3,:3]/k; t=m[:3,3]
    Rq=Rw.T.copy()
    if np.linalg.det(Rq)<0: Rq=Rq@np.diag([1,1,-1.]); sig=sig.copy()  # z sigma unchanged meaning: axis flip only
    q=quat_from_R(Rq)
    ix={n:i for i,n in enumerate(names)}; rows=np.zeros((len(pos),len(names)),np.float32)
    p=(pos-t)@Rw/k
    rows[:,[ix['x'],ix['y'],ix['z']]]=p
    rows[:,[ix['rot_0'],ix['rot_1'],ix['rot_2'],ix['rot_3']]]=q
    rows[:,[ix['scale_0'],ix['scale_1'],ix['scale_2']]]=np.log(sig/k)
    rows[:,ix['opacity']]=np.log(op/(1-op))
    rows[:,[ix['f_dc_0'],ix['f_dc_1'],ix['f_dc_2']]]=(col-0.5)/0.28209479177387814
    return rows

def ceiling(ref_pixels):
    sp=0.03
    xs=np.arange(XL+sp/2,XR,sp); zs=np.arange(CZ0+sp/2,CZ1,sp)
    X,Z=np.meshgrid(xs,zs); X=X.ravel(); Z=Z.ravel()
    col=ref_pixels[rng.integers(0,len(ref_pixels),len(X))]
    def near_line(v,off): d=np.abs(((v-off+PER/2)%PER)-PER/2); return d<0.012
    bar=near_line(X,XOFF)|near_line(Z,ZOFF)
    col[bar]=np.array([0.575,0.568,0.522])
    pos=np.stack([X,np.full_like(X,CEIL_Y),Z],1)
    sig=np.tile([sp*0.75,0.004,sp*0.75],(len(X),1))
    op=np.full(len(X),0.995)
    # downlights: bright discs r=0.07 just below the tiles
    lp=[];lc=[]
    for lx in LX:
        for lz in LZ:
            for dx in np.arange(-0.075,0.076,0.005):
                for dz in np.arange(-0.075,0.076,0.005):
                    r=np.hypot(dx,dz)
                    if r<=0.075: lp.append([lx+dx,CEIL_Y-0.006,lz+dz]); lc.append([0.97,0.97,0.94] if r<0.06 else [0.80,0.80,0.77])
    lp=np.array(lp); lc=np.array(lc)
    pos=np.vstack([pos,lp]); col=np.vstack([col,lc])
    sig=np.vstack([sig,np.tile([0.006,0.002,0.006],(len(lp),1))]); op=np.concatenate([op,np.full(len(lp),0.995)])
    return pos,col,sig,op

def main(out):
    data,names,m,s,man=load(); w=s.w; x,y,z=w[:,0],w[:,1],w[:,2]
    keep=np.ones(len(w),bool); why={}
    crop=(x<XL-0.18)|(x>XR+0.2)|(z<-7.2)|(z>9.3)|(y<-0.2)|(y>3.35)
    why['outside hall']=crop.sum(); keep&=~crop
    ceil=(x>XL+0.12)&(x<XR-0.12)&(z>CZ0)&(z<BACK_Z-0.1)&(y>np.where(z<CZ1,2.45,2.75))
    why['old ceiling + hanging smear']=(ceil&keep).sum(); keep&=~ceil
    upper=np.where(z<6,2.0,2.35)
    spikes=(z>-1.5)&(z<8.6)&(y>upper)&(((x>XL+0.12)&(x<XL+1.0))|((x<XR-0.12)&(x>XR-1.0)))
    why['spikes in front of upper side walls']=(spikes&keep).sum(); keep&=~spikes
    ms=s.sc.max(1); mn=s.sc.min(1)
    stage=(z<-1.6)&(z>-7.3)&(y>0.75)
    smear=stage&(((ms>0.08)&(s.op<0.6))|((ms>0.2))|((ms/np.maximum(mn,1e-4)>25)&(ms>0.06)))
    why['stage smear (big, faint or needle splats)']=(smear&keep).sum(); keep&=~smear
    ref=np.asarray(Image.open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'ref_ceiling_patch.png')).convert('RGB')).astype(float).reshape(-1,3)/255
    L=ref.mean(1); ref=ref[(L>np.percentile(L,5))&(L<np.percentile(L,90))]
    pos,col,sig,op=ceiling(ref)
    parts=[(pos,col,sig,op)]
    # back ceiling (slightly higher) + the step between the two
    sp=0.03; xs=np.arange(XL+sp/2,XR,sp); zs=np.arange(CZ1+sp/2,BACK_Z,sp); X,Z=np.meshgrid(xs,zs); X=X.ravel(); Z=Z.ravel()
    c=ref[rng.integers(0,len(ref),len(X))]
    parts.append((np.stack([X,np.full_like(X,BACK_Y),Z],1),c,np.tile([sp*0.75,0.004,sp*0.75],(len(X),1)),np.full(len(X),0.995)))
    ys=np.arange(CEIL_Y,BACK_Y,sp); X,Y=np.meshgrid(xs,ys); X=X.ravel(); Y=Y.ravel(); c=ref[rng.integers(0,len(ref),len(X))]*0.9
    parts.append((np.stack([X,Y,np.full_like(X,CZ1)],1),c,np.tile([sp*0.75,sp*0.75,0.004],(len(X),1)),np.full(len(X),0.995)))
    sk=keep
    for axis,plane,ua,ur,vr,dirn in ((0,XL,2,(-1.5,BACK_Z),(0.0,BACK_Y),-1),(0,XR,2,(-1.5,BACK_Z),(0.0,BACK_Y),1),(2,BACK_Z,0,(XL,XR),(0.8,BACK_Y),1)):
        r=plane_fill(w[sk],s.col[sk],s.op[sk],axis,plane,ua,ur,vr,dirn)
        print('wall',axis,plane,'covered %.0f%%'%(100*r[4])); parts.append(r[:4])
    r=floor_fill(w[sk],s.col[sk],s.op[sk],0.46,(-3.4,3.2),(-6.9,-1.75)); print('stage floor covered %.0f%%'%(100*r[4])); parts.append(r[:4])
    # stage ceiling backing (dark, from the stage ceiling's own colours) so no void shows above the stage
    r=floor_fill(w[sk],s.col[sk],s.op[sk],STAGE_CEIL_Y,(XL,XR),(-7.2,CZ0),tol=0.12,min_l=0.0,behind=0.02); r=(r[0],np.tile(STAGE_CEIL_RGB,(len(r[0]),1)),r[2],r[3]); parts.append(r)
    # dark blotches lying on the stage floor plane (holes seen through) -> removed, the backing floor shows instead
    blot=(np.abs(y-0.46)<0.03)&(x>-3.4)&(x<3.2)&(z>-6.9)&(z<-1.75)&(s.col.mean(1)<0.22)&(ms<0.12)
    why['dark blotches on stage floor']=(blot&keep).sum(); keep&=~blot
    pos=np.vstack([q[0] for q in parts]); col=np.vstack([q[1] for q in parts]); sig=np.vstack([q[2] for q in parts]); op=np.concatenate([q[3] for q in parts])
    rows=make_rows(names,m,pos,col,sig,op)
    kept=np.asarray(data)[keep]
    np.save(__import__('os').environ.get('HAND_WORK','hand_work')+'/keep.npy',keep)
    allrows=np.vstack([kept,rows]).astype('<f4')
    raw=open(__import__('os').environ.get('HAND_WORK','hand_work')+'/full_in.ply','rb').read(65536); e=raw.index(b'\n',raw.index(b'end_header'))+1
    hdr=raw[:e].decode().splitlines(keepends=True)
    with open(out,'wb') as f:
        for l in hdr: f.write((f'element vertex {len(allrows)}\n' if l.startswith('element vertex') else l).encode())
        f.write(allrows.tobytes())
    print({k:int(v) for k,v in why.items()}, 'added', len(rows), 'total', len(allrows))

BACK_Z=9.0; BACK_Y=3.17; STAGE_CEIL_Y=2.9; STAGE_CEIL_RGB=[0.11,0.11,0.13]  # black stage ceiling, dark like the screen
def plane_fill(w, col, op, axis, plane, u_axis, u_rng, v_rng, outward, sp=0.03, tol=0.08):
    """Backing wall: colours of on-plane splats rasterised to a (u,v) grid, holes filled from the nearest
    filled cell, placed 3 cm behind the plane so the real wall stays in front."""
    from scipy import ndimage as ndi
    on=(np.abs(w[:,axis]-plane)<tol)&(op>0.5)&(w[:,u_axis]>u_rng[0])&(w[:,u_axis]<u_rng[1])&(w[:,1]>v_rng[0])&(w[:,1]<v_rng[1])
    nu=int((u_rng[1]-u_rng[0])/sp); nv=int((v_rng[1]-v_rng[0])/sp)
    acc=np.zeros((nv,nu,3)); cnt=np.zeros((nv,nu))
    iu=((w[on,u_axis]-u_rng[0])/sp).astype(int).clip(0,nu-1); iv=((w[on,1]-v_rng[0])/sp).astype(int).clip(0,nv-1)
    np.add.at(acc,(iv,iu),col[on]); np.add.at(cnt,(iv,iu),1)
    have=cnt>0; img=acc/np.maximum(cnt,1)[...,None]
    _,(ii,jj)=ndi.distance_transform_edt(~have,return_indices=True)
    img=img[ii,jj]; bl=ndi.gaussian_filter(img,(2,2,0)); img[~have]=bl[~have]
    U,V=np.meshgrid(u_rng[0]+(np.arange(nu)+0.5)*sp, v_rng[0]+(np.arange(nv)+0.5)*sp)
    pos=np.zeros((U.size,3)); pos[:,u_axis]=U.ravel(); pos[:,1]=V.ravel(); pos[:,axis]=plane+outward*0.03
    sig=np.full((U.size,3),sp*0.75); sig[:,axis]=0.004
    return pos,img.reshape(-1,3),sig,np.full(U.size,0.995), float(have.mean())

def floor_fill(w,col,op,y0,xr,zr,sp=0.03,tol=0.04,min_l=0.35,behind=-0.015):
    from scipy import ndimage as ndi
    on=(np.abs(w[:,1]-y0)<tol)&(op>0.5)&(w[:,0]>xr[0])&(w[:,0]<xr[1])&(w[:,2]>zr[0])&(w[:,2]<zr[1])&(col.mean(1)>min_l)
    nu=int((xr[1]-xr[0])/sp); nv=int((zr[1]-zr[0])/sp)
    acc=np.zeros((nv,nu,3)); cnt=np.zeros((nv,nu))
    iu=((w[on,0]-xr[0])/sp).astype(int).clip(0,nu-1); iv=((w[on,2]-zr[0])/sp).astype(int).clip(0,nv-1)
    np.add.at(acc,(iv,iu),col[on]); np.add.at(cnt,(iv,iu),1)
    have=cnt>0; img=acc/np.maximum(cnt,1)[...,None]
    _,(ii,jj)=ndi.distance_transform_edt(~have,return_indices=True); img=img[ii,jj]
    U,V=np.meshgrid(xr[0]+(np.arange(nu)+0.5)*sp, zr[0]+(np.arange(nv)+0.5)*sp)
    pos=np.stack([U.ravel(),np.full(U.size,y0+behind),V.ravel()],1)
    sig=np.tile([sp*0.75,0.004,sp*0.75],(U.size,1))
    return pos,img.reshape(-1,3),sig,np.full(U.size,0.995),float(have.mean())
if __name__=='__main__': main(sys.argv[1])
