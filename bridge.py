"""Carry a common vector object across a change of scene without a double image."""
from __future__ import annotations
import cmath
import json
from collections import defaultdict
import math
from PIL import Image, ImageChops

import art
import diagram
import motion
import transitions


def _names(draw):
    # Match placements, never recurse through a reusable symbol and follow a wheel
    # independently of the car. Unexpanded use names are local to one project.
    result = defaultdict(list)
    def collect(nodes, prefix):
        if len(prefix)>5 or not isinstance(nodes,list):return
        for i, node in enumerate(nodes):
            if not isinstance(node,dict):continue
            path = prefix+[i]
            if node.get('op')=='use' and isinstance(node.get('name'),str):
                result[node['name']].append(path)
            elif node.get('op')=='group':
                collect(node.get('children'),path)
    collect(draw,[])
    return result


def candidates(before, after, preference=None):
    if preference is False:return []
    a,b = _names(before.get('draw')),_names(after.get('draw'))
    keys = [preference] if preference else list(b)
    return [dict(name=k,src=a[k][0],dst=b[k][0]) for k in keys
            if len(a[k])==len(b[k])==1][:10]


def locate(scene,path,p):
    origin, angle, scale, mirror = 0j, 0, 1, False
    if not isinstance(path,list) or not 1<=len(path)<=6:return
    items=scene['draw']
    for index in path:
        if type(index) is not int or not 0<=index<len(items):return
        node=items[index]
        if node['op']!='group' or not motion.visible(node,p):return
        x,y,z,turn=motion.pose(node,p)
        origin += cmath.rect(scale,math.radians(angle))*complex(-x if mirror else x,y)
        angle += -turn if mirror else turn
        scale *= z
        mirror ^= node.get('flip',False)
        items=node['children']
    return node,(origin.real,origin.imag,scale,angle,mirror)


def _weight(scene, obj, t, p, cache):
    # Test actual visible area with the occluding foreground and rear layers intact.
    node,pose=obj
    if not (0<=pose[0]<art.W and 0<=pose[1]<=870 and .03<=pose[2]<=8):
        return 0
    if 'full' not in cache:cache['full']=diagram.render(scene,t,p)
    hidden=diagram.render(scene,t,p,poses={id(node):(-200000-200000j,1+0j,False)})
    delta=ImageChops.difference(cache['full'],hidden).convert('L')
    return sum(delta.histogram()[10:])


def _overlap(a,b):
    n=min(len(a),len(b))
    return a[:n]==b[:n]


def _groups(scene):
    """Static artwork can be placed inside different outer motions or containers.
    Compare the complete child tree. Never match a label or an isolated shape."""
    found=defaultdict(list)
    def walk(nodes,prefix):
        static=True
        for i,n in enumerate(nodes):
            if n['op']=='group':
                path=prefix+[i]
                children=n['children']
                plain=walk(children,path)
                if plain and len(children)>1:
                    key=json.dumps(children,sort_keys=True,separators=(',',':'),ensure_ascii=False)
                    found[key].append(path)
                static &= plain
            if (n['op'] in ('text','tag') or
                any(k in n for k in ('at','off','motion','dx','dy','grow','spin'))):
                static=False
        return static
    walk(scene['draw'],[])
    return found


def _companions(prev,s,lead,last,span,fps,old_cache,new_cache):
    """Keep common props and separately drawn marks aligned at the same cut."""
    a,b=_groups(prev),_groups(s)
    taken=[lead]
    tested=0
    choices=[(a[k][0],b[k][0]) for k in a if len(a[k])==1 and len(b.get(k,[]))==1]
    for src,dst in sorted(choices,key=lambda pair:len(pair[0])+len(pair[1])):
        if len(taken)>=5 or tested>=12:break
        if any(_overlap(src,x['src']) or _overlap(dst,x['dst']) for x in taken):continue
        old=locate(prev,src,1)
        new=locate(s,dst,0)
        if not old or not new or old[1][4]!=new[1][4]:continue
        x,y=old[1],new[1]
        if x==y:continue
        points=[locate(s,dst,j/span) for j in range(lead['frames'])]
        if any(not p or math.dist(p[1][:2],y[:2])>180 for p in points):continue
        tested+=1
        pixels=min(_weight(prev,old,last/fps,1,old_cache),_weight(s,new,0,0,new_cache))
        if pixels<240:continue
        taken.append(dict(src=src,dst=dst,min_pixels=pixels,start=list(x),
                          arrival=list(points[-1][1])))
    return taken[1:]


def resolve(scenes, times, fps):
    """Make the choice only after speech gives the incoming actions their times."""
    for i,s in enumerate(scenes):
        pairs=s.pop('_pairs',[])
        s.pop('bridge',None)
        s.pop('bridge_note',None)
        if not pairs or i==0:continue
        if not isinstance(pairs,list) or len(pairs)>10:raise ValueError('衔接候选异常')
        prev=scenes[i-1]
        if any(x['kind']!='diagram' for x in (s,prev)) or prev.get('fade_out',0):
            s['bridge_note']='前镜淡出或素材类型不兼容'
            continue
        last=times[i-1]['end_frame']-times[i-1]['start_frame']-1
        length=times[i]['end_frame']-times[i]['start_frame']
        if length<8:continue
        ca,cb={},{}
        ranked=[]
        for pair in pairs:
            if (not isinstance(pair,dict) or set(pair)!={'name','src','dst'}
                or not isinstance(pair['name'],str)):raise ValueError('衔接候选数据异常')
            old=locate(prev,pair['src'],1)
            new=locate(s,pair['dst'],0)
            if not old or not new or old[0]['children']!=new[0]['children']:continue
            a,b=old[1],new[1]
            if a[4]!=b[4]:continue
            if not any(x['op'] not in ('text','tag') for x in old[0]['children']):continue
            distance=math.dist(a[:2],b[:2])
            zoom=abs(math.log(b[2]/a[2]))
            rotation=abs((b[3]-a[3]+180)%360-180)
            if distance<16 and zoom<.045 and rotation<4:continue
            seconds=round(min(.78,.39+distance/3300+zoom*.12+rotation/1100),3)
            n=transitions.count({'transition':{'type':'carry','seconds':seconds}},fps,length)
            positions=[locate(s,pair['dst'],j/(length-1)) for j in range(n)]
            if any(not q for q in positions):continue
            if max(math.dist(q[1][:2],b[:2]) for q in positions)>320:continue
            area=min(_weight(prev,old,last/fps,1,ca),_weight(s,new,0,0,cb))
            if area<700:continue
            # Prefer clearly readable shapes. Discount huge sweeps.
            score=math.sqrt(area)*(1+min(1,zoom))/(1+distance/2200)
            ranked.append((score,dict(**pair,start=list(a),arrival=list(positions[-1][1]),
                                      min_pixels=area,frames=n),seconds))
        if not ranked:
            s['bridge_note']='无合适位移、物件被挡、朝向变化或出现时机不合，沿用普通接法'
            continue
        _,selected,seconds=max(ranked,key=lambda r:r[0])
        selected['companions']=_companions(prev,s,selected,last,length-1,fps,ca,cb)
        s['bridge']=selected
        s['transition']=dict(type='carry',seconds=seconds)
        s['transition_frames']=selected['frames']


def _static(node):
    return (not any(k in node for k in ('motion','at','off','dx','dy','grow','spin'))
            and all(_static(n) for n in node.get('children',())))


def _plate(scene, other, poses):
    """Keep shared objects in paint order, with their entire transform chain.

    Do not flatten the frame into a moving crop. Static, unchanged elements
    in the same drawing slot (e.g. the set, a border) can stay on screen.
    """
    def prune(nodes, peers):
        result=[]
        for i,node in enumerate(nodes):
            if id(node) in poses:
                result.append(node)
            elif i<len(peers) and node==peers[i] and _static(node):
                result.append(node)
            elif node['op']=='group':
                children=prune(node['children'],[])
                if children:result.append(dict(node,children=children))
        return result
    return dict(scene,draw=prune(scene['draw'],other['draw']))


def instant(prev,scene,j,last,fps,prev_last):
    """One camera move. Redraw the object in a common pose in both layer stacks.
    This keeps each scene's real foreground masks above the moving object."""
    link=scene['bridge']
    p=j/max(1,last)
    phase=(j+1)/link['frames']
    # Keep the subject close to each anchor until its leader lines fade.
    u=art.ease((phase-.09)/.82)
    if phase>=1:return diagram.render(scene,j/fps,p)
    before,after={},{}
    for item in (link,*link.get('companions',())):
        old,a=locate(prev,item['src'],1)
        new,b=locate(scene,item['dst'],p)
        x,y=[a[k]+u*(b[k]-a[k]) for k in (0,1)]
        scale=math.exp(math.log(a[2])*(1-u)+math.log(b[2])*u)
        turn=a[3]+u*((b[3]-a[3]+180)%360-180)
        pose=complex(x,y),cmath.rect(scale,math.radians(turn)),a[4]
        before[id(old)]=after[id(new)]=pose
    # Never cross-fade two independent diagrams full of text, arrows
    # and shadows. Retire one set of annotations, carry the subjects
    # between clean plates, then reveal the other set in its own z-order.
    edge=.34
    if phase<=1-edge:
        outgoing=diagram.render(_plate(prev,scene,before),prev_last/fps,1,poses=before)
    if phase<edge:
        full=diagram.render(prev,prev_last/fps,1,poses=before)
        return Image.blend(full,outgoing,art.ease(phase/edge))
    incoming=diagram.render(_plate(scene,prev,after),j/fps,p,poses=after)
    if phase<=1-edge:
        return Image.blend(outgoing,incoming,art.ease((phase-edge)/(1-2*edge)))
    full=diagram.render(scene,j/fps,p,poses=after)
    return Image.blend(incoming,full,art.ease((phase+edge-1)/edge))
