"""Configurable OpenAI-compatible model connections for Ren Yuan."""
from dataclasses import dataclass, field
import base64, hashlib, json, os, re, socket, ssl, urllib.error, urllib.request
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from appdata import STATE
CONFIG=STATE/'model.private.json'
PROVIDERS={
    '本地 Ollama':('http://127.0.0.1:11434/v1','qwen2.5:7b'),
    'OpenAI':('https://api.openai.com/v1','gpt-4.1-mini'),
    'Google Gemini':('https://generativelanguage.googleapis.com/v1beta/openai','gemini-2.5-flash'),
    'DeepSeek':('https://api.deepseek.com','deepseek-flash'),
    '通义千问':('https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1','qwen-plus'),
    '自定义兼容接口':('',''),
}
LOCAL='本地模型'
CUSTOM='自定义兼容接口'

class ModelError(RuntimeError):pass

def is_local(base):
    try:return urlsplit(base.strip()).hostname in ('localhost','127.0.0.1','::1')
    except ValueError:return False

def endpoint(value,allow_http=False):
    url=value.strip().rstrip('/')
    if '{WorkspaceId}' in url:
        raise ModelError('请把 {WorkspaceId} 换成百炼业务空间 ID，或粘贴控制台给出的完整地址。')
    if not url or any(c in url for c in '\\?#@<>{}') or any(ord(c)<=32 or ord(c)>=127 for c in url):
        raise ModelError('请填写不含密钥、参数或空格的 API 地址。')
    try:
        u=urlsplit(url)
        port=u.port
        host=u.hostname
    except ValueError:raise ModelError('请检查 API 地址和端口。') from None
    if not host or u.username or u.password or '%' in u.netloc or port==0:
        raise ModelError('地址无效，请把密钥单独填入 API Key。')
    local=host in ('localhost','127.0.0.1','::1')
    if u.scheme=='http' and not local and not allow_http:
        raise ModelError('在线地址需要 HTTPS。自定义接口如确需 HTTP，请勾选“允许 HTTP 明文连接”。')
    if u.scheme not in ('https','http'):
        raise ModelError('在线地址需要 HTTPS。仅本机地址可用 HTTP。')
    path=u.path.rstrip('/')
    if path.endswith('/chat/completions'):path=path[:-len('/chat/completions')].rstrip('/')
    if path.endswith(('/responses','/messages','/models')):
        raise ModelError('请填写基础地址或以 /chat/completions 结尾的接口。')
    return urlunsplit((u.scheme,u.netloc.lower(),path,'',''))

def validkey(key):
    if not re.fullmatch(r'[\x21-\x7e]{1,4096}',key):
        raise ModelError('请填写 API Key，不要包含空格或换行。')
    return key

def crypt(key,base,decode=False):
    try:
        import win32crypt
        if decode:
            data=base64.b64decode(key,validate=True)
            for tag in ('Zhuoban|','RenYuan|'):
                salt=hashlib.sha256((tag+base).encode()).digest()
                try:
                    raw=win32crypt.CryptUnprotectData(data,salt,None,None,1)[1]
                    return raw.decode('utf8')
                except Exception:continue
            raise ValueError('decrypt failed')
        salt=hashlib.sha256(('Zhuoban|'+base).encode()).digest()
        raw=win32crypt.CryptProtectData(key.encode('utf8'),'Zhuoban',salt,None,None,1)
        return base64.b64encode(raw).decode('ascii')
    except Exception:
        raise ModelError('Windows 无法解密此密钥，请重新填写。' if decode else
                         'Windows 加密服务不可用，请取消勾选“记住密钥”再保存。') from None

@dataclass(frozen=True)
class Route:
    provider:str=LOCAL
    base:str=''
    model:str=''
    key:str=field(default='',repr=False)
    stream:bool=True
    allow_http:bool=False
    def online(self):
        return self.provider!=LOCAL
    def group(self):
        return (self.provider,self.base,self.model) if self.online() else (LOCAL,)

def load(path=CONFIG):
    try:
        cfg=json.loads(path.read_text(encoding='utf8'))
        if not isinstance(cfg,dict) or not isinstance(cfg.get('profiles'),dict):raise ValueError
        profiles={k:v for k,v in cfg['profiles'].items() if k in PROVIDERS and isinstance(v,dict)}
        selected=cfg.get('selected',LOCAL)
        if selected not in profiles:selected=LOCAL
    except (OSError,ValueError,TypeError):return Route(),{}
    if selected==LOCAL:return Route(),profiles
    row=profiles[selected]
    try:
        allow_http=row.get('allow_http') is True and selected==CUSTOM
        base=endpoint(row['base'],allow_http)
        local=is_local(base)
        key=crypt(row['secret'],base,True) if row.get('secret') else ''
        model=row['model'].strip()
        if not model or (not key and not local):raise ValueError
        return Route(selected,base,model,validkey(key) if key else '',row.get('stream',True) is True,allow_http),profiles
    except (ModelError,ValueError,KeyError,AttributeError,TypeError):return Route(),profiles

def save(route,profiles,remember,path=CONFIG):
    rows=dict(profiles)
    selected=route.provider
    if selected!=LOCAL:
        allow_http=bool(route.allow_http) and selected==CUSTOM
        base=endpoint(route.base,allow_http)
        if route.key:validkey(route.key)
        elif not is_local(base):validkey('')
        row=dict(base=base,model=route.model,stream=route.stream)
        if allow_http:row['allow_http']=True
        if route.key and remember:row['secret']=crypt(route.key,base)
        elif route.key and not is_local(base):selected=LOCAL
        rows[route.provider]=row
    tmp=path.with_suffix('.tmp')
    try:
        tmp.write_text(json.dumps({'profiles':rows,'selected':selected},ensure_ascii=False,indent=2),encoding='utf8')
        os.replace(tmp,path)
    except OSError:raise ModelError('设置文件无法写入，请检查目录权限。') from None
    return rows

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None

def error_for(status):
    if 300<=status<400:return '接口发生重定向，已停止。请直接填写最终地址。'
    if 500<=status<=599:return '服务商响应异常，请稍后重试。'
    return {400:'接口参数或模型不匹配，请检查模型 ID 或关闭流式输出。',
            401:'密钥无效，请检查 API Key 和服务地址。',402:'服务账户余额不足。',
            403:'没有调用权限，请检查密钥权限或可用区域。',404:'地址或模型不存在，请检查 API 地址和模型 ID。',
            405:'接口不支持该请求，请检查 API 地址。',429:'调用超限或额度不足，请稍后再试。'}.get(status,'请检查服务商设置。')

def request(route, stop, messages=None, testing=False, opener=None, on_reasoning=None):
    root=endpoint(route.base,getattr(route,'allow_http',False))
    key=route.key if (is_local(root) and not route.key) else validkey(route.key)
    listing=messages is None
    path='/models' if listing else '/chat/completions'
    body=None
    if not listing:
        payload={'model':route.model,'messages':messages,'stream':route.stream}
        body=json.dumps(payload,ensure_ascii=False).encode('utf8')
    headers={'Content-Type':'application/json','User-Agent':'Zhuoban/1.4'}
    if key:headers['Authorization']='Bearer '+key
    req=urllib.request.Request(root+path,data=body,headers=headers)
    if opener:client=opener
    elif is_local(root):client=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    else:client=urllib.request.build_opener(NoRedirect())
    if stop.is_set():return
    try:
        with client.open(req,timeout=30 if testing or listing else 110) as r:
            ctype=r.headers.get('Content-Type','').lower()
            if listing:
                rows=json.loads(r.read(4_000_000))['data']
                names=sorted({a['id'] for a in rows if isinstance(a,dict) and isinstance(a.get('id'),str) and 0<len(a['id'])<=200})
                if not names:raise ModelError('此接口没有返回模型列表，可手动输入模型 ID。')
                yield names
                return
            def events():
                if 'application/json' in ctype:
                    yield json.loads(r.read(8_000_000))
                    return
                buf=[]
                for raw in r:
                    if stop.is_set():return
                    ln=raw.decode('utf-8-sig').strip()
                    if ln.startswith('data:'):
                        data=ln[5:].strip()
                        if data=='[DONE]':return
                        if data:yield json.loads(data)
                    elif ln.startswith('{') or buf:buf.append(ln)
                if buf:yield json.loads('\n'.join(buf))
            answer=False
            for event in events():
                if stop.is_set():return
                if event.get('error'):raise ModelError('服务商未能处理请求，请检查模型、额度及调用权限。')
                choices=event.get('choices') or []
                if not choices:continue
                ch=choices[0]
                block=ch.get('delta') or ch.get('message') or {}
                reasoning=block.get('reasoning') or block.get('reasoning_content') or ''
                if reasoning and not answer and on_reasoning:
                    try:on_reasoning()
                    except Exception:pass
                part=block.get('content') or ''
                if isinstance(part,list):
                    part=''.join(x.get('text','') for x in part if isinstance(x,dict) and x.get('type')=='text')
                if part and isinstance(part,str):
                    answer=True
                    yield part
                if ch.get('finish_reason')=='length' and answer:
                    yield '\n（已达到输出上限，可以继续追问。）'
            if not answer and not stop.is_set():raise ModelError('未收到回答，请核对模型 ID 或切换流式输出设置。')
    except ModelError:raise
    except urllib.error.HTTPError as exc:
        exc.close()
        raise ModelError(f'HTTP {exc.code} · '+error_for(exc.code)) from None
    except (socket.timeout,TimeoutError):
        raise ModelError('请求超时，请检查网络或稍后重试。') from None
    except (urllib.error.URLError,ssl.SSLError,OSError):
        raise ModelError('连接失败，请检查网络、代理、证书和 API 地址。') from None
    except Exception:
        raise ModelError('返回格式不匹配，请使用兼容 Chat Completions 的接口。') from None

