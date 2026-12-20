"""Round avatar viewport and small animated activity indicators."""
import os
from collections import OrderedDict
from pathlib import Path
from math import sin,cos,pi
from PyQt5.QtCore import Qt,QPointF,QRectF
from PyQt5.QtGui import QPixmap,QPainter,QPen,QColor,QPainterPath,QFont,QImageReader

# Each viewport is defined in original image coordinates. No photo is modified.
SHOTS={'front':('front.jpg',182,0,1050)}
for action in ('read','tea','nap','write','think','wave','talk'):
    SHOTS[action]=(action+'.png',0,0,None)
cache=OrderedDict()
MOOD_SHOT={'happy':'wave','curious':'think','serious':'front','care':'front','look':'front'}

def _square(pix):
    side=min(pix.width(),pix.height());x=(pix.width()-side)//2;y=(pix.height()-side)//2
    buf=QPixmap(448,448);buf.fill(Qt.transparent)
    q=QPainter(buf);q.setRenderHint(QPainter.SmoothPixmapTransform)
    q.drawPixmap(QRectF(0,0,448,448),pix,QRectF(x,y,side,side));q.end()
    return buf

def builtin(shot):
    if shot not in SHOTS:shot='front'
    if shot not in cache:
        name,x,y,size=SHOTS[shot]
        src=QPixmap(str(Path(__file__).parent/name))
        if src.isNull():
            if shot!='front':return builtin('front')
            return None
        if size is None:size=min(src.width(),src.height())
        buf=QPixmap(448,448);buf.fill(Qt.transparent)
        q=QPainter(buf);q.setRenderHint(QPainter.SmoothPixmapTransform)
        q.drawPixmap(QRectF(0,0,448,448),src,QRectF(x,y,size,size));q.end()
        cache[shot]=buf
    return cache[shot]

def custom_frames(path):
    # Decode long GIFs incrementally. Only retain a small set of recent frames.
    from PyQt5.QtCore import QBuffer,QIODevice,QByteArray
    try:
        stat=os.stat(path)
        key=('frames',str(path),stat.st_mtime_ns,stat.st_size)
    except OSError:return None
    if key in cache:
        cache.move_to_end(key)
        return cache[key]
    if str(path).lower().endswith('.gif'):
        try:raw=QByteArray(Path(path).read_bytes())
        except OSError:return None
        device=QBuffer();device.setData(raw);device.open(QIODevice.ReadOnly)
        reader=QImageReader(device,b'gif')
        entry=dict(device=device,reader=reader,frames=[],end=0,last=0)
        for _ in range(2):
            if not advance(entry):break
    else:
        pix=QPixmap(str(path))
        if pix.isNull():return None
        entry=dict(frames=[(_square(pix),0)],end=0)
    if not entry['frames']:return None
    cache[key]=entry
    keys=[k for k in cache if isinstance(k,tuple)]
    for old in keys[:-3]:cache.pop(old,None)
    return entry

def advance(entry):
    r=entry['reader'];img=r.read()
    if img.isNull():return False
    entry['end']+=max(20,r.nextImageDelay() or 80)
    entry['frames'].append((_square(QPixmap.fromImage(img)),entry['end']))
    del entry['frames'][:-3]
    return True

def custom(path,t=0):
    entry=custom_frames(path)
    if not entry:return None
    frames=entry['frames']
    if len(frames)==1:return frames[0][0]
    ms=int(t*1000)
    if ms<entry['last']:
        entry['device'].seek(0)
        entry.update(reader=QImageReader(entry['device'],b'gif'),end=0)
        frames.clear()
        if not advance(entry):return None
    entry['last']=ms
    for _ in range(8):
        if ms<entry['end']:break
        if not advance(entry):
            entry['device'].seek(0)
            entry['reader']=QImageReader(entry['device'],b'gif')
            if not advance(entry):break
    if ms>=entry['end']:
        entry['end']=ms+40
    for pix,end in frames:
        if ms<end:return pix
    return frames[-1][0]

def portrait(p,shot,mode,t,badge=True,images=None,fallback_front=True,motion=True):
    buf=None
    primary=MOOD_SHOT.get(shot,shot)
    if images:
        path=images.get(shot) or images.get(primary) or (images.get('front') if fallback_front else None)
        if path:buf=custom(path,t if motion else 0)
    if buf is None:
        # Built-in portraits and their activity badges are stills.
        buf=builtin(primary)
        t=0
    if buf is None:return
    p.save()
    p.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
    def circle(x,y,r,col):
        p.setPen(Qt.NoPen);p.setBrush(QColor(col));p.drawEllipse(QPointF(x,y),r,r)
    def stroke(points,col='#fff9ec',w=4):
        p.setPen(QPen(QColor(col),w,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        path=QPainterPath(QPointF(*points[0]))
        for v in points[1:]:
            if len(v)==2:path.lineTo(*v)
            elif len(v)==4:path.quadTo(*v)
            else:path.cubicTo(*v)
        p.drawPath(path)
    circle(100,101,96,'#39071813')
    circle(100,98,94,'#fffaf1')
    clip=QPainterPath();clip.addEllipse(QRectF(11,9,178,178))
    p.save();p.setClipPath(clip)
    p.drawPixmap(11,9,178,178,buf)
    p.restore()
    if not badge:p.restore();return
    p.translate(161,157)
    circle(0,1,35,'#26061e1e');circle(0,0,33.5,'#fffaf1')
    circle(0,0,28.8,{'nap':'#435077','tea':'#95512e','talk':'#11684e','think':'#285274'}.get(mode,'#1c6253'))
    amber='#ffda82'
    if mode=='happy':
        circle(-8,-5,3,amber);circle(8,-5,3,amber)
        stroke([(-13,3),(0,20+3*sin(5*t),13,3)],amber,4)
    elif mode=='care':
        p.scale(1+.07*sin(4*t),1+.07*sin(4*t))
        stroke([(0,15),(-32,-5,-9,-24,0,-10),(9,-24,32,-5,0,15)],'#ffb4a1',5)
    elif mode=='curious':
        p.rotate(8*sin(3*t))
        stroke([(-10,-9),(-6,-22,16,-16,9,-5),(7,0,0,-1,0,5)],amber,5)
        circle(0,14,3,amber)
    elif mode=='serious':
        stroke([(0,-15),(0,3)],amber,6);circle(0,13,3.5,amber)
    elif mode=='wave':
        for i in (-1,0,1):
            y=12+3*sin(t*5)
            stroke([(i*6,-5),(i*y,-16)],amber,4)
        stroke([(-12,6),(0,17,12,6)],w=4)
    elif mode=='read':
        for s in (1,-1):
            stroke([(0,13),(s*8,7,s*18,10),(s*18,-12),(s*9,-15,0,-10),(0,13)],w=3.6)
        f=(t%3.6)/1.1
        if f<1:
            dx=16*cos(pi*f)
            stroke([(0,10),(dx*.6,4,dx,6),(dx,-16),(dx*.55,-19,0,-11)],amber,3.4)
    elif mode=='tea':
        stroke([(-15,-3),(10,-3),(8,13,-11,14,-15,-3)],w=4.8)
        stroke([(11,-2),(21,-4,18,8,9,7)])
        stroke([(-15,15),(14,15)],w=3.4)
        for i in (-7,3):
            k=4*sin(t*4+i);stroke([(i,-9),(i-k,-13,i+k,-15,i,-20)],amber,3.6)
    elif mode=='nap':
        circle(-4,1,15,amber);circle(3,-5,14,'#435077')
        y=-9+3*sin(t*2)
        stroke([(6,y-5),(15,y-5),(6,y+5),(15,y+5)],w=3.3)
    elif mode=='write':
        stroke([(-15,-14),(-15,15),(9,15)],w=4.5)
        for yy in [-7,2,10]:stroke([(-9,yy),(-2,yy)],w=2.6)
        x=3+6*sin(3*t);y=3+2*sin(8*t)
        stroke([(x,y),(x+11,y-15)],amber,7)
        stroke([(x-3,y+4),(x-2,y+2)],w=3)
    elif mode=='think':
        for j in [-1,0,1]:circle(j*13,4*sin(t*6-j*1.6),4.1,amber)
    elif mode in ('talk','listen'):
        for j in range(-2,3):
            h=3+11*abs(sin(t*6+1.8*j));stroke([(j*7,-h),(j*7,h)],w=4)
    else:
        circle(0,0,15,'#fffaf1')
        stroke([(-8,7),(-12,15),(-1,11)],w=4)
        for j in [-1,0,1]:circle(j*7,0,2.3,'#1c6253')
    p.restore()

def head(size,shot='front',images=None,fallback_front=True,t=0,motion=False):
    pic=QPixmap(size,size);pic.fill(Qt.transparent)
    p=QPainter(pic);p.scale(size/200,size/200)
    portrait(p,shot,'chat',t,False,images,fallback_front,motion);p.end()
    return pic
