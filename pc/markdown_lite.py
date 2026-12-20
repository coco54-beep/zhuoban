"""Small, safe Markdown-to-HTML renderer for QTextBrowser (no raw HTML passthrough)."""
import html, re
from urllib.parse import urlsplit

CODE_STYLE="background-color:#E8F0EA;color:#1d4d40;font-family:Consolas,'Courier New',monospace;font-size:12px;"
MONO="font-family:Consolas,'Courier New',monospace;font-size:12px;color:#1d4d40;"

def _inline(text):
    codes=[]
    def stash(m):
        codes.append('<span style="'+CODE_STYLE+'">'+html.escape(m.group(1))+'</span>')
        return '\x00%d\x00'%(len(codes)-1)
    text=re.sub(r'`([^`\n]+)`',stash,text)
    text=html.escape(text,quote=False)
    def link(m):
        label=m.group(1);url=m.group(2)
        try:
            u=urlsplit(html.unescape(url))
            if u.scheme in ('http','https') and u.hostname:
                return '<a href="'+html.escape(html.unescape(url),quote=True)+'" style="color:#147361">'+label+'</a>'
        except ValueError:pass
        return label
    text=re.sub(r'\[([^\]\n]+)\]\((https?://[^\s)]+)\)',link,text)
    text=re.sub(r'\*\*(.+?)\*\*',r'<b>\1</b>',text)
    text=re.sub(r'__(.+?)__',r'<b>\1</b>',text)
    text=re.sub(r'~~(.+?)~~',r'<s>\1</s>',text)
    text=re.sub(r'(?<![\*\w])\*(?!\s)(.+?)(?<!\s)\*(?!\*)',r'<i>\1</i>',text)
    text=re.sub(r'(?<![_\w])_(?!\s)(.+?)(?<!\s)_(?![_\w])',r'<i>\1</i>',text)
    text=re.sub(r'\x00(\d+)\x00',lambda m:codes[int(m.group(1))],text)
    return text

def _is_block_start(line):
    s=line.strip()
    return (s.startswith('```') or s.startswith('>') or re.match(r'^#{1,4}\s',s) is not None or
            re.match(r'^[-*+]\s+',s) is not None or re.match(r'^\d+[.)]\s+',s) is not None or
            re.fullmatch(r'(-{3,}|\*{3,}|_{3,})',s) is not None)

def to_html(text):
    text=(text or '').replace('\r\n','\n').replace('\r','\n')
    lines=text.split('\n');out=[];i=0;n=len(lines)
    while i<n:
        line=lines[i];stripped=line.strip()
        if stripped.startswith('```'):
            i+=1;code=[]
            while i<n and not lines[i].strip().startswith('```'):
                code.append(lines[i]);i+=1
            if i<n:i+=1
            body=html.escape('\n'.join(code)).replace(' ','&nbsp;').replace('\n','<br>')
            out.append('<table width="100%" cellspacing="0" cellpadding="8" style="margin-top:4px;margin-bottom:4px">'
                       '<tr><td bgcolor="#EEF3EE"><span style="'+MONO+'">'+body+'</span></td></tr></table>')
            continue
        if not stripped:
            i+=1;continue
        if re.fullmatch(r'(-{3,}|\*{3,}|_{3,})',stripped):
            out.append('<hr>');i+=1;continue
        m=re.match(r'^(#{1,4})\s+(.*)$',stripped)
        if m:
            size={1:18,2:16,3:15,4:14}[len(m.group(1))]
            out.append('<p style="font-size:%dpx;font-weight:700;color:#173f37;margin-top:8px;margin-bottom:4px">%s</p>'%(size,_inline(m.group(2))))
            i+=1;continue
        if stripped.startswith('>'):
            buf=[]
            while i<n and lines[i].strip().startswith('>'):
                buf.append(re.sub(r'^\s*>\s?','',lines[i]));i+=1
            out.append('<p style="color:#45675E;margin-left:10px;line-height:140%">'+'<br>'.join(_inline(x) for x in buf)+'</p>')
            continue
        if re.match(r'^\s*[-*+]\s+',line):
            items=[]
            while i<n and re.match(r'^\s*[-*+]\s+',lines[i]):
                items.append(re.sub(r'^\s*[-*+]\s+','',lines[i]));i+=1
            out.append('<ul style="margin-top:2px;margin-bottom:4px">'+''.join('<li style="line-height:140%;color:#1e4039">'+_inline(x)+'</li>' for x in items)+'</ul>')
            continue
        if re.match(r'^\s*\d+[.)]\s+',line):
            items=[]
            while i<n and re.match(r'^\s*\d+[.)]\s+',lines[i]):
                items.append(re.sub(r'^\s*\d+[.)]\s+','',lines[i]));i+=1
            out.append('<ol style="margin-top:2px;margin-bottom:4px">'+''.join('<li style="line-height:140%;color:#1e4039">'+_inline(x)+'</li>' for x in items)+'</ol>')
            continue
        buf=[]
        while i<n and lines[i].strip() and not _is_block_start(lines[i]):
            buf.append(lines[i]);i+=1
        if not buf:
            buf.append(lines[i]);i+=1
        out.append('<p style="line-height:140%;color:#1e4039;margin-top:3px;margin-bottom:3px">'+'<br>'.join(_inline(x) for x in buf)+'</p>')
    return ''.join(out)
