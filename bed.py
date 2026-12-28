"""Three views of a bedroom at midnight. All artwork is procedural.
SPDX-License-Identifier: MIT
"""
import math, random
from functools import lru_cache
from math import pi,sin,cos
from PIL import Image, ImageDraw, ImageFilter, ImageOps

ink='#131730'
rim='#342847'
gold='#ffce75'
peach='#ef8d64'
sky='#7e99e9'
soft='#fbbea0'
size=(1920,1080)

def mix(a,b,t):
    return tuple(round(i+(j-i)*t) for i,j in zip(a,b))

def E(t,l,r):
    u=max(0,min(1,(t-l)/(r-l)))
    return u*u*(3-2*u)

def bump(t,l,m,r):
    return E(t,l,m)-E(t,m,r)

def curve(*pts,n=16):
    result=[]
    for j in range(0,len(pts)-1,3):
        a,b,c,e=pts[j:j+4]
        for i in range(n+1):
            t=i/n; s=1-t
            result.append(tuple(s**3*a[k]+3*s*s*t*b[k]+3*s*t*t*c[k]+t**3*e[k] for k in (0,1)))
    return result

def path(d,pts,c,w):
    d.line(pts,c,w,joint='curve')
    for x,y in (pts[0],pts[-1]):oval(d,x,y,w/2,w/2,c)

def oval(d,x,y,a,b,c,w=0,edge=ink):
    d.ellipse((x-a,y-b,x+a,y+b),c,edge if w else None,w)

def rect(d,box,r,c,w=0,edge=ink):
    d.rounded_rectangle(box,r,c,edge if w else None,w)

def poly(d,pts,c,w=0,edge=ink):
    d.polygon(pts,c)
    if w:d.line(pts+[pts[0]],edge,w,joint='curve')

def star(d,x,y,r,c):
    poly(d,[(x+r*cos(i*pi/4)*(.23 if i%2 else 1), y+r*sin(i*pi/4)*(.23 if i%2 else 1)) for i in range(8)],c)

def grad(im,x,y,w,h,a,b):
    g=Image.new('RGB',(1,h))
    g.putdata([mix(a,b,j/(h-1)) for j in range(h)])
    im.paste(g.resize((w,h)),(x,y))

def glowmask(sz,x,y,a,b,amt):
    g=Image.new("L",sz);d=ImageDraw.Draw(g)
    for j in range(95,0,-1):
        u=j/95
        oval(d,x,y,a*u,b*u,int(amt*(1-u*u)**2))
    return g

@lru_cache(1)
def room():
    im=Image.new("RGB",size)
    grad(im,0,0,1920,1080,(28,30,66),(61,63,115))
    d=ImageDraw.Draw(im)
    for j in range(35):
        x=j*60
        d.line((x,0,x,1080),'#252950',2)
    # window frame and moonlit sky
    rect(d,(38,-40,684,631),15,ink)
    rect(d,(51,-20,672,619),14,'#5a5888')
    rect(d,(66,-20,659,607),10,'#202549')
    grad(im,80,0,563,592,(25,39,94),(116,140,223))
    im.paste('#9fb1fd',(0,0,*size),glowmask(size,296,202,201,201,128))
    for x,y in [(404,141),(227,312),(136,105),(523,271),(137,261),(183,432),(407,361)]:
        star(d,x,y,9,'#adafe5')
    rng=random.Random(28)
    for i in range(76):
        x=rng.randint(85,631);y=rng.randint(10,450)
        oval(d,x,y,1.8,1.8,'#aec4f9')
    # crescent
    poly(d,curve((310,124),(218,102),(183,235),(269,265),
                 (318,283),(364,255),(368,218),(286,254),(244,159),(310,124)),'#ffe7a6')
    for i in range(11):
        x=80+i*51;y=rng.randint(390,521)
        d.rectangle((x,y,x+50,590),'#424e9c')
        if i%3==0:d.line((x+23,y,x+23,y-40),'#394282',4)
        for j in range(y+8,570,23):
            for z in (10,28):
                d.rectangle((x+z,j,x+z+8,j+11),rng.choice(('#f0b984','#6570b5','#6f75b4')))
    for x,h in [(122,497),(439,541),(398,489),(151,530),(559,449)]:
        poly(d,[(x-69,592),(x,h),(x+69,592)],'#293666')
        d.line((x,h,x,594),ink,5)
    for x in (86,429,633):
        d.rectangle((x-9,0,x+10,596),'#1b2147')
        d.line((x+10,0,x+10,594),sky,3)
    d.rectangle((79,336,644,351),'#1b2147')
    d.line((78,334,643,334),sky,4)
    rect(d,(24,589,712,633),8,'#423860',6)
    rect(d,(23,587,710,601),5,'#8789ba',4)
    # books and potted herbs
    for x,y,w,c in [(182,561,183,'#f49b72'),(211,541,175,'#667db6'),(213,511,153,'#c9635c')]:
        rect(d,(x,y,x+w,589 if y==561 else y+24),7,c,4)
        d.line((x+15,y+5,x+15,y+18),gold,3)
        d.line((x+w-13,y+5,x+w-13,y+18),gold,3)
    for x,y in [(141,463),(173,407),(102,435),(218,457),(184,480)]:
        path(d,curve((150,543),(139,480),(x,486),(x,y)),'#1b3652',5)
        poly(d,curve((x,y+32),(x-16,y+18),(x-31,y-7),(x-10,y-28),
                     (x+21,y-23),(x+24,y+22),(x,y+32)),'#3c908f',4)
        d.line((x,y+26,x-6,y-13),'#8eb7aa',3)
    poly(d,[(98,518),(201,518),(186,587),(119,587)],'#df6e57',5)
    rect(d,(88,506,208,530),6,'#ffac74',5)
    # a small walnut pendulum clock
    rect(d,(771,145,940,455),68,'#754052',7)
    rect(d,(790,194,921,436),54,'#322848',6)
    for x in [811,898]:oval(d,x,404,4,4,gold)
    for a,c in [(107,ink),(99,'#ce7255'),(88,'#ffbd75'),(79,'#fee8c0')]:
        oval(d,855,186,a,a,c)
    for j in range(12):
        a=pi*j/6
        d.line([(855+r*cos(a),186+r*sin(a)) for r in (61,71)],rim,5)
    path(d,[(835,151),(855,186),(855,125)],ink,7)
    oval(d,855,186,8,8,'#df6e57')
    # little framed print
    rect(d,(1148,38,1395,319),14,'#99565b',8)
    rect(d,(1164,54,1378,301),7,'#ffce94',5)
    d.rectangle((1179,70,1363,286),'#6877af')
    oval(d,1284,150,44,44,'#ffdc81')
    poly(d,[(1179,157),(1203,134),(1312,250),(1363,236),(1363,286),(1179,286)],'#414885')
    poly(d,[(1179,238),(1327,172),(1363,201),(1363,286),(1179,286)],'#ef805f')
    # upholstered headboard
    rect(d,(373,500,1524,989),131,'#3e3153',8)
    rect(d,(393,520,1504,948),120,'#925261',6)
    rect(d,(406,535,1491,941),115,None,3,'#f69771')
    for y in (590,662,734):
        for x in range(525+(y==662)*54,1449,112):
            oval(d,x,y+6,9,9,'#e57e64')
            oval(d,x,y,10,10,'#61344b')
    # nightstand
    rect(d,(1485,706,1934,1088),18,'#814257',7)
    for y in (740,868):
        rect(d,(1513,y,1910,y+114),18,'#a4585c',6)
        rect(d,(1641,y+39,1788,y+62),8,'#f6ac67',4)
    rect(d,(1464,671,1934,718),14,'#d87758',6)
    rect(d,(1467,673,1931,683),5,'#ffc376')
    # lamp and dangling switch
    rect(d,(1685,294,1711,629),11,'#e7a657',6)
    oval(d,1698,611,71,58,'#ed8560',7)
    oval(d,1665,597,14,21,'#fdb27f')
    rect(d,(1608,646,1790,673),11,'#f5ac66',6)
    oval(d,1698,250,22,22,'#c38756',5)
    return im

@lru_cache(2)
def background(lit):
    im=room().copy()
    if lit:
        im.paste('#ff974f',(0,0,*size),glowmask(size,1679,411,804,668,153))
    d=ImageDraw.Draw(im)
    poly(d,[(1581,243),(1810,243),(1875,448),(1514,448)],'#ffbc62' if lit else '#886687',7)
    for j in range(8):
        x=1528+j*42;u=1590+26*j
        poly(d,[(x,447),(u,247),(u+11,247),(x+21,447)],'#ffce75' if lit else '#9e7a8d')
    oval(d,1695,448,182,23,'#ffeb97' if lit else '#594966',6)
    oval(d,1695,449,147,14,'#fffbd5' if lit else '#6b5c80')
    return im

def curtain(d,t):
    x=38*sin(1.72*t)+17*cos(2.1*t)
    # flowing fabric, breeze at the lower edge
    for i,c in enumerate(['#8688c0','#6467a4','#7477bc','#515797','#6c73b0','#434780']):
        a=470+37*i
        poly(d,curve((a,-10),(a+5,225),(a-111+x,389),(a-55+x,629+i*7),
               (a-13+x,682+i*7),(a+57+x,570+i*5),(a+77+x,621+i*6),
               (a+62+x,408),(a+112,210),(a+55,-10)),c)
    # pendulum
    a=.288*sin(t*pi)
    x,y=855+115*sin(a),279+115*cos(a)
    path(d,[(855,279),(x,y)],'#f4a961',8)
    oval(d,x,y,26,26,'#fec965',4)
    oval(d,x-6,y-9,9,6,'#fff3aa')
    for i,(x,y) in enumerate([(199,174),(347,78),(145,284),(372,303)]):
        star(d,x,y,10+6*sin(i+2*t),'#ffedba')

def pillow(d,x,y,w,h):
    def point(a,b):
        return (x+a*w,y+b*h)
    pts=curve((-1,-1),(-.92,-1.15),(-.75,-.72),(-.66,-.78),
            (-.2,-.99),(.6,-.77),(.77,-.95),(.98,-1.17),(1.08,-.98),(.98,-.79),
            (.88,-.5),(1.16,.6),(.99,.99),(.8,1.05),(.3,.88),(-.29,.98),
            (-.96,1.04),(-1.09,.83),(-.95,.65),(-1.08,.06),(-.86,-.55),(-1,-1))
    poly(d,[point(*a) for a in pts],'#8286bb',7)
    poly(d,[point(a*.945,b*.89) for a,b in pts],'#d3cbdb',4,'#afa4c4')
    path(d,[point(-.8,-.61),point(-.7,-.4),point(-.48,-.32)],'#afb1d1',7)

def blanket(d,t,empty):
    # scalloped, stitched quilt
    wave=4.5*sin(t*2.2) if not empty else 0
    pts=curve((-70,771),(184,678),(492,739),(752,776+wave),
              (1065,803+wave),(1309,689),(1535,754),(1682,809),(1833,942),(1860,1120))
    poly(d,pts+[(-80,1110)],'#374c88',8)
    for x in range(0,1681,119):
        y=843+31*cos(.006*x)+wave
        star(d,x,y,12,'#98ace3')
        path(d,[(x-44,y+40),(x+12,y+128),(x+72,y+56)],'#596aa3',6)
    poly(d,pts+[(x-17,y+67) for x,y in pts[::-1]],'#707cb1',6)
    path(d,[(x-5,y+21) for x,y in pts],'#9ea5cc',4)
    path(d,[(x-8,y+46) for x,y in pts],'#d2c9d0',3)

def face(d,hx,hy,angle,bl,open_mouth,gaze,t):
    ca=cos(angle);sa=sin(angle)
    def P(x,y):return hx+ca*x-sa*y,hy+sa*x+ca*y
    def shape(pts,c,w=0,edge=ink):poly(d,[P(x,y) for x,y in pts],c,w,edge)
    def line(pts,c,w):path(d,[P(x,y) for x,y in pts],c,w)
    def circle(x,y,a,b,c,w=0,edge=ink):
        shape([(x+a*cos(i*pi/30),y+b*sin(i*pi/30)) for i in range(60)],c,w,edge)
    # ears
    for z in [-1,1]:
        circle(z*205,50,39,47,'#f9a882',8)
        line(curve((z*205,60),(z*224,29),(z*231,44),(z*234,49)),'#c06a5e',6)
    # rounded jaw
    shape(curve((-209,-13),(-223,-242),(211,-251),(211,-2),
             (221,141),(113,205),(1,206),(-147,207),(-221,126),(-209,-13)),soft,8)
    shape(curve((-201,-44),(-139,-82),(-77,-9),(-11,-64),
                (50,-92),(83,-50),(147,-79),(157,-66),(183,-48),(203,-25),
                (209,-183),(-129,-343),(-201,-44)),'#e4917d')
    # cottony hair silhouette
    hair=curve((-199,25),(-203,-25),(-178,-27),(-151,-74),
              (-115,-34),(-73,-40),(-29,-91),(-47,-54),(-9,-35),(46,-83),
              (87,-66),(125,-82),(141,-114),(151,-48),(198,-42),(203,28),
              (231,-2),(224,-52),(219,-57),(283,-96),(239,-158),(199,-146),
              (226,-198),(174,-245),(139,-197),(121,-261),(69,-269),(37,-233),
              (7,-300),(-67,-277),(-96,-228),(-125,-243),(-176,-213),(-168,-173),
              (-206,-205),(-265,-168),(-224,-123),(-264,-117),(-273,-40),(-223,-44),
              (-222,-12),(-206,29),(-199,25))
    shape(hair,'#272441',10)
    for a,b,r in [(-174,-139,40),(-114,-171,44),(-49,-207,52),(44,-189,35),(139,-157,31)]:
        line(curve((a-r,b+15),(a-r*.1,b-23),(a+22,b-7),(a+r*.52,b+5)),'#414568',13)
        line(curve((a-r*.5,b+18),(a-r*.12,b-2),(a+9,b+12),(a+r*.34,b+17)),'#383a5a',7)
    # sleepy eyes, thick round frames, eyebrows and blush
    for z in [-1,1]:
        cx=-10+z*94+gaze*11;cy=29
        circle(cx+z*13,95,42,19,'#f18d77')
        for j in [-1,0,1]:
            x=cx+z*14+j*16
            line([(x,90),(x-5,101)],'#d76e68',4)
        line(curve((cx-37,-30),(cx-14,-44-open_mouth*8),(cx+19,-46-open_mouth*12),(cx+37,-30)),ink,11)
        o=1-bl
        if o>.07:
            b=41*o
            # lower lid stays in place while upper drops
            ey=cy+29-b
            circle(cx,ey,38,b,'#fef3cf',4)
            circle(cx+gaze*15,ey+5*o,19,27*o,ink)
            if o>.25:
                circle(cx+gaze*15-6,ey-4,6,6,'#fffbe5')
            line(curve((cx-40,ey+1),(cx-29,ey-b*1.33),(cx+24,ey-b*1.31),(cx+40,ey+1)),ink,7)
        else:
            line(curve((cx-34,46),(cx-9,61),(cx+22,63),(cx+36,46)),ink,7)
        circle(cx,cy,81,69,None,10)
        line(curve((cx-65,cy-4),(cx-62,cy-26),(cx-52,cy-36),(cx-42,cy-40)),'#fff0c7',6)
        line([(cx-67,cy+12),(cx-66,cy+16)],'#fff1d5',5)
        line([(cx+80*z,cy-1),(z*211,6)],ink,11)
    cx=-10+gaze*11
    line(curve((cx-14,26),(cx-4,16),(cx+6,16),(cx+14,26)),ink,8)
    line(curve((cx,58),(cx-17,65),(cx-15,70),(cx-2,73)),'#c7655b',6)
    if open_mouth>.04:
        s=open_mouth
        circle(cx,111+16*s,20+12*s,6+38*s,'#6a3045',6)
        if s>.4:circle(cx,110+42*s,15*s,7*s,'#e8827c')
    else:
        line(curve((cx-22,122),(cx-10,111),(cx+5,111),(cx+21,121)),ink,7)

def phone(d,x,y,r,bright):
    ca=cos(r);sa=sin(r)
    def P(a,b):return (x+a*ca-b*sa,y+a*sa+b*ca)
    shell=curve((-50,-120),(-64,-120),(-72,-113),(-72,-98),
                (-72,-30),(-72,53),(-72,98),(-72,116),(-60,120),(-51,120),
                (-14,120),(22,120),(52,120),(65,120),(72,109),(72,99),
                (72,35),(72,-29),(72,-99),(72,-117),(63,-120),(50,-120))
    poly(d,[P(a+10,b-3) for a,b in shell],'#b9ebff' if bright else '#5d6488',6)
    poly(d,[P(a,b) for a,b in shell],'#466593',7)
    poly(d,[P(a*.91,b*.935) for a,b in shell],'#6a84ac')
    for a,b in [(-36,-78),(0,-78),(-36,-42)]:
        oval(d,*P(a,b),16,16,ink,3,'#294065')
        oval(d,*P(a-3,b-5),5,5,'#8099d1')
    oval(d,*P(2,-43),5,5,'#e5dcbf')
    star(d,*P(4,17),22,'#f5ca7c')
    for j in range(3):
        a=P(-76,47+j*20);b=P(-39+j*6,46+j*20)
        path(d,[a,b],ink,29);path(d,[a,b],soft,20)
    oval(d,*P(78,52),19,37,soft,6)

@lru_cache(1)
def night_map():
    table=[]
    for k in (.40,.52,.84):
        table.extend(min(255,round(i*k)+5) for i in range(256))
    return table

@lru_cache(1)
def pool():
    return glowmask((910,760),447,396,438,355,209)

@lru_cache(1)
def moon_mask():
    return glowmask((290,323),184,198,140,130,325)

def draw_bed(im,t,p,variant):
    """Draw in place on 1920 × 1080 RGB canvas, t in seconds."""
    empty=variant=='empty';tired=variant=='tired'
    awake=variant=='light'
    lit=1-E(t,5.18,5.24) if awake else (.04+.42*E(t,1.7,6.8)) if empty else 0
    if lit==1 or lit==0:im.paste(background(bool(lit)))
    else:im.paste(Image.blend(background(False),background(True),lit))
    d=ImageDraw.Draw(im)
    curtain(d,t)
    switch=bump(t,4.96,5.18,5.42) if awake else 0
    sx=1553+5.5*sin(t*3)*switch
    sy=552+37*switch
    path(d,[(1551,453),(sx,sy)],gold,5)
    oval(d,sx,sy,12,18,'#ef8955',4)
    pillow(d,752,706,314,155)
    pillow(d,1188,696,277,153)
    if not empty:
        reach=(E(t,4.13,4.94)-E(t,5.28,5.99)) if awake else 0
        ready=E(t,5.85,6.68) if awake else 1
        on=E(t,6.46,6.60) if awake else 1
        yawn=(bump(t,.77,2.47,4.49)+.18*bump(t,6.5,7.7,8.58)) if tired else 0
        drop=(bump(t,4.6,5.9,6.3)+.65*bump(t,6.88,7.49,8.14)) if tired else .46*bump(t,2.1,3.45,4.5)
        breath=sin(2.76*t)
        look=-.76*ready+.63*reach-.17
        tilt=.045+.07*sin(1.7*t)-.16*ready+.18*yawn-.24*drop
        hx=1049+6*breath-21*drop+28*reach
        hy=422+6*breath+30*drop-29*yawn+9*ready
        # cotton tee
        poly(d,curve((995,541),(798,535),(786,622),(731,739),
                 (701,816),(1151,835),(1318,791),
                 (1308,595),(1254,535),(1107,532)),'#fff2d5',8)
        path(d,curve((934,562),(968,712),(1114,688),(1159,555)),'#d9bbad',12)
        path(d,[(952,724),(933,799)],'#e3c7b9',7)
        path(d,[(1157,743),(1169,783)],'#e3c7b9',7)
        # right forearm and reaching hand
        ex=1307+94*reach;ey=747-61*reach
        handx=1171+382*reach+4*switch
        handy=830-279*reach+37*switch
        arm=[(1229,631),(ex,ey),(handx,handy)]
        path(d,arm,ink,91);path(d,arm,soft,75)
        path(d,arm[:2],ink,118);path(d,arm[:2],'#fff4dc',103)
        oval(d,handx,handy,48,38,soft,7)
        path(d,[(handx-10,handy+7),(handx+20,handy-13)],'#dd8874',6)
        path(d,[(handx+7,handy+18),(handx+31,handy+1)],'#dd8874',6)
        if not tired:
            bl=.32+.33*(1-ready)+.31*drop-.42*reach-.29*on
            times=(.84,2.57,3.72,5.33,6.25,7.67)
        else:
            bl=.24+.79*yawn+.88*drop+.1*sin(t*3)
            times=(.55,4.18,5.70,6.9,7.55,8.33)
        for a in times:bl=max(bl,bump(t,a-.15,a,a+.13))
        face(d,hx,hy,tilt,min(1,max(.01,bl)),yawn,look,t)
        # forearm and handset
        px=740+49*ready-9*drop+6*breath
        py=957-319*ready+41*yawn+39*drop+4*cos(t*2.3)
        path(d,[(826,716),(752,812),(px-35,py+78)],ink,95)
        path(d,[(826,716),(752,812),(px-35,py+78)],soft,82)
        path(d,[(849,651),(816,715)],ink,119)
        path(d,[(849,651),(816,715)],'#fff1dc',105)
        phone(d,px,py,-.22+.07*breath+.15*drop,on>.28)
    blanket(d,t,empty)
    if lit<1:
        # shift the palette, keeping the window cool
        night=im.point(night_map())
        if lit>0:night=Image.blend(night,im,lit)
        im.paste(night)
        im.paste(background(False).crop((93,0,383,323)),(93,0),moon_mask())
        for i,(x,y) in enumerate([(199,174),(347,78),(145,284),(372,303)]):
            star(d,x,y,10+6*sin(i+2*t),'#ffedba')
    if not empty and on>0:
        # bounced light follows the raised handset
        q=(int(px-330),int(py-431))
        box=(q[0],q[1],q[0]+910,q[1]+760)
        crop=im.crop(box)
        level=on*(.95+.035*sin(t*4.5)+.015*sin(t*8))
        lut=[min(255,int(i*k+j)) for k,j in ((1.58,51),(1.45,80),(1.13,92)) for i in range(256)]
        im.paste(Image.blend(crop,crop.point(lut),level),q,pool())
