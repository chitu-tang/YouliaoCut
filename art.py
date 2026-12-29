"""A small, original set of timed 16:9 illustrations. Coordinates are 1920 × 1080."""
from __future__ import annotations
from functools import lru_cache
import math
from pathlib import Path
import random
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

W,H=1920,1080
GOLD='#FFCF75'
INK='#142039'
CREAM='#FFF1D7'
CORAL='#FA8068'
MINT='#82DFCC'
PALE='#BCD4EB'
OUT='#10172f'
TYPE=Path(__file__).parent/'assets'/'ZCOOLKuaiLe-Regular.ttf'
def ease(x):
    x=max(0,min(1,x))
    return x*x*(3-2*x)
@lru_cache(maxsize=140)
def font(size):
    return ImageFont.truetype(str(TYPE),size=max(8,int(size)))
@lru_cache(maxsize=2000)
def fit(text,size,limit):
    w=font(size).getlength(text)
    return max(9,int(size*min(1,limit/(w or 1))))
def say(d,xy,text,size,fill=CREAM,limit=1620,anchor='mm',stroke=0,edge=OUT):
    if not text:return
    msg=str(text).replace('\n',' ')
    d.text(xy,msg,font=font(fit(msg,int(size),limit)),anchor=anchor,fill=fill,stroke_width=stroke,stroke_fill=edge)
def line(d,p,color,w=5):
    d.line(p,fill=color,width=w,joint='curve')
def circle(d,x,y,r,fill,outline=None,w=3):
    d.ellipse((x-r,y-r,x+r,y+r),fill=fill,outline=outline,width=w)
def gleam(d,x,y,r,col=GOLD):
    d.polygon([(x,y-r),(x+r*.2,y-r*.2),(x+r*.7,y),(x+.2*r,y+.2*r),
               (x,y+r),(x-.2*r,y+.2*r),(x-.7*r,y),(x-.2*r,y-.2*r)],fill=col)
def crescent(d,x,y,r,bg):
    circle(d,x,y,r,GOLD)
    circle(d,x+.37*r,y-.31*r,.94*r,bg)
@lru_cache(maxsize=4)
def sky(kind=0):
    pal=[('#111835','#384977','#1c274d'),('#201939','#674058','#202042'),('#0B2537','#2a5966','#14253b')][kind%3]
    strip=Image.new('RGB',(1,3))
    for y,c in enumerate(pal):strip.putpixel((0,y),tuple(bytes.fromhex(c[1:])))
    bg=strip.resize((W,H),Image.Resampling.BILINEAR)
    d=ImageDraw.Draw(bg)
    rng=random.Random(16+kind)
    for _ in range(185):
        x,y=rng.randrange(W),rng.randrange(870)
        r=rng.choice([1,1,2,2,3])
        circle(d,x,y,r,rng.choice(['#8193B7','#596289','#909DC8']))
    for k,c in enumerate(('#243158','#182446','#101933')):
        x=-80
        while x<W:
            y=rng.randrange(678+75*k,822+72*k)
            w=rng.randrange(53,145)
            d.rectangle((x,y,x+w,H),fill=c)
            if rng.random()<.4:
                line(d,[(x+14,y-32),(x+14,y)],c,7)
            for a in range(x+10,x+w-8,20):
                for b in range(y+19,1020,27):
                    if rng.random()<.23:
                        d.rectangle((a,b,a+6,b+10),fill=rng.choice(['#495d87','#ae8562','#534653']))
            x+=w+rng.randrange(1,9)
    return bg
def skyframe(t,kind=0):
    im=sky(kind).copy()
    d=ImageDraw.Draw(im)
    for j,(x,y) in enumerate([(206,283),(1677,332),(1550,137),(360,138),(447,662),(1815,604)]):
        gleam(d,x,y,14+7*math.sin(j+t*2),PALE if j%2 else GOLD)
    return im

def watch(d,x,y,r,hour,minute):
    circle(d,x+4,y+18,r,OUT)
    circle(d,x,y,r,CORAL,OUT,8)
    circle(d,x,y,r*.925,CREAM,OUT,6)
    for j in range(60):
        a=j*math.pi/30
        a1=r*(.73 if j%5==0 else .81)
        d.line((x+a1*math.sin(a),y-a1*math.cos(a),x+r*.85*math.sin(a),y-r*.85*math.cos(a)),fill=INK,width=7 if j%5==0 else 2)
    for u,sz,w,col in [(hour/12+minute/720,.46,22,INK),(minute/60,.66,14,INK)]:
        a=2*math.pi*u
        ex,ey=x+r*sz*math.sin(a),y-r*sz*math.cos(a)
        line(d,[(x,y),(ex,ey)],col,w)
        circle(d,ex,ey,w/2,col)
    circle(d,x,y,19,CORAL,INK,5)
def city_title(im,s,t,p):
    d=ImageDraw.Draw(im)
    x,y=1430,365+12*math.sin(t*.75)
    # A rim of light surrounds the moon.
    for r,c in [(277,'#3e4e77'),(251,'#516086'),(230,'#6f748f'),(212,'#FFDF9C')]:
        circle(d,x,y,r,c)
    for cx,cy,r in [(1370,270,32),(1450,345,12),(1540,408,44),(1490,430,20)]:
        circle(d,cx,cy,r,'#F6CD88')
    for j in (0,1):
        xx=1090+425*j+35*math.sin(t*.37+j)
        yy=487+99*j
        for a,b,r in [(0,0,42),(62,-23,66),(126,-12,54),(177,0,36)]:
            circle(d,xx+a,yy+b,r,'#7583AE')
        d.rounded_rectangle((xx-56,yy-9,xx+239,yy+40),radius=24,fill='#7583AE')
    a=s.get('lines') or split_short(s['heading'])
    for i,txt in enumerate(a[:3]):
        yy=472+(i-(min(3,len(a))-1)/2)*161+54*(1-ease((t-.09*i)/.55))
        say(d,(148,yy+8),txt,145,OUT,970,'lm',6)
        say(d,(148,yy),txt,145,GOLD if i==len(a)-1 else CREAM,970,'lm',2,CREAM if i!=len(a)-1 else GOLD)
    if s.get('sub'):say(d,(158,739),s['sub'],49,PALE,1170,'lm')
def split_short(txt):
    if len(txt)<9:return [txt]
    n=(len(txt)+1)//2
    return [txt[:n],txt[n:]]
def bubbles(d,s,t,p):
    msgs=s.get('messages') or [s['heading'],s.get('sub') or s['text']]
    msgs=msgs[:4]
    for j,m in enumerate(msgs):
        u=ease((p-j*.68/len(msgs))/.09)
        if u<=0:continue
        x=306 if j%2==0 else 1614
        y=466+(j-(len(msgs)-1)/2)*160+int(54*(1-u))
        w=min(1050,round(font(62).getlength(m))+116)
        xa=x if j%2==0 else x-w
        c=CREAM if j%2==0 else MINT
        d.rounded_rectangle((xa,y-60,xa+w,y+60),radius=42,fill=c)
        direction=1 if j%2 else -1
        d.polygon([(x-direction*15,y+15),(x+direction*28,y+45),(x-direction*34,y+41)],c)
        circle(d,x+direction*98,y,45,CORAL if not j%2 else GOLD,INK,4)
        for dx in [-11,11]:circle(d,x+direction*98+dx,y-5,5,INK)
        d.arc((x+direction*98-13,y-5,x+direction*98+13,y+17),10,170,INK,3)
        say(d,(xa+w/2,y-2),m,62,INK,w-68)
def note(d,s,t,p):
    d.rounded_rectangle((287,186,1653,812),radius=20,fill=OUT)
    d.rounded_rectangle((270,166,1636,790),radius=20,fill='#FAEBCF')
    for y in range(314,762,95):line(d,[(272,y),(1634,y)],'#D9D1BA',2)
    for x in range(378,1590,117):
        circle(d,x,218,14,'#8a8175')
        d.rounded_rectangle((x-8,137,x+7,218),8,fill='#c0c5cb',outline=INK,width=3)
    say(d,(360,292),s.get('label','读到这里'),45,'#855246',1140,'lm')
    u=ease((p-.13)/.38)
    if u>0:
        d.polygon([(352,429),(352+1195*u,420),(339+1195*u,487),(345,498)],GOLD)
    say(d,(960,426),s['heading'],99,INK,1198)
    say(d,(960,572),s['sub'],62,'#293B55',1165)
    say(d,(960,716),s.get('source',''),35,'#645561',1200)
def vector(im,s,t,p):
    d=ImageDraw.Draw(im)
    k=s['kind']
    h,sub=s['heading'],s['sub']
    u=ease(t/.55)
    if k in ('moon','cover'):city_title(im,s,t,p)
    elif k=='clock':
        start=s.get('minute',0)
        end=s.get('to_minute',start+1)
        m=start+(end-start)*ease((p-.17)/.65)
        watch(d,533,467,295,s.get('hour',11),m)
        say(d,(943,411+40*(1-u)),h,110,GOLD,844,'lm')
        say(d,(948,575),sub,60,CREAM,826,'lm')
    elif k=='chat':bubbles(d,s,t,p)
    elif k=='paper':note(d,s,t,p)
    elif k in ('list','bars'):
        say(d,(960,211),h,84,CREAM,1480)
        items=s['items']
        for i,txt in enumerate(items):
            y=338+i*105+(5-len(items))*46
            a=ease((p-i*.54/len(items))/.2)
            if not a:continue
            if k=='bars':
                v=s['values'][i]
                b=910*v/(max(s['values']) or 1)
                say(d,(510,y),txt,56,CREAM,389,'rm')
                d.rounded_rectangle((557,y-25,557+max(3,b*a),y+25),24,[MINT,GOLD,CORAL][i%3])
                say(d,(604+b*a,y),f"{v:g}"+s.get('unit',''),56,CREAM,238,'lm')
            else:
                x=365-72*(1-a)
                circle(d,x,y,35,GOLD)
                say(d,(x,y),str(i+1),45,INK)
                say(d,(x+98,y),txt,62,CREAM,1090,'lm')
    elif k=='turn':
        say(d,(960,211),h,86,CREAM,1420)
        u=ease((p-.16)/.21)
        v=ease((p-.49)/.32)
        x=362
        for i in range(60):
            a=2*math.pi*i/60
            col=GOLD if i<5 and u*5>=i else MINT if i>=5 and (i-4)<=v*55 else '#526682'
            line(d,[(x+167*math.sin(a),503-167*math.cos(a)),(x+222*math.sin(a),503-222*math.cos(a))],col,12)
        say(d,(x,503),s.get('label',''),54,CREAM,283)
        for j,txt in enumerate(s['pair']):
            a=ease((p-(.1 if not j else .48))/.14)
            if a:
                say(d,(739+85*(1-a),419+j*198),txt,84,[GOLD,MINT][j],1085,'lm')
    elif k=='compare':
        v=ease((p-.25)/.18)
        a=s.get('pair') or [h,sub or s['text']]
        for j,x in enumerate([535,1385]):
            col=[MINT,GOLD][j]
            y=432+int(59*(1-(v if j else u)))
            circle(d,x,y-114,68,col)
            say(d,(x,y-118),['A','B'][j],76,OUT)
            say(d,(x,y+80),a[j],99,col,726)
        say(d,(960,492),'/',110,PALE)
        say(d,(960,730),s.get('label',''),57,CREAM,1400)
    elif k=='stat':
        say(d,(960,290),s.get('label',''),60,PALE)
        say(d,(960,445),h,round(163+27*u),GOLD,1440)
        say(d,(960,660),sub,68,CREAM,1460)
    elif k=='chapter':
        say(d,(960,300),s.get('label',f"{s['number']:02}"),116,GOLD,1200)
        line(d,[(960-450*u,406),(960+450*u,406)],CORAL,8)
        say(d,(960,544),h,110,CREAM,1500)
        say(d,(960,705),sub,56,PALE)
    else:
        if k=='quote':say(d,(250,284),'“',274,GOLD)
        say(d,(960,433+40*(1-u)),h,118,GOLD if k=='focus' else CREAM,1440)
        w=min(610,font(105).getlength(h)*.48)
        a=ease((t-.24)/.6)
        line(d,[(960-w,524),(960-w+2*w*a,518)],CORAL,10)
        say(d,(960,641+30*(1-u)),sub,65,CREAM,1500)
    return im

@lru_cache(maxsize=64)
def logo(txt):
    d0=font(38)
    w=round(d0.getlength(txt))+105
    out=Image.new('RGBA',(w,69))
    d=ImageDraw.Draw(out)
    d.rounded_rectangle((0,0,w-1,68),34,(12,21,43,178))
    gleam(d,37,34,19,GOLD)
    say(d,(72,32),txt,38,CREAM,w-90,'lm')
    return out
@lru_cache(maxsize=1)
def shade():
    a=Image.new('RGBA',(1,287))
    for y in range(287):a.putpixel((0,y),(6,11,23,round(157*(y/286)**1.32)))
    return a.resize((W,287))
@lru_cache(maxsize=230)
def caption_img(txt,key,step):
    fs=fit(txt,74,1650)
    box=Image.new('RGBA',(1830,156))
    d=ImageDraw.Draw(box)
    a,b,c=txt.partition(key) if key else (txt,'','')
    size=int(fs*(1+.1*math.sin(step*math.pi/6)))
    parts=[(a,fs,CREAM),(b,size,GOLD),(c,fs,CREAM)]
    xx=(1830-sum(font(f).getlength(v) for v,f,_ in parts))/2
    for v,f,color in parts:
        if v:
            say(d,(xx,82),v,f,'#0C142B',1790,'lm',8,'#0C142B')
            say(d,(xx,76),v,f,color,1790,'lm',5,'#0C142B')
            xx+=font(f).getlength(v)
    return box
def overlay(im,s,cues,now):
    if s.get('kind')=='material' and any(c['kind'] in ('ai_video','ai_image') for c in s['clips']):
        d=ImageDraw.Draw(im)
        d.rounded_rectangle((1660,48,1856,106),18,OUT)
        say(d,(1758,77),'含 AI 画面',30,CREAM,174)
    if s.get('channel'):
        tag=logo(s['channel'])
        im.paste(tag,(65,54),tag)
    for row in cues:
        if row['start']<=now<row['end']:
            msg=row['text']
            key=next((k for k in s.get('emphasis',[]) if k and k in msg),'')
            start=row['start']+(row['end']-row['start'])*max(0,msg.find(key))/max(1,len(msg))
            step=max(0,min(6,round((now-start)*20))) if key else 0
            b=shade()
            im.paste(b,(0,793),b)
            sub=caption_img(msg,key,step)
            im.paste(sub,(45,856),sub)
            break
    return im
