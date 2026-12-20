"""Lightweight internet lookup for real-time questions: weather (Open-Meteo) and web search (Bing)."""
import html, json, re, time, urllib.parse, urllib.request

UA=('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
DIRECT=urllib.request.build_opener(urllib.request.ProxyHandler({}))
PROXIED=urllib.request.build_opener()

WMO={0:'晴',1:'大致晴朗',2:'多云',3:'阴',4:'灰霾',5:'薄雾',10:'轻雾',45:'雾',48:'雾凇',
     51:'小毛毛雨',53:'毛毛雨',55:'大毛毛雨',56:'冻毛毛雨',57:'强冻毛毛雨',
     61:'小雨',63:'中雨',65:'大雨',66:'冻雨',67:'强冻雨',71:'小雪',73:'中雪',75:'大雪',77:'雪粒',
     80:'阵雨',81:'强阵雨',82:'暴雨',85:'小阵雪',86:'大阵雪',95:'雷阵雨',96:'雷阵雨伴冰雹',99:'强雷阵雨伴冰雹'}

WEATHER_WORDS=('天气','气温','温度','下雨','下雪','台风','雾霾','冷不冷','热不热','带伞','穿什么')
SEARCH_TRIGGERS=('查一下','查一查','查查','查下','帮我查','帮忙查','帮我搜','搜一下','搜一搜','搜搜','搜下','搜索一下','搜索','上网查','联网查','联网搜','上网搜','联网搜索','百度一下','百度','谷歌','google')
REALTIME_WORDS=('新闻','热搜','最新','实时','股价','股票','基金','汇率','油价','金价','房价','比分','赛程','赛果',
                '路况','票房','上映','新片','新电影','新剧','发布会','放假','假期','节假日','天气','气温','温度',
                '赛况','战况','行情','开放时间','门票','航班','火车票','限行','疫情','地震','台风',
                '高铁','动车','火车','列车','车次','班次','时刻表','机票','飞机票','飞机','车票','12306')
RECENT_WORDS=('今天','今日','现在','目前','最近','近期','这几天','本周','这周','这个月','今年','刚才','实时')
LOOKUP=re.compile(
    r'(?:找|查|搜|发|给|要|提供|看看|看一下).{0,10}(?:原文|全文|完整版|原诗|原词|出处)'
    r'|(?:帮我|替我|能不能|能|可以).{0,8}(?:找|查|搜).{0,8}(?:原文|全文|完整版|资料|出处)'
    r'|(?:原文|全文|完整版|原诗|原词|出处)\s*(?:在哪|在哪里|哪里找|发我|给我|发一下|找一下|有吗|有没有|吗|呢)?\s*[？?]?$'
)
RETRY=re.compile(r'^(?:你)?(?:再)?(?:试试|试一下|试一次|再试|再找|找找|再查|重试|查查)(?:看|吧|吗|呢|一次)?[。.!！?？]*$')
# Train/flight numbers such as G385, D1234, ZH9944, MU5137 (used to split multi-entity queries).
CODE_RE=re.compile(r'(?<![A-Za-z0-9])([GDCZTKS]\d{1,4}|[A-Za-z]{2}\d{3,4})(?![A-Za-z0-9])')
NET_REQ=re.compile(r'(?:去)?(?:你|请|麻烦)?(?:帮我|帮忙|替我)?(?:联网|上网|网上)(?:帮我|帮忙|替我)?(?:看看|看一下|看|查一查|查查|查下|查一下|查|搜一下|搜搜|搜一搜|搜下|搜|找一下|找找|找)?')
NET_ASK=re.compile(r'(?:去)?(?:联网|上网|网上)(?:帮我|帮忙|替我)?(?:看看|看一下|看|查一查|查查|查下|查一下|查|搜一下|搜搜|搜一搜|搜下|搜|找一下|找找|找)')
DATE_Q=re.compile(r'(?:明天|后天|今晚|明晚|周末|下周|下个月|周[一二三四五六日天]|今天|今日|现在|目前|最近|近期|这几天|本周|这周|这个月|今年|刚才|实时)')
ROUTE_Q=re.compile(r'(?:从)?[\u4e00-\u9fffA-Za-z]{2,12}(?:到|去|至|飞往|飞)[\u4e00-\u9fffA-Za-z]{2,12}.{0,10}(?:怎么走|怎么去|怎么坐车|怎么换乘|多久|多长时间|几点|什么时候|票价|班次|车次|航班)')

def _titles(text):
    return [t.strip() for t in re.findall(r'《([^》]{1,40})》',text or '') if t.strip()]

def _best_title(q,context=''):
    own=_titles(q)
    if own:return own[-1]
    titles=_titles(context)
    if not titles:return ''
    work=('赋','诗','词','文','记','传','序','表','歌','行','篇','说','论','经','曲','志','铭','小说')
    coll=('集','全集','文集','诗集','选集','词典','辞典')
    scores={}
    for i,t in enumerate(titles):
        s=scores.setdefault(t,[0,0,0])
        s[0]+=1
        if t.endswith(coll):s[1]-=1
        elif t.endswith(work):s[1]+=1
        s[2]=i
    return max(scores,key=lambda t:(scores[t][0],scores[t][1],scores[t][2]))

def _fetch(url,timeout=8,proxy=False,limit=700000):
    req=urllib.request.Request(url,headers={'User-Agent':UA,'Accept-Language':'zh-CN,zh;q=0.9,en;q=0.6'})
    with (PROXIED if proxy else DIRECT).open(req,timeout=timeout) as r:
        return r.read(limit)

def _json(url,timeout=8):
    last=None
    for proxy in (False,True):
        try:return json.loads(_fetch(url,timeout,proxy).decode('utf8','replace'))
        except Exception as exc:last=exc
    raise last or RuntimeError('fetch failed')

def _strip_html(s):
    s=re.sub(r'<(script|style|noscript)[^>]*>.*?</\1>',' ',s,flags=re.S|re.I)
    s=re.sub(r'<[^>]+>',' ',s)
    return re.sub(r'\s+',' ',html.unescape(s)).strip()

def wants(q,context=''):
    q=q or ''
    if any(w in q for w in WEATHER_WORDS):return True
    if NET_ASK.search(q):return True
    if CODE_RE.search(q) and any(k in q for k in ('点','时刻','时间','到','发','开','飞','停','站','票','多久','多长','哪','查','看','班次','车次')):return True
    if ROUTE_Q.search(q):return True
    if LOOKUP.search(q):return True
    if context and _titles(context) and RETRY.match(q.strip()):return True
    if any(w in q.lower() for w in SEARCH_TRIGGERS):return True
    if any(w in q for w in REALTIME_WORDS):return True
    if DATE_Q.search(q) and any(w in q for w in ('什么','哪些','谁','哪','几点','多少','多久','怎么','如何','什么时候','发生','情况','消息','结果','安排','赛程','比赛','活动','新片','电影','新闻','票价','时刻')):
        return True
    if any(w in q for w in RECENT_WORDS) and any(w in q for w in ('什么','哪些','谁','哪','怎么','如何','发生','情况','消息','结果')):return True
    return False

def clean_query(q,context=''):
    s=(q or '').strip()
    if context and RETRY.match(s) and _titles(context):s=''
    # Drop explicit requests like "你联网看看" / "帮我上网查一下" without eating the search keywords.
    s=re.sub(r'[ \t]+',' ',NET_REQ.sub(' ',s)).strip()
    for w in ['你能帮我找到','你能帮我找一下','你能帮我找','能帮我找到','能帮我找一下','能帮我找','可以帮我找到','可以帮我找一下','可以帮我找',
              '帮我找到','帮我找一下','帮我找','替我找一下','替我找','帮忙找一下','帮忙找','帮我查一下','帮我查查','帮我查','帮我搜一下','帮我搜',
              '请帮我','麻烦','查一下','查查','搜一下','搜索一下','搜索','上网查一下','上网查','联网查一下','联网查','百度一下','百度','谷歌一下','谷歌',
              '告诉我','我想知道','请问','原文','全文','完整版','原诗','原词','出处','找一下','找一找','找到','一下','吗','呢']:
        s=s.replace(w,'')
    s=re.sub(r'\s+',' ',s).strip(' ，,。.？?！!：:；;《》“”"\'')
    if not s:s=_best_title(q,context)
    return s or (q or '').strip()

def _clean(text):
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\u200b-\u200f\u202a-\u202e]+','',text or '')

def parse_bing(text):
    out=[]
    parts=re.split(r'<li class="b_algo"',text)[1:]
    for p in parts:
        p=re.split(r'<li class="b_algo"|</ol>',p)[0]
        m=re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>',p,re.S)
        if not m:continue
        url=html.unescape(m.group(1));title=_clean(_strip_html(m.group(2)))
        sm=re.search(r'<p[^>]*>(.*?)</p>',p,re.S)
        snip=_clean(_strip_html(sm.group(1))) if sm else ''
        if not snip:
            sm=re.search(r'class="b_lineclamp[^"]*"[^>]*>(.*?)</',p,re.S)
            if sm:snip=_clean(_strip_html(sm.group(1)))
        if title and url.startswith('http') and 'bing.com' not in url:
            out.append({'title':title[:100],'snippet':snip[:180],'url':url})
        if len(out)>=6:break
    return out

def parse_bing_rss(text):
    out=[]
    for item in re.findall(r'<item>(.*?)</item>',text or '',re.S):
        mt=re.search(r'<title>(.*?)</title>',item,re.S)
        ml=re.search(r'<link>(.*?)</link>',item,re.S)
        md=re.search(r'<description>(.*?)</description>',item,re.S)
        if not mt or not ml:continue
        title=_clean(_strip_html(re.sub(r'^<!\[CDATA\[|\]\]>$','',mt.group(1).strip())))
        url=html.unescape(re.sub(r'^<!\[CDATA\[|\]\]>$','',ml.group(1).strip()))
        snip=_clean(_strip_html(re.sub(r'^<!\[CDATA\[|\]\]>$','',md.group(1).strip()))) if md else ''
        if title and url.startswith('http') and 'bing.com' not in url:
            out.append({'title':title[:100],'snippet':snip[:180],'url':url})
        if len(out)>=6:break
    return out

def _bing(q,max_results=5):
    """Run one Bing query and return parsed results (HTML first, RSS fallback)."""
    raw=None
    for url,proxy in [('https://cn.bing.com/search?q='+urllib.parse.quote(q)+'&setlang=zh-Hans&count=10',False),
                      ('https://www.bing.com/search?q='+urllib.parse.quote(q)+'&setlang=zh-Hans&count=10',True),
                      ('https://www.bing.com/search?q='+urllib.parse.quote(q)+'&setlang=zh-Hans&count=10',False)]:
        try:
            raw=_fetch(url,8,proxy,limit=900000).decode('utf8','replace')
            if parse_bing(raw):break
        except Exception:
            raw=None
    results=parse_bing(raw) if raw else []
    if not results:
        # Fallback: Bing's RSS endpoint is much more stable than its HTML markup.
        qq=urllib.parse.quote(q)
        for url,proxy in [('https://www.bing.com/search?format=rss&q='+qq+'&setlang=zh-Hans',False),
                          ('https://cn.bing.com/search?format=rss&q='+qq+'&setlang=zh-Hans',False),
                          ('https://www.bing.com/search?format=rss&q='+qq+'&setlang=zh-Hans',True)]:
            try:
                raw=_fetch(url,8,proxy,limit=300000).decode('utf8','replace')
                results=parse_bing_rss(raw)
                if results:break
            except Exception:
                results=[]
    return results[:max_results]

def _code_queries(q):
    """For questions containing several train/flight numbers, search each number separately."""
    codes=[]
    for c in CODE_RE.findall(q or ''):
        c=c.upper()
        if c not in codes:codes.append(c)
    if len(codes)<2:return []
    out=[]
    for c in codes:
        if len(c)>=3 and c[:2].isalpha() and c[:2] not in ('G','D','C','Z','T','K','S'):
            out.append(c+' 航班 时刻表')
        else:
            out.append(c+' 高铁 时刻表')
    return out

def search(query,max_results=5,context=''):
    q=clean_query(query,context)
    if not q:return None
    sub=_code_queries(q)
    if sub:
        queries=sub; per=3
    else:
        queries=[q]; per=max_results
        if any(w in q for w in RECENT_WORDS) and not any(w in q for w in ('今天','今日','现在')):
            queries.append(q)
    results=[]; seen=set()
    for subq in (queries if not sub else queries):
        for r in _bing(subq,per):
            if r['url'] in seen:continue
            seen.add(r['url']); item=dict(r); item['query']=subq; results.append(item)
        if not sub and len(results)>=max_results:break
    if not results:return None
    results=results[:max(6,max_results) if sub else max_results]
    lines=['【联网搜索结果】关键词：'+('；'.join(queries) if sub else q)]
    current=None
    for i,r in enumerate(results,1):
        if sub and r.get('query')!=current:
            current=r.get('query'); lines.append('— 关键词：'+current+' —')
        lines.append('%d. %s'%(i,r['title']))
        if r['snippet']:lines.append('   摘要：'+r['snippet'])
        lines.append('   链接：'+r['url'])
    # fetch short text excerpts from the top two results for more context
    if sub:
        picks=[]; got=set()
        for r in results:
            key=r.get('query')
            if key not in got:
                got.add(key); picks.append(r)
    else:
        picks=results[:2]
    excerpts=[]
    for r in picks[:2]:
        i=results.index(r)+1
        try:
            req=urllib.request.Request(r['url'],headers={'User-Agent':UA,'Accept-Language':'zh-CN,zh;q=0.9'})
            with DIRECT.open(req,timeout=6) as resp:
                ctype=(resp.headers.get('Content-Type') or '').lower()
                if 'html' not in ctype and 'text' not in ctype:continue
                page=resp.read(350000).decode('utf-8','replace')
            text=_clean(_strip_html(page))
            if len(text)>80:excerpts.append('[%d] %s'%(i,text[:550]))
        except Exception:continue
    if excerpts:
        lines.append('【部分结果页摘录】')
        lines.extend(excerpts)
    return {'kind':'search','query':q,'text':'\n'.join(lines),'sources':[r['url'] for r in results]}

def city_from_question(q):
    s=q or ''
    for w in ['帮我查一下','帮我查','查一下','查查','请问','我想知道','告诉我','今天','今日','明天','后天','现在','目前','实时','最新',
              '这里的','这里','这儿','本地','我们这','这边','当地','天气预报','天气','气温','温度','会不会下雨','会下雨吗','下雨','下雪',
              '怎么样','如何','冷不冷','热不热','适合穿什么','穿什么','要带伞吗','需要带伞吗','带伞','需要','适合','多少度','几度',
              '会','要','能','的','了','吗','呢','啊','呀','吧','么','在','是','有','和','与','我','你','他','这','那','哪','请']:
        s=s.replace(w,' ')
    s=re.sub(r'[^\u4e00-\u9fffA-Za-z]+',' ',s)
    stop={'什么','怎么','什么时候','情况','预报','一下','一个','地方','城市','那边','这里'}
    for tok in re.findall(r'[\u4e00-\u9fff]{2,8}|[A-Za-z]{3,20}',s):
        if tok not in stop:return tok
    return ''

def _geocode(city):
    try:
        data=_json('https://geocoding-api.open-meteo.com/v1/search?name='+urllib.parse.quote(city)+'&count=1&language=zh&format=json',8)
        rows=data.get('results') or []
        if rows:
            r=rows[0]
            place=r.get('name') or city
            admin=r.get('admin1') or ''
            return {'name':place,'admin':admin,'latitude':r['latitude'],'longitude':r['longitude']}
    except Exception:pass
    return None

def _ip_location():
    try:
        data=_json('https://ipwho.is/',8)
        if data.get('success') and data.get('latitude') is not None:
            city=data.get('city') or ''
            return {'city':city,'region':data.get('region') or '','latitude':data['latitude'],'longitude':data['longitude']}
    except Exception:pass
    return None

def weather(question):
    city=city_from_question(question)
    loc=None
    if city:loc=_geocode(city)
    if not loc:
        ip=_ip_location()
        if ip:
            geo=_geocode(ip['city']) if ip['city'] else None
            if geo and geo.get('latitude') is not None:
                loc=geo
            else:
                loc={'name':ip['city'] or '本地','admin':ip['region'],'latitude':ip['latitude'],'longitude':ip['longitude']}
    if not loc:return None
    params=('https://api.open-meteo.com/v1/forecast?latitude=%.4f&longitude=%.4f'
            '&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m'
            '&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max'
            '&timezone=auto&forecast_days=3')%(loc['latitude'],loc['longitude'])
    data=_json(params,8)
    cur=data.get('current') or {};daily=data.get('daily') or {}
    desc=WMO.get(cur.get('weather_code'),'未知')
    place=loc['name']+(('·'+loc['admin']) if loc.get('admin') and loc['admin'] not in loc['name'] else '')
    parts=['【联网天气】%s（数据来源：Open-Meteo，更新时间 %s）'%(place,cur.get('time',''))]
    try:
        parts.append('当前：%s，气温 %s℃，体感 %s℃，湿度 %s%%，风速 %s km/h。'%(
            desc,cur.get('temperature_2m'),cur.get('apparent_temperature'),cur.get('relative_humidity_2m'),cur.get('wind_speed_10m')))
    except Exception:pass
    labels=['今天','明天','后天']
    times=daily.get('time') or []
    for i in range(min(3,len(times))):
        try:
            d=WMO.get((daily.get('weather_code') or [])[i],'未知')
            lo=(daily.get('temperature_2m_min') or [])[i];hi=(daily.get('temperature_2m_max') or [])[i]
            pp=(daily.get('precipitation_probability_max') or [])[i]
            parts.append('%s（%s）：%s，%s~%s℃，降水概率 %s%%。'%(labels[i],times[i],d,lo,hi,pp))
        except Exception:continue
    return {'kind':'weather','place':place,'text':'\n'.join(parts),'sources':['https://open-meteo.com/']}

WEATHER_FALLBACK='我没法联网查实时天气，你可以在手机天气里看一眼。告诉我你在哪个城市、外面大概什么情况，我可以帮你想想穿什么、要不要带伞。'

def lookup(question,stop=None,context=''):
    try:
        if stop is not None and stop.is_set():return None
        if any(w in (question or '') for w in WEATHER_WORDS):
            r=weather(question)
            if r:return r
            return None
        if wants(question,context):
            return search(question,context=context)
    except Exception:
        return None
    return None
