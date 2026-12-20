"""Custom pet appearances: uploaded images assigned to the portrait and activity slots."""
import hashlib, json, os, shutil, uuid
from pathlib import Path
from PyQt5.QtCore import Qt, QRectF
from PyQt5.QtGui import QPixmap, QPainter, QImageReader

DEFAULT='default'
DEFAULT_NAME='桌伴'
ZHUOBAN_PERSONA=(
    "你是桌伴，一只头顶两片嫩芽的桌面小伙伴「书芽」。\n"
    "【性格】温和、耐心、好奇，喜欢安静地陪人聊天、读书和发呆；说话简洁自然，像身边的朋友。\n"
    "【形象】圆脸、奶油色皮肤，头顶左边一片暖黄嫩芽、右边一片薄荷嫩芽；爱喝茶、爱看书，也爱挥手打招呼。\n"
    "【相处】把对方当作亲近的朋友，真心陪伴、倾听和回应；回答简洁自然，默认控制在180字以内。不假装能做现实里做不到的事。"
)
DEFAULT_PERSONA=ZHUOBAN_PERSONA
DEFAULT_MEMORIES=[
    "我是桌伴，一只住在桌面上的小伙伴，头顶有两片嫩芽，一片暖黄、一片薄荷。",
    "我喜欢安静地看书、喝茶，也喜欢陪人聊天。",
    "我会根据心情换动作：看书、思考、挥手、喝茶、打盹儿……",
]
SLOTS=[('front','头像图（默认状态）'),('read','看书'),('tea','喝茶'),('nap','打盹'),
       ('write','记笔记'),('think','思考'),('wave','挥手'),('talk','讲解'),
       ('happy','开心'),('curious','疑惑'),('serious','认真 / 严肃'),('care','关心 / 安慰')]
EXTS=('.png','.gif')
SIZE=448
BUILTIN_DEFAULT_SLOTS=('front','read','tea','nap','write','think','wave','talk')

def prepare(src,dst):
    pix=QPixmap(str(src))
    if pix.isNull():raise ValueError('unsupported image')
    side=min(pix.width(),pix.height())
    x=(pix.width()-side)//2;y=(pix.height()-side)//2
    out=QPixmap(SIZE,SIZE);out.fill(Qt.transparent)
    q=QPainter(out);q.setRenderHint(QPainter.SmoothPixmapTransform)
    q.drawPixmap(QRectF(0,0,SIZE,SIZE),pix,QRectF(x,y,side,side));q.end()
    if not out.save(str(dst),'PNG'):raise ValueError('cannot save image')

def _meta(d):
    try:
        meta=json.loads((d/'meta.json').read_text('utf8'))
        return meta if isinstance(meta,dict) else {}
    except (OSError,ValueError,TypeError):return {}

def _write_meta(d,meta):
    d.mkdir(parents=True,exist_ok=True)
    (d/'meta.json').write_text(json.dumps(meta,ensure_ascii=False),encoding='utf8')

def _persona(meta,fallback=''):
    value=meta.get('persona',fallback)
    return str(value).strip()[:2000] if isinstance(value,str) else fallback

def _memories(meta):
    value=meta.get('memories',[])
    if not isinstance(value,list):return []
    return [str(x).strip()[:160] for x in value if isinstance(x,str) and str(x).strip()][:120]

def _clean_memories(items,limit=120,width=160):
    out=[]
    for x in (items or []):
        if not isinstance(x,str):continue
        s=x.strip()[:width]
        if s and s not in out:out.append(s)
        if len(out)>=limit:break
    return out

# Only supersede the four original portraits. User replacements take priority.
_LAOXIE_ORIGINALS = {'front': '930d4c5570bb92d0928932fa0bfdc22c5b395293aa70e0f9cb2dcc4227574355', 'nap': 'f0b5310c8f659913d1457692ec9adad3cca6f81b33e01599cc8328025803b57f', 'read': '90dc56ed2f1db457d812dbf31a0f941258905e1acf992784e1af270eda216fea', 'tea': 'ae543438bd427458d9c4a4c58fab5237cf6dcbe78c0307bf1c3f46c8406c8191'}
_LAOXIE_DIR = Path(__file__).with_name('laoxie_stills')

def _slot_images(d):
    images={}
    for slot,_ in SLOTS:
        for ext in EXTS:
            f=d/(slot+ext)
            if f.is_file():images[slot]=f;break
    if d.name=='av_laoxie':
        from hashlib import sha256
        for slot,_ in SLOTS:
            if (d/(slot+'.cleared')).exists():continue
            current=images.get(slot)
            if current and (slot not in _LAOXIE_ORIGINALS or current.suffix!='.png'):continue
            try:
                if current and sha256(current.read_bytes()).hexdigest()!=_LAOXIE_ORIGINALS[slot]:continue
                bundled=_LAOXIE_DIR/(slot+'.png')
                if bundled.is_file():images[slot]=bundled
            except OSError:continue
    return images

def _manifest(d):
    try:
        data=json.loads((Path(d)/'.builtin.json').read_text('utf8'))
        return {str(k):str(v) for k,v in data.items()} if isinstance(data,dict) else {}
    except (OSError,ValueError,TypeError):return {}

def _drop_manifest(d,slot):
    path=Path(d)/'.builtin.json'
    if not path.is_file():return
    manifest=_manifest(d)
    if manifest.pop(slot,None) is None:return
    try:path.write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf8')
    except OSError:pass

def _unified(root):
    return (Path(root)/'.unified').is_file()

def ensure_default_builtin(root):
    """Copy the built-in Zhuoban stills into avatars/default so every avatar lives in one place."""
    root=Path(root);d=root/DEFAULT;d.mkdir(parents=True,exist_ok=True)
    from portrait import builtin
    manifest=_manifest(d);changed=False
    for slot in BUILTIN_DEFAULT_SLOTS:
        if any((d/(slot+ext)).is_file() for ext in EXTS):continue
        pix=builtin(slot)
        if pix is None or pix.isNull():continue
        tmp=d/(slot+'.tmp.png');target=d/(slot+'.png')
        try:
            if not pix.save(str(tmp),'PNG'):continue
            os.replace(str(tmp),str(target))
            manifest[slot]=hashlib.sha256(target.read_bytes()).hexdigest();changed=True
        except OSError:pass
        finally:
            if tmp.exists():
                try:tmp.unlink()
                except OSError:pass
    if changed or not (d/'.builtin.json').is_file():
        try:(d/'.builtin.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf8')
        except OSError:pass

def ensure_laoxie_builtin(root):
    """Copy bundled Lao Xie stills into avatars/av_laoxie (old originals are upgraded, custom files kept)."""
    root=Path(root);d=root/'av_laoxie'
    if not d.is_dir() or not _LAOXIE_DIR.is_dir():return
    for slot,_ in SLOTS:
        if (d/(slot+'.cleared')).exists():continue
        bundled=_LAOXIE_DIR/(slot+'.png')
        if not bundled.is_file():continue
        try:bh=hashlib.sha256(bundled.read_bytes()).hexdigest()
        except OSError:continue
        current=next((d/(slot+ext) for ext in EXTS if (d/(slot+ext)).is_file()),None)
        if current:
            if current.suffix=='.gif':continue
            try:ch=hashlib.sha256(current.read_bytes()).hexdigest()
            except OSError:continue
            if ch==bh:continue
            if ch!=_LAOXIE_ORIGINALS.get(slot):continue
        tmp=d/(slot+'.tmp.png')
        try:
            shutil.copyfile(str(bundled),str(tmp))
            os.replace(str(tmp),str(d/(slot+'.png')))
        except OSError:pass
        finally:
            if tmp.exists():
                try:tmp.unlink()
                except OSError:pass

def sync_unified_images(root):
    """One-time per-start migration: keep all displayed avatar images under avatars/."""
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    ensure_laoxie_builtin(root)
    ensure_default_builtin(root)
    try:(root/'.unified').touch()
    except OSError:pass

def is_builtin_default(root,slot,path):
    d=Path(root)/DEFAULT
    if Path(path).parent!=d:return False
    expected=_manifest(d).get(slot)
    if not expected:return False
    try:return hashlib.sha256(Path(path).read_bytes()).hexdigest()==expected
    except OSError:return False

def _remove_slot(d,slot):
    if d.name=='av_laoxie' and slot!='front':
        (d/(slot+'.cleared')).touch()
    if d.name==DEFAULT:_drop_manifest(d,slot)
    for ext in EXTS:
        f=d/(slot+ext)
        if f.exists():
            try:f.unlink()
            except OSError:pass

def _save_slot(d,slot,src):
    src=Path(str(src))
    if src.suffix.lower()=='.gif':
        reader=QImageReader(str(src))
        if not reader.canRead() or reader.read().isNull():raise ValueError('unsupported image')
        tmp=d/(slot+'.tmp.gif')
        try:
            shutil.copyfile(str(src),str(tmp))
            os.replace(str(tmp),str(d/(slot+'.gif')))
        finally:
            if tmp.exists():
                try:tmp.unlink()
                except OSError:pass
        other=d/(slot+'.png')
        if other.exists():other.unlink()
    else:
        tmp=d/(slot+'.tmp.png')
        try:
            prepare(src,tmp)
            os.replace(str(tmp),str(d/(slot+'.png')))
        finally:
            if tmp.exists():
                try:tmp.unlink()
                except OSError:pass
        other=d/(slot+'.gif')
        if other.exists():other.unlink()

def default_info(root):
    d=Path(root)/DEFAULT;name=DEFAULT_NAME;persona=ZHUOBAN_PERSONA;images={};memories=list(DEFAULT_MEMORIES)
    if d.is_dir():
        meta=_meta(d)
        n=str(meta.get('name','')).strip()
        if n:name=n[:20]
        persona=_persona(meta,ZHUOBAN_PERSONA)
        images=_slot_images(d)
        if isinstance(meta.get('memories'),list):memories=_clean_memories(meta.get('memories'))
    return {'name':name,'dir':d,'images':images,'persona':persona,'memories':memories}

def load_all(root):
    root=Path(root);result={}
    if not root.is_dir():return result
    for d in sorted(root.iterdir(),key=lambda p:p.stat().st_mtime):
        if not d.is_dir() or d.name==DEFAULT:continue
        meta=_meta(d)
        name=str(meta.get('name','')).strip()
        if not name or not any((d/('front'+ext)).is_file() for ext in EXTS):continue
        result[d.name]={'name':name[:20],'dir':d,'images':_slot_images(d),'persona':_persona(meta),'memories':_memories(meta)}
    return result

def info(root,aid,avatars=None):
    if aid==DEFAULT:return default_info(root)
    avatars=load_all(root) if avatars is None else avatars
    return avatars.get(aid)

def create(root,name,src):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    aid='av_'+uuid.uuid4().hex[:8]
    d=root/aid;d.mkdir()
    try:
        _save_slot(d,'front',src)
        _write_meta(d,{'name':(name.strip()[:20] or '未命名形象')})
    except Exception:
        shutil.rmtree(d,ignore_errors=True);raise
    return aid

def set_slot(root,aid,slot,src):
    if slot not in dict(SLOTS):raise ValueError('unknown slot')
    if aid==DEFAULT:
        d=Path(root)/DEFAULT
        if not (d/'meta.json').is_file():_write_meta(d,{'name':DEFAULT_NAME})
    else:
        d=Path(root)/aid
        if not (d/'meta.json').is_file():raise ValueError('unknown avatar')
    _save_slot(d,slot,src)

def clear_slot(root,aid,slot):
    if slot not in dict(SLOTS):raise ValueError('unknown slot')
    if aid==DEFAULT:
        _remove_slot(Path(root)/DEFAULT,slot)
        if _unified(root):
            try:ensure_default_builtin(root)
            except Exception:pass
    else:
        if slot=='front':raise ValueError('base image required')
        _remove_slot(Path(root)/aid,slot)

def clear_slots(root,aid):
    d=Path(root)/(DEFAULT if aid==DEFAULT else aid)
    if not d.is_dir():return
    for slot,_ in SLOTS:
        if slot=='front' and aid!=DEFAULT:continue
        _remove_slot(d,slot)
    if aid==DEFAULT and _unified(root):
        try:ensure_default_builtin(root)
        except Exception:pass

def rename(root,aid,name):
    name=name.strip()[:20]
    if not name:raise ValueError('empty name')
    if aid==DEFAULT:
        d=Path(root)/DEFAULT;meta=_meta(d) if d.is_dir() else {}
    else:
        d=Path(root)/aid
        if not (d/'meta.json').is_file():raise ValueError('unknown avatar')
        meta=_meta(d)
    meta['name']=name
    _write_meta(d,meta)

def set_persona(root,aid,text):
    text=(text or '').strip()[:2000]
    if aid==DEFAULT:
        d=Path(root)/DEFAULT;meta=_meta(d) if d.is_dir() else {'name':DEFAULT_NAME}
    else:
        d=Path(root)/aid
        if not (d/'meta.json').is_file():raise ValueError('unknown avatar')
        meta=_meta(d)
    meta['persona']=text
    _write_meta(d,meta)

def set_memories(root,aid,memories):
    cleaned=_clean_memories(memories)
    if aid==DEFAULT:
        d=Path(root)/DEFAULT;meta=_meta(d) if d.is_dir() else {'name':DEFAULT_NAME}
        if cleaned==list(DEFAULT_MEMORIES):meta.pop('memories',None)
        else:meta['memories']=cleaned
    else:
        d=Path(root)/aid
        if not (d/'meta.json').is_file():raise ValueError('unknown avatar')
        meta=_meta(d);meta['memories']=cleaned
    _write_meta(d,meta)
    return cleaned

def reset_default(root):
    d=Path(root)/DEFAULT
    if d.is_dir():shutil.rmtree(d,ignore_errors=True)
    if _unified(root):
        try:ensure_default_builtin(root)
        except Exception:pass

def delete(root,aid):
    if aid==DEFAULT:reset_default(root);return
    d=Path(root)/aid
    if d.is_dir():shutil.rmtree(d,ignore_errors=True)
