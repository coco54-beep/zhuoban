# -*- coding: utf-8 -*-
"""Structured world data (characters / events / timeline) per novel."""
import json, os, re
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK_FOR_AVATAR = {
    'default': 'storyteller',
    'av_zhangqi': 'storyteller', 'av_xiaozhangqi': 'youngqi',
    'av_wangzhiyuan': 'wucai',
    'av_chenhui': 'wucai',
    'av_laoxie': 'wanlai',
    'av_wanli': 'wanlai',
    'av_wangjianchuan': 'youshui',
    'av_liuyi': 'youshui',
    'av_zhaoyong': 'fuyou', 'av_zhaoyongfei': 'fuyou',
    'av_guopengcheng': 'pengcheng', 'av_wangwanli': 'pengcheng',
    'av_yangliu': 'hecai', 'av_zhouding': 'hecai',
    'av_lianghongyuan': 'lu', 'av_liufugang': 'lu',
    'av_dongbin': 'jiangsheng', 'av_chenshuping': 'jiangsheng',
    'av_qiancheng': 'baiyun', 'av_zhaoqiubai': 'baiyun', 'av_wangyi': 'nanbei', 'av_linyuanshan': 'nanbei',
    'av_xuzhou': 'chunshui', 'av_yangdajiang': 'chunshui',
    'av_chenming': 'youshui2',
    'av_qinhuai': 'youshui2',
}
ROLE_NAME = {
    'av_qiancheng': '钱诚', 'av_zhaoqiubai': '赵秋白', 'av_wangyi': '王易', 'av_linyuanshan': '林远山',
    'av_dongbin': '董斌', 'av_chenshuping': '陈书平',
    'av_lianghongyuan': '梁宏缘', 'av_liufugang': '刘赋罡',
    'av_yangliu': '杨柳', 'av_zhouding': '周定',
    'av_guopengcheng': '郭鹏程', 'av_wangwanli': '王万里',
    'av_zhaoyong': '赵勇', 'av_zhaoyongfei': '赵永飞',
    'av_xuzhou': '徐洲', 'av_yangdajiang': '杨大江',
    'default': '任远', 'av_zhangqi': '张启', 'av_xiaozhangqi': '小张启',
    'av_wangzhiyuan': '王致远', 'av_chenhui': '陈辉',
    'av_laoxie': '谢洲', 'av_wanli': '程万里',
    'av_wangjianchuan': '王建川', 'av_liuyi': '刘毅',
    'av_chenming': '陈铭', 'av_qinhuai': '秦淮',
}
_cache = {}


def _dirs():
    out = [HERE / 'worlds']
    state = os.getenv('LOCALAPPDATA')
    if state:
        out.append(Path(state) / 'Zhuoban' / 'worlds')
    return out


def _load_key(key):
    if key in _cache:
        return _cache[key]
    data = None
    for d in _dirs():
        p = d / (key + '.json')
        if p.is_file():
            try:
                data = json.loads(p.read_text('utf8'))
                break
            except (OSError, ValueError):
                pass
    _cache[key] = data
    return data


def for_avatar(avatar):
    key = WORK_FOR_AVATAR.get(avatar or 'default')
    return _load_key(key) if key else None


def _aliases(c):
    vals = [str(c.get('name', ''))] + [str(a) for a in (c.get('aliases') or [])]
    return [a.strip() for a in vals if a and a.strip()]


def _mentioned(world, text):
    hits = set()
    for c in world.get('characters') or []:
        for alias in _aliases(c):
            if alias in text:
                hits.add(c.get('name'))
                break
    return hits


def _keywords(text):
    text = (text or '').lower()
    out = set()
    for seg in re.findall(r'[\u4e00-\u9fff]{2,}|[a-z0-9]{2,}', text):
        if re.fullmatch(r'[a-z0-9]+', seg):
            out.add(seg)
        else:
            for i in range(len(seg) - 1):
                out.add(seg[i:i + 2])
    return out


def build_context(avatar, question='', history='', display_name=None, max_chars=6000):
    world = for_avatar(avatar)
    if not world:
        return ''
    role = ROLE_NAME.get(avatar or 'default', '')
    # 用户把默认/内置角色改名并换了人设时，不再加载原角色的小说设定（避免身份串味）
    if display_name and role and str(display_name).strip() != role:
        return ''
    chars = world.get('characters') or []
    by_name = {c.get('name'): c for c in chars if c.get('name')}
    text = (question or '') + ' ' + (history or '')
    mentioned = _mentioned(world, text)
    chosen = []
    if role in by_name:
        chosen.append(role)
    for n in mentioned:
        if n in by_name and n not in chosen:
            chosen.append(n)
    # include close relations of the role / mentioned people
    for base in list(chosen):
        c = by_name.get(base) or {}
        for r in c.get('relations') or []:
            w = r.get('who')
            if w in by_name and w not in chosen:
                chosen.append(w)
    chosen = chosen[:8]
    kws = _keywords(question)
    events = world.get('events') or []
    scored = []
    for i, e in enumerate(events):
        parts = [str(p) for p in (e.get('participants') or [])]
        blob = ' '.join([str(e.get(k, '')) for k in ('time', 'place', 'summary', 'result')]) + ' ' + ' '.join(parts)
        score = 0
        if mentioned and any(p in mentioned for p in parts):
            score += 6
        if role and role in parts:
            score += 2
        if any(p in chosen for p in parts):
            score += 1
        low = blob.lower()
        for w in kws:
            if w in low:
                score += 1
        scored.append((score, int(e.get('order') or i), i, e))
    picked = [x for x in scored if x[0] > 0]
    picked.sort(key=lambda x: (-x[0], x[1]))
    picked = picked[:10]
    picked.sort(key=lambda x: x[1])

    lines = ['【结构化设定：人物档案、事件与时间线（这是最权威的设定依据；别名都指同一个人，回答人物、关系、时间问题时必须以此为准，绝不能把不同人物的经历混在一起；这里没有记载的就说记不清，不要编造）】']
    if chosen:
        lines.append('人物档案：')
        for n in chosen:
            c = by_name.get(n) or {}
            al = [a for a in (c.get('aliases') or []) if a != n]
            rels = '；'.join('%s=%s' % (r.get('who'), r.get('relation')) for r in (c.get('relations') or []) if r.get('who'))
            row = '- %s' % n
            if al:
                row += '（别名：%s）' % '、'.join(al[:8])
            if c.get('identity'):
                row += '｜身份：%s' % c.get('identity')
            if c.get('personality'):
                row += '｜性格：%s' % c.get('personality')
            if rels:
                row += '｜关系：%s' % rels
            lines.append(row)
    timeline = world.get('timeline') or []
    if timeline:
        lines.append('故事时间线：')
        for i, t in enumerate(sorted(timeline, key=lambda x: int(x.get('order') or 0))[:20]):
            lines.append('%d. %s：%s' % (int(t.get('order') or (i + 1)), t.get('phase', ''), t.get('summary', '')))
    if picked:
        lines.append('相关事件（按时间先后）：')
        for _, order, _, e in picked:
            parts = '、'.join(str(p) for p in (e.get('participants') or []))
            row = '- [%s] ' % (e.get('time') or '故事中')
            if e.get('place'):
                row += '地点：%s；' % e.get('place')
            if parts:
                row += '参与者：%s；' % parts
            row += str(e.get('summary', '')).strip()
            if e.get('result'):
                row += '（结果：%s）' % str(e.get('result')).strip()
            lines.append(row)
    out = '\n'.join(lines)
    return out[:max_chars]
