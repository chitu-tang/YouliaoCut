"""Last dish of the night. Original Pillow animation, SPDX-License-Identifier: MIT."""
from PIL import Image, ImageDraw
from math import sin,cos,pi
from functools import lru_cache
K='#17213c'
def oval(d,x,y,a,b,c,w=0,e=K):
    d.ellipse((x-a,y-b,x+a,y+b),c,e if w else None,w)
def box(d,x,y,r,b,c,w=0,k=12):
    d.rounded_rectangle((x,y,r,b),k,c,K if w else None,w)
def poly(d,a,c,w=0):
    d.polygon(a,c)
    if w:d.line(a+[a[0]],K,w,joint='curve')
def path(d,a,c,w):
    d.line(a,c,w,joint='curve')
    for x,y in (a[0],a[-1]):oval(d,x,y,w/2,w/2,c)
def E(t,l,r):
    z=max(0,min(1,(t-l)/(r-l)))
    return z*z*(3-2*z)
def spark(d,x,y,r,c):
    poly(d,[(x+r*cos(i*pi/4)*(.24 if i%2 else 1),y+r*sin(i*pi/4)*(.24 if i%2 else 1)) for i in range(8)],c)
@lru_cache(1)
def scene():
    im=Image.new("RGB",(1920,1080),'#202a50')
    d=ImageDraw.Draw(im)
    for i in range(12):
        for j in range(5):
            x=170*i;y=125*j
            box(d,x,y,x+165,y+120,'#444e81',0,6)
            d.line((x+15,y+7,x+151,y+7),'#626698',3)
    box(d,432,-41,1371,426,'#8c555c',8)
    box(d,458,-26,1345,396,'#1a2855',7)
    for y in range(394):
        d.line((469,y,1333,y),(31+y//6,42+y//6,99+y//5))
    oval(d,1140,125,54,54,'#ffde8b')
    oval(d,1155,111,49,49,'#313e80')
    for i in range(26):spark(d,497+i*30,35+(i*97)%192,4+i%4,'#ccd4ff')
    for i in range(15):
        x=470+i*57;y=230+(i*149)%96
        d.rectangle((x,y,x+56,391),'#2e416e')
        for j in range(y+15,380,24):
            for a in [12,32]:
                d.rectangle((x+a,j,x+a+10,j+10),'#ffbf73' if (a+j)%3 else '#6678bf')
    box(d,893,-20,927,400,'#754d61',5)
    box(d,399,386,1401,425,'#c07c62',6)
    # wall clock
    for a,c in [(129,K),(121,'#ef795c'),(104,K),(97,'#ffdda7')]:oval(d,246,229,a,a,c)
    for j in range(12):
        a=j*pi/6
        d.line([(246+r*cos(a),229+r*sin(a)) for r in (76,88)],K,6)
    path(d,[(218,181),(246,229),(246,152)],K,10)
    oval(d,246,229,10,10,'#e77253')
    # hanging pendant
    path(d,[(1616,-16),(1616,103)],K,16)
    oval(d,1616,121,49,42,'#d66053',6)
    poly(d,[(1569,104),(1664,104),(1779,257),(1446,257)],'#f9795f',7)
    oval(d,1613,256,166,28,'#ffdf87',7)
    oval(d,1613,257,138,18,'#fff5c5')
    poly(d,[(0,556),(1920,556),(1920,1080),(0,1080)],'#c5795b',6)
    for y in [579,672,818,985]:d.line((0,y,1920,y),'#945057',5)
    # sink
    for j,c in enumerate((K,'#b3c5db','#677999',K,'#36486e')):
        box(d,295+j*14,579+j*12,1266-j*14,935-j*12,c,0,88-j*8)
    box(d,363,705,1197,891,'#5b91b6',5,65)
    for j in range(14):
        x=453+j*46;y=751+j*91%110
        d.line((x,y,x+55,y),'#90c7db',3)
    # brushed steel faucet
    arc=[(638-154*cos(i*pi/50),316-145*sin(i*pi/50)) for i in range(51)]
    pipe=[(484,570)]+arc+[(792,353)]
    for c,w in [(K,68),('#b9c9de',54),('#7485ac',30),('#e6f2ef',10)]:path(d,pipe,c,w)
    box(d,746,319,839,394,'#859ac1',7)
    box(d,754,353,831,377,'#dce8db',4)
    box(d,429,491,542,580,'#9cadc6',7)
    # soap dispenser
    box(d,135,412,183,513,'#a95457',6)
    box(d,76,401,197,428,'#f28867',5)
    box(d,86,467,235,641,'#368a8c',7,38)
    box(d,99,520,222,587,'#fede99',4)
    spark(d,159,553,22,'#ec7859')
    # dish rack
    box(d,1281,645,1826,808,'#6b8197',7,23)
    for j in range(11):
        x=1307+j*46
        path(d,[(x,688),(x,532)],K,16)
        path(d,[(x,688),(x,532)],'#a8bcc8',7)
    for x in [1738,1675]:
        oval(d,x,545,48,157,'#f6d197',6)
        oval(d,x-8,545,26,123,'#fff0d5',6)
    return im

def draw_kitchen(im,t,p,variant):
    im.paste(scene())
    d=ImageDraw.Draw(im)
    shut=E(t,3.79,4.09);on=1-E(t,3.88,4.24)
    path(d,[(484,528),(382+34*shut,436+98*shut)],K,40)
    path(d,[(484,528),(382+34*shut,436+98*shut)],'#ced3e4',26)
    if on:
        for i in range(6):
            x=768+i*9
            d.line([(x+3*sin(t*35+j*.7+i),394+j*9) for j in range(int(38*on)+1)],['#abecf7','#79bfef','#f6ffff'][i%3],9)
    else:
        a=(t-4.24)%1.4
        if a<1.1:
            y=395+1095*max(0,a-.45)**2
            oval(d,793,y,8,8+7*min(1,a/.45),'#a6e1f0',2)
        else:oval(d,793,832,185*(a-1.1),44*(a-1.1),None,4,'#addbe7')
    # forearms
    move=E(t,4.85,6.87)
    lift=E(t,4.26,5.6)-E(t,6.15,6.89)
    rub=1-E(t,2.9,3.6)
    x=788+687*move+28*sin(t*4)*rub
    y=608-209*lift+12*sin(t*7)*rub-29*move
    a=.11*sin(t*5)*rub-.39*lift+.21*move
    def P(i,j):return x+i*cos(a)-j*sin(a),y+i*sin(a)+j*cos(a)
    def arm(X,Y,z):
        u=X+z*200
        for c,w in [(K,133),('#f8b48e',119)]:path(d,[(X,Y),(u,1098)],c,w)
        for c,w in [(K,165),('#e46853',151)]:path(d,[(X+z*126,Y+(1098-Y)*.63),(u,1098)],c,w)
        oval(d,X,Y,71,63,'#f9b78e',6)
    finish=E(t,6.94,7.84)
    left=E(t,2.9,3.77)-E(t,4.12,4.96)
    X,Y=P(-167,57)
    X+=(395+32*shut-X)*left-258*finish
    Y+=(452+85*shut-Y)*left+704*finish
    arm(X,Y,-1)
    # china bowl
    rim=[P(211*cos(i*pi/40),54*sin(i*pi/40)) for i in range(80)]
    poly(d,[P(211*cos(i*pi/60),179*sin(i*pi/60)) for i in range(61)],'#fff0d7',8)
    for rad,c in [(144,K),(132,'#c0d3e9')]:
        path(d,[P(rad*cos(i*pi/40),34*sin(i*pi/40)+98) for i in range(41)],c,5)
    poly(d,rim,'#bbd5e2',8)
    poly(d,[P(195*cos(i*pi/40),41*sin(i*pi/40)) for i in range(80)],'#ebf2ef')
    for j in range(3):
        oval(d,X+29-j*4,Y-25+j*26,39,16,'#ffc09b',4)
    X,Y=P(176,69)
    X+=-151*rub+69*cos(8*t)*rub+119*finish
    Y+=-96*rub+17*sin(8*t)*rub+704*finish
    if rub>.1:
        box(d,X-113,Y-33,X+57,Y+47,'#ffce75',5)
        for i in range(10):oval(d,X-91+17*i,Y+30+sin(i*37+t*7)*15,14,14,'#e4fafa',2,'#9cbcd5')
    arm(X,Y,1)
    for j in range(3):oval(d,X-41,Y-26+26*j,44,15,'#ffbf96',4)
    for i in range(9):
        h=(t*1.6+i*.26)%1
        if on>.04:
            u,v=P(-93+24*i,-12)
            oval(d,u+sin(i*42)*68*h,v-93*sin(h*pi),5+i%6,6+i%6,'#d5f2fc')
    if t>4.52 and t<6.22:
        for i in range(4):
            r=(t*1.8+i*.3)%1
            u,v=P(-142+51*i,166)
            oval(d,u-190*r*lift,v+r*r*343,5,11,'#beeefc')
    for x1 in (1309,1380,1602,1779):
        path(d,[(x1,753),(x1,638)],K,22)
        path(d,[(x1,753),(x1,638)],'#a7bed0',10)
    box(d,1283,727,1824,776,'#d8dfda',7)
    if 6.76<t<7.93:
        for j in range(3):spark(d,1291+93*j,483-84*(j%2),31*max(0,sin((t-6.76)*2.8-j*.51)),'#fff6b8')
