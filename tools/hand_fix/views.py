import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from load import *
from PIL import Image, ImageDraw
import pickle, os
def get_scene(ply=__import__('os').environ.get('HAND_WORK','hand_work')+'/full_in.ply'):
    d,n,m,s,man=load(ply); return s
def shoot(s, views, out, size=(480,320), fov=80, mask=None):
    tiles=[]
    for name,eye,tgt in views:
        img,a=F.render(s, np.array(eye,float), np.array(tgt,float), size=size, fov=fov, mask=mask)
        im=Image.fromarray((np.clip(img,0,1)*255).astype(np.uint8)); ImageDraw.Draw(im).text((5,5),name,fill=(255,255,0)); tiles.append(im)
    cols=3; rows=(len(tiles)+cols-1)//cols
    sheet=Image.new('RGB',(size[0]*cols,size[1]*rows))
    for i,t in enumerate(tiles): sheet.paste(t,((i%cols)*size[0],(i//cols)*size[1]))
    sheet.save(out); return out
