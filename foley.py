"""Local, optional procedural sound effects. No external samples. 24 kHz mono."""
import math
import random
import sys
import wave
from array import array
from pathlib import Path

RATE=24000

def texture(name, seconds, seed):
    rand=random.Random(seed)
    low=0.0
    phase=0.0
    for i in range(int(seconds*RATE)):
        t=i/RATE
        white=rand.uniform(-1.,1.)
        low=.88*low+.12*white
        if name=='rain' or name=='water':
            level=min(1,t*6,(seconds-t)*6)
            grit=white*.27+low if name=='rain' else white*.43+low*.62
            v=level*grit*(.94+.06*math.sin(t*16))
        elif name=='swipe':
            v=low*math.sin(math.pi*t/seconds)**2
        elif name in ('click','tick','door'):
            freq,decay={'click':(1230,126),'tick':(2130,139),'door':(120,28)}[name]
            phase+=math.tau*freq*(1-.42*min(1.,t*30))/RATE
            v=(.55*math.sin(phase)+.34*white+.4*low)*math.exp(-decay*t)
            if name=='click' and t>.031:
                v+=.6*white*math.exp(-155*(t-.031))
            if name=='door':
                v+=.46*math.sin(2*math.pi*78*t)*math.exp(-20*t)
        else:
            raise ValueError(f'未知音效 {name}')
        yield v

def mix(wav,scenes,timeline,fps):
    """Keep the dry narration. Each cue is relative to its own shot."""
    if not any(s.get('effects') for s in scenes):return wav
    with wave.open(str(wav),'rb') as src:
        x=array('h',src.readframes(src.getnframes()))
    if sys.byteorder!='little':x.byteswap()
    for idx,(s,tm) in enumerate(zip(scenes,timeline)):
        duration=(tm['end_frame']-tm['start_frame'])/fps
        for cue in s.get('effects',[]):
            start=cue.get('at',0)
            name=cue['name']
            db=cue.get('db',-25)
            length=cue.get('duration',.2)
            if not (0<=start<duration and -70<=db<=-6 and 0<length<=duration-start+.001):
                raise ValueError(f'第 {idx+1} 段音效超出镜头或音量范围')
            pos=round((tm['start_frame']/fps+start)*RATE)
            gain=32767*10**(db/20)
            for i,sample in enumerate(texture(name,length,idx*193+pos)):
                if i+pos>=len(x):break
                x[pos+i]=max(-32767,min(32767,x[pos+i]+round(gain*sample)))
    if sys.byteorder!='little':x.byteswap()
    path=Path(wav).with_name('mix.wav')
    with wave.open(str(path),'wb') as dst:
        dst.setparams((1,2,RATE,0,'NONE','NONE'))
        dst.writeframes(x.tobytes())
    return path
