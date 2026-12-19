import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from views import *
VIEWS=[('back->stage',(0,2.9,8.3),(0,1.2,-6)),('front->back',(0,1.6,-0.6),(0,2.2,9)),('stage->hall',(0,2.4,-4),(0,1.6,8)),
('left wall',(-3.2,2.5,4),(-5,2.6,3.5)),('right wall',(3.2,2.5,4),(5,2.6,3.5)),('ceiling up',(0,2.0,3),(0.01,3.2,3.6)),
('stage L side',(-1.5,2.4,-3),(-5,2.0,-4)),('stage R side',(1.5,2.4,-3),(5,2.0,-4)),('screen',(0,2.2,-1),(0,2.2,-7))]
if __name__=='__main__':
    ply=sys.argv[1]; out=sys.argv[2]
    s=get_scene(ply); shoot(s,VIEWS,out)
