"""Two reusable motion graphics: a scrolling phone and a sequence of daily events."""
from PIL import Image, ImageDraw
from art import circle,gleam,line,say,ease,CREAM,GOLD,MINT,INK,OUT,PALE,CORAL
import math

def feed(im,s,t,p):
    d=ImageDraw.Draw(im)
    entries=s.get('items') or ['最新动态','新的内容','下一条']
    setting=s.get('variant','play')
    pos=(len(entries)-1)*(ease((p-.05)/.75) if setting=='fast' else ease((p-.15)/.26))
    if setting=='stop':pos=0
    xx=506
    y=467+round(9*math.sin(t*1.2))
    d.rounded_rectangle((xx-226,y-396,xx+232,y+411),68,OUT)
    d.rounded_rectangle((xx-230,y-414,xx+230,y+398),68,INK,PALE,7)
    clip=Image.new('RGB',(414,754),OUT)
    a=ImageDraw.Draw(clip)
    for i,title in enumerate(entries):
        dy=round((i-pos)*756)
        if abs(dy)>755:continue
        red=i%3
        a.rectangle((0,dy,414,dy+756),['#2C4866','#884449','#464475'][red])
        circle(a,270,dy+225,103,[GOLD,'#ffc19a',MINT][red])
        for k in range(3):
            pts=[]
            for x in range(-10,442,10):
                wobble=30*math.sin(.013*x+2*k+t*.44)
                pts.append((x,dy+335+73*k+wobble+.0015*(x-220)**2))
            a.polygon(pts+[(430,dy+756),(-10,dy+756)],['#536483','#30446b','#1b2b4a'][k])
        for j in range(3):
            gleam(a,75+36*j,dy+126+27*math.sin(j+1.3),11+4*math.sin(t*3+j),CREAM)
        circle(a,207,dy+352,58,OUT,CREAM,4)
        a.polygon([(193,dy+329),(193,dy+375),(232,dy+352)],CREAM)
        say(a,(201,dy+574),title,51,CREAM,367)
        line(a,[(36,dy+653),(380,dy+653)],'#80949e',6)
        end=36+int(344*(0 if setting=='stop' else ((t*.35+i*.31)%1)))
        line(a,[(36,dy+653),(end,dy+653)],GOLD,6)
    a.rounded_rectangle((142,16,272,47),16,OUT)
    a.rounded_rectangle((142,727,272,734),4,CREAM)
    mask=Image.new('L',clip.size)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,413,753),50,255)
    im.paste(clip,(xx-207,y-385),mask)
    say(d,(905,326),s.get('label',''),52,MINT,780,'lm')
    reveal=s.get('reveal',0)
    heading=s['heading'] if t>=reveal else s.get('before','')
    say(d,(901,442),heading,106,GOLD,845,'lm')
    if p>.26 and t>=reveal:say(d,(907,596+60*(1-ease((p-.26)/.1))),s['sub'],63,CREAM,832,'lm')
    return im

def daily(im,s,t,p):
    d=ImageDraw.Draw(im)
    labels=s.get('items') or ['早晨','中午','晚上']
    n=len(labels)
    step=1410/max(n-1,1)
    coords=[255+i*step for i in range(n)] if n>1 else [960]
    y=498
    say(d,(960,206),s['heading'],91,CREAM,1560)
    line(d,[(coords[0],y),(coords[-1],y)],'#657591',7)
    line(d,[(coords[0],y),(coords[0]+(coords[-1]-coords[0])*min(1,p*1.42),y)],GOLD,10)
    for i,x in enumerate(coords):
        u=ease((p-i*.59/max(1,n-1))/.09)
        circle(d,x,y,17,INK,GOLD,5)
        if u==0:continue
        col=[MINT,CORAL,GOLD,PALE][i%4]
        r=round(u*min(128,step*.4))
        circle(d,x,y+5,r,INK)
        circle(d,x,y,r,col,OUT,7)
        if r<80:continue
        if i%3==0:
            circle(d,x,y,70,CREAM,OUT,7)
            for j in [-1,1]:
                d.arc((x+j*59-35,y-95,x+j*59+35,y-37),185,355,INK,20)
                line(d,[(x+j*37,y+58),(x+j*52,y+81)],OUT,12)
            line(d,[(x,y-48),(x,y),(x+31,y+23)],INK,10)
        if i%3==1:
            d.rounded_rectangle((x-80,y-55,x+80,y+42),23,CREAM,INK,6)
            d.polygon([(x-48,y+36),(x-48,y+71),(x-11,y+36)],INK)
            for a in [-1,0,1]:
                circle(d,x+36*a,y-7+7*math.sin(t*4+a),9,INK)
        if i%3==2:
            d.pieslice((x-83,y-72,x+83,y+73),0,180,CREAM,INK,6)
            line(d,[(x-87,y),(x+87,y)],INK,9)
            for j in range(3):
                line(d,[(x-38+38*j+6*math.sin(z/8+t*3+j),y-23-z) for z in range(58)],INK,6)
        say(d,(x,712),labels[i],58,CREAM,min(430,step*.96))
    return im
