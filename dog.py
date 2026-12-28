"""A rainy doorstep. Original procedural illustration. SPDX-License-Identifier: MIT"""
from PIL import Image, ImageDraw, ImageFilter
from functools import lru_cache
from math import sin, cos, atan2, pi, sqrt, exp
import random

ink='#302638'
white='#fff1cb'
fur='#f5ae52'
tawny='#cf6a35'
blue='#2364cf'
navy='#142039'

def smooth(t,a,b):
    z=max(0,min(1,(t-a)/(b-a)))
    return z*z*(3-2*z)

def mix(a,b,k):
    return tuple(round(i+(j-i)*k) for i,j in zip(a,b))

def poly(d,pts,c,w=0,edge=ink):
    d.polygon(pts,c)
    if w:d.line(pts+[pts[0]],edge,w,joint='curve')

def oval(d,x,y,a,b,c,w=0,edge=ink):
    d.ellipse((x-a,y-b,x+a,y+b),c,edge if w else None,w)

def stroke(d,pts,c,w):
    d.line(pts,c,w,joint='curve')
    for x,y in (pts[0],pts[-1]):oval(d,x,y,w/2,w/2,c)

def rounded(d,box,r,c,w=0,edge=ink):
    d.rounded_rectangle(box,r,c,edge if w else None,w)

def bez(pts,n=20):
    ans=[]
    for i in range(n+1):
        z=i/n;v=1-z
        a,b,c,e=pts
        ans.append(tuple(v**3*a[k]+3*z*v*v*b[k]+3*z*z*v*c[k]+z**3*e[k] for k in range(2)))
    return ans

def loop(*pts):
    return sum((bez(pts[i:i+4],10) for i in range(0,len(pts)-1,3)),[])

def grad(im,box,start,end):
    x,y,w,h=box
    g=Image.new('RGB',(1,h))
    g.putdata([mix(start,end,j/max(h-1,1)) for j in range(h)])
    im.paste(g.resize((w,h)),(x,y))

@lru_cache(1)
def room():
    im=Image.new('RGB',(1920,1080),navy)
    grad(im,(0,0,1920,745),(34,40,68),(83,59,69))
    d=ImageDraw.Draw(im)
    # Pools of lamplight on the wall and wooden floor
    glow=Image.new('L',im.size)
    ImageDraw.Draw(glow).polygon([(220,217),(416,220),(870,790),(-140,790)],166)
    im.paste('#ffac58',(0,0,1920,1080),glow.filter(ImageFilter.GaussianBlur(130)))
    d.rectangle((0,636,1920,717),'#533449')
    d.rectangle((0,633,1920,640),'#b86f55')
    d.rectangle((0,649,1920,653),'#302638')
    d.rectangle((0,695,1920,716),ink)
    grad(im,(0,715,1920,365),(158,88,66),(58,40,59))
    for x in range(-300,2500,212):
        d.line((x,715,x*1.85-960,1080),'#593142',4)
    for y in (731,781,875,1020):
        d.line((0,y,1920,y),'#713a41',4)
        d.line((0,y+5,1920,y+5),'#a65b46',2)
    # oval Turkish rug
    for i,c in enumerate((ink,'#a94c4b','#e8895f','#8c3c46','#ce5d4a','#f9795f','#ae4b4a','#c65c4c')):
        oval(d,930,836,697-i*18,114-i*4,c)
    for i in range(72):
        a=pi*i/36;x=930+616*cos(a);y=836+96*sin(a)
        poly(d,[(x-8,y),(x,y-4),(x+8,y),(x,y+4)],'#ffbc7e')
    # lamp
    oval(d,276,727,98,19,ink)
    oval(d,276,722,82,14,'#ce7a45',5)
    rounded(d,(262,269,290,718),10,ink)
    rounded(d,(270,261,278,708),4,'#ffbd6c')
    oval(d,276,178,17,21,'#d49361',5)
    stroke(d,[(359,294),(359,412)],'#fed07c',4)
    oval(d,359,416,8,12,'#ffd76c',3)
    poly(d,[(184,164),(363,164),(422,324),(130,324)],'#ffce75',7)
    for j in range(8):
        x=138+j*35;u=187+22*j
        poly(d,[(x,324),(u,169),(u+10,169),(x+18,324)],'#ffc05f')
    oval(d,276,324,147,22,'#fcefaa',6)
    oval(d,276,323,125,12,'#fff8d0')
    # small framed sunset on hill
    rounded(d,(514,137,756,328),12,'#ce794e',9)
    rounded(d,(530,153,740,310),6,'#ffd895',4)
    d.rectangle((544,166,726,295),'#756693')
    oval(d,647,221,34,34,'#ffd573')
    poly(d,[(544,232),(610,247),(677,224),(726,238),(726,295),(544,295)],'#c56357')
    poly(d,[(544,248),(640,268),(726,247),(726,295),(544,295)],'#5e404c')
    for x,y in [(564,199),(592,213),(697,184)]: oval(d,x,y,3,3,'#fff2a4')
    # hallway hooks
    rounded(d,(1527,216,1800,284),16,'#8f5453',7)
    for x in [1570,1664,1758]:
        oval(d,x,253,13,13,'#f6af5a',4)
    for x,y in [(1567,255),(1605,257)]:
        d.arc((x-13,y-10,x+13,y+31),170,341,ink,5)
    poly(d,[(1560,280),(1585,260),(1630,405),(1618,507),(1520,488)],'#e2634f',7)
    d.line((1548,443,1626,458),'#ffae6b',10)
    d.line((1542,462,1622,476),'#ffae6b',7)
    # tall houseplant
    for x,y in [(1760,355),(1605,485),(1874,393),(1818,342),(1695,385),(1880,485),(1635,538)]:
        stem=bez([(1756,661),(1745,551),((x+1750)/2,y+38),(x,y)])
        stroke(d,stem,'#183343',9)
        mid=(x+1750)/2
        leaf=loop((mid,y+94),(x+15,y+95),(x+52,y+26),(x,y),(x-44,y+3),(x-46,y+71),(mid,y+94))
        poly(d,leaf,'#3a857b' if x%2 else '#418f80',5)
        stroke(d,[(mid,y+94),(x,y+28)],'#86b07c',4)
    poly(d,[(1681,591),(1825,591),(1801,731),(1701,731)],'#a74d4e',7)
    rounded(d,(1668,573,1834,616),11,'#f18c61',7)
    # frame and threshold
    rounded(d,(837,-40,1512,741),12,ink)
    rounded(d,(845,-37,1503,734),12,'#ac6552')
    d.rectangle((863,0,1483,742),'#754353')
    d.line((857,0,857,717),'#ffb564',7)
    d.rectangle((889,2,1462,732),navy)
    d.rectangle((900,38,1451,714),'#293458')
    poly(d,[(884,718),(1475,718),(1509,746),(853,746)],'#c58c69',6)
    # night outside
    grad(im,(906,42,542,675),(28,43,105),(128,157,228))
    oval(d,1084,159,64,64,'#d7eafa')
    oval(d,1105,135,57,57,'#43549d')
    rng=random.Random(4)
    for x in range(906,1435,65):
        h=rng.randrange(325,526)
        d.rectangle((x,h,x+59,623),'#394788')
        for y in range(h+15,606,31):
            for k in [12,37]:
                d.rectangle((x+k,y,x+k+8,y+13),rng.choice(['#faaf69','#5e70b2','#738ad6']))
    for k in range(28):
        x=rng.uniform(942,1415)
        oval(d,x,rng.randrange(548,620),35,rng.randrange(40,72),'#223e68')
    grad(im,(906,610,542,107),(43,69,137),(77,123,195))
    for i in range(68):
        x=rng.uniform(914,1378);y=rng.uniform(620,713)
        d.line((x,y,x+rng.randint(6,65),y),'#7ca1df',rng.randrange(1,4))
    return im

def door(im,k,t):
    d=ImageDraw.Draw(im)
    # hinge on right, panel rotates toward the camera
    a=1.055*k;ca=cos(a);sa=sin(a)
    def P(x,y):
        u=1-x/541
        q=1/(1-.27*u*sa)
        return (951+(497-541*u*ca)*q,405+(y-405)*q)
    if k>.02:
        # deterministic rain on the far side
        for i in range(195):
            y=(i*89.52+t*(905+89*(i%5)))%599+72
            x=946+((i*371.83-0.28*y-t*55)%478)
            d.line((x,y,x-10-i%6,y+32+i%12),['#accffd','#8299dc','#729ce0'][i%3],2+i%3)
        for i in range(13):
            v=(i*.15+t*2.3)%1
            x=930+i*38;y=622+(i*23)%81
            if v<.84:oval(d,x,y,3+19*v,1+5*v,None,2,'#b2daf6')
        d.polygon([(906,728),(P(0,710)[0],728),(P(0,716)[0]-40,741),(883,741)],'#8babe3')
    def box(x,y,r,b,c,w=0,ec=ink):
        poly(d,[P(x,y),P(r,y),P(r,b),P(x,b)],c,w,ec)
    box(-12,32,545,725,'#142039',6)
    box(0,34,541,719,'#2c5363',7)
    box(10,45,531,708,'#356272',4,'#5d8891')
    box(38,81,505,385,'#244155',5)
    box(50,95,492,373,'#467689',4,'#234154')
    box(72,112,471,353,'#2b5166',6)
    box(38,469,505,675,'#23435a',5)
    box(58,488,486,654,'#396a79',5,'#597e85')
    # porthole
    for size,c in [(101,'#142039'),(94,'#ca814e'),(87,'#ffce75'),(80,'#122344'),(73,'#51599e')]:
        poly(d,[P(272+size*cos(i*pi/36),232+size*sin(i*pi/36)) for i in range(72)],c)
    for x,y in [(241,189),(223,214),(275,175),(268,197),(306,196)]:
        d.line([P(x,y),P(x-13,y+37)],'#8095e0',5)
    box(263,156,281,306,'#26364f')
    box(196,224,348,241,'#26364f')
    for b in [156,556]:box(527,b,550,b+70,'#f1a759',4)
    x,y=P(81,425)
    oval(d,x,y,27,30,'#b6764c',6)
    X,Y=P(194,425)
    stroke(d,[(x,y),(X,Y)],ink,27)
    stroke(d,[(x,y),(X,Y)],'#ffba59',16)
    stroke(d,[(x,y-4),(X,Y-4)],'#ffde82',4)
    # pull strap
    strap=bez([(x,y+15),(x-12,y+130),(x+37,y+120),(x+10,y+16)])
    stroke(d,strap,ink,13);stroke(d,strap,'#f9795f',6)
    return x,y+96

def draw_dog(im,t,p,variant):
    """Draw the whole scene onto a 1920 x 1080 RGB Pillow image."""
    im.paste(room())
    again=variant=='again'
    s=t if not again else 5.48+t*1.15
    def E(a,b):return smooth(s,a,b)
    def bump(a,b,c):return E(a,b)-E(b,c)
    k=E(3.55,4.57)-E(6.57,7.3)
    k=max(0,k+.055*bump(4.35,4.69,4.98)+.035*bump(7.3,7.42,7.61))
    dx,dy=door(im,k,t)
    d=ImageDraw.Draw(im)
    turn=1-E(.35,1.68)+E(7.45,8.32)
    surprise=bump(4.29,4.66,5.89)
    tot=E(1.2,3.2)*176+E(3.6,4.55)*151-E(4.58,5.06)*165+E(5.78,6.54)*242-E(6.58,7.34)*229-E(7.6,8.3)*56
    step=E(1.2,3.2)*5+E(3.6,4.55)*3+E(4.58,5.06)*2+E(5.78,6.54)*4+E(6.58,7.34)*4+E(7.6,8.3)
    walk=(bump(1.2,1.7,3.3)+bump(3.55,4.25,5.13)+bump(5.78,6.35,7.5))
    x=526+tot
    up=bump(3,3.58,4.88)+bump(5.9,6.53,7.64)
    bounce=abs(sin(step*pi))*17+surprise*23
    y=677-bounce+3*sin(t*4)
    oval(d,x-2,824,240,24,'#713740')
    # tail
    wag=sin(t*10.5)*(.46-.31*surprise)+surprise*.86
    tx=x-135;ty=y-1
    tip=(tx-124*cos(wag-.85),ty+116*sin(wag-.85))
    arc=bez([(tx,ty),(tx-80,ty-6),(tip[0]-24,tip[1]+31),tip])
    stroke(d,arc,ink,64);stroke(d,arc,fur,50);stroke(d,arc[-6:],white,47)
    def foot(r,front=False,near=False):
        phase=step*pi+(pi if near!=front else 0)
        v=front*up
        fx=x+r+sin(phase)*31*walk-62*v
        fy=801-max(0,cos(phase))*walk*47-27*(not near)-bounce*.15
        P=[(x+r,y),(fx,fy)]
        stroke(d,P,ink,70)
        stroke(d,P,'#fff0cf' if near else '#deb887',55)
        oval(d,fx+10,fy,45,26,white if near else '#ebc493',6)
        for j in (14,27):
            d.arc((fx+j,fy,fx+j+19,fy+25),173,251,tawny,3)
    foot(-47);foot(97,True)
    # golden body
    oval(d,x-11,y-10,176,108,fur,7)
    oval(d,x+25,y+9,119,82,white)
    oval(d,x-107,y-11,67,84,fur)
    oval(d,x-117,y-37,25,15,'#ffd879')
    foot(-99,near=True)
    if up<.001:foot(91,True,True)
    else:
        # far shoulder reaches the loop
        a=x+101;b=801
        end=(a+(dx-a)*up,b+(dy-b)*up)
        stroke(d,[(x+80,y-32),end],ink,66)
        stroke(d,[(x+80,y-32),end],white,52)
        oval(d,*end,39,33,white,6)
        for off in (-8,5):d.line((end[0]+16,end[1]+off,end[0]+33,end[1]+off),tawny,3)
    hx=x+84-46*turn+23*up
    hy=y-150-58*up-22*surprise-8*sin(t*4)
    # collar
    oval(d,hx,hy+100,115,42,'#f9795f',6)
    oval(d,hx+49,hy+137,20,22,'#ffce75',5)
    # tilted head with independently moving snout
    tilt=(-.075+.07*sin(t*3.8)+.115*up-.18*surprise
          +.29*bump(7.94,8.68,9.70)-.25*bump(9.6,10.25,11.35)+.165*E(11.5,12.22))
    ca=cos(tilt);sa=sin(tilt)
    def P(a,b):return (hx+a*ca-b*sa,hy+a*sa+b*ca)
    def shape(pts,c,w=0):poly(d,[P(a,b) for a,b in pts],c,w)
    side=1-turn
    for z in [1,-1]:
        e=surprise*(1 if z==-1 else .55)
        eh=30*e+7*sin(t*6+z)
        def earshape(q):
            return [(z*(96+(a-96)*q)+(27*e*z+9*sin(t*8+z))*max(0,-b-62)/145,
                    -72+(b+72)*q+eh*max(0,-b-66)/135) for a,b in loop(
                        (46,-86),(51,-144),(101,-217),(132,-199),
                        (163,-179),(158,-61),(134,-31),(106,-22),(68,-42),(46,-86))]
        shape(earshape(1),fur,7);shape(earshape(.69),'#ff9175',3)
    # cream head and ochre patches
    shape(loop((-146,8),(-145,-170),(124,-172),(143,-17),
               (193,75),(97,127),(7,122),(-86,123),(-193,93),(-146,8)),white,8)
    shape(loop((-132,-24),(-121,-112),(-31,-130),(10+side*43,-116),
               (-29+side*53,-86),(-14+side*30,-27),(-53+side*50,-4),
               (-90,20),(-104,27),(-139,40),(-153,35),(-151,13),(-132,-24)),fur)
    shape(loop((74+side*25,-90),(118,-82),(147,-16),(143,24),
               (114,6),(114,-43),(74+side*25,-90)),fur)
    # eyes, brows and blush
    blink=0
    for when in (.74,2.9,5.31,7.27,8.73,10.58,12.63,13.77):
        blink=max(blink,max(0,1-abs(s-when)/.126))
    for z in (-1,1):
        ex=60*z+(43 if z==-1 else 47)*side
        ey=-7+7*sin(t*2+z)*.35
        X,Y=P(ex,ey)
        rad=19+6*surprise
        h=(25+6*surprise)*(1-blink)
        if h>6:
            oval(d,X,Y,rad-4*side*(z==1),h,ink)
            oval(d,X-5+5*side,Y-h*.36,6,6,'#fffdf6')
            oval(d,X+6,Y+h*.49,3,3,'#e2a291')
        else:stroke(d,[P(ex-16,ey),P(ex,ey+5),P(ex+16,ey)],ink,6)
        stroke(d,[P(ex-10,ey-45-13*surprise),P(ex+7,ey-48-13*surprise)],ink,6)
        oval(d,*P(ex+z*17,ey+40),17-side*(z==1)*6,8,'#ffac88')
    # muzzle
    a=91*side
    oval(d,*P(a,43),61,42,'#fffbde')
    nose=P(a+14*side,24)
    oval(d,*nose,29,20,ink)
    oval(d,nose[0]-7,nose[1]-7,9,4,'#836472')
    stroke(d,[P(a,38),P(a,57)],ink,5)
    mx,my=P(a,65)
    # leash hangs with inertia
    sag=sin(t*4.6)*16+cos(step*pi)*walk*28
    strap=loop((mx-33,my),(mx-22+sag,my+99),(mx+67+sag,my+216),(mx+111+sag,my+180),
               (mx+169+sag,my+134),(mx+70+sag,my+53),(mx+28,my+1))
    stroke(d,strap,ink,24);stroke(d,strap,blue,15)
    d.line(strap,'#73c7ff',3)
    stroke(d,[(mx-37,my),(mx+30,my)],ink,22)
    stroke(d,[(mx-35,my),(mx+29,my)],'#3678ec',13)
    for z in (-1,1):
        stroke(d,[P(a,52),P(a+z*13,60),P(a+z*26,53)],ink,5)
    if surprise>.15:
        for j in range(3):
            a=-.7-j*.39
            stroke(d,[(hx+200*cos(a),hy-55+165*sin(a)),(hx+(205+58*surprise)*cos(a),hy-55+(170+58*surprise)*sin(a))],'#ffce75',9)
