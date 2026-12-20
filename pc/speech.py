# -*- coding: utf-8 -*-
"""Local read-aloud with per-avatar voice references (ZipVoice via sherpa-onnx)."""
import html, os, queue, re, shutil, threading, time, wave
from pathlib import Path

import numpy as np
from gpu_voice import GPU
from PyQt5.QtCore import QObject, pyqtSignal

try:
    import sherpa_onnx
except Exception:
    sherpa_onnx = None


# Words that zero-shot TTS often mispronounces, mainly classical Chinese and proper nouns.
# Values are homophones with the intended pronunciation; only the spoken audio is affected.
PRONOUNCE_FIXES = {
    # Context matters: never change every occurrence of 都, 会, 长, etc.
    '洪都新府':'洪督新府', '牛斗之墟':'牛抖之墟', '陈蕃':'陈凡',
    '宾主尽':'宾主进', '都督':'督督', '休假':'休架',
    '潦水尽':'潦水进', '崇阿':'崇婀', '长洲':'常洲', '重霄':'虫霄',
    '长天一色':'常天一色', '彭蠡':'彭里', '逸兴':'逸幸',
    '兴尽':'幸进', '望长安':'望常安', '目吴会':'目吴快',
    '尽是他乡':'进是他乡', '于长沙':'于常沙', '宁移白首':'泞移白首',
    '处涸辙':'楚涸辙', '弱冠':'弱贯', '之长风':'之常风',
    '叨陪':'涛陪', '朝飞南浦':'昭飞南浦', '槛外':'剑外',
    '长江':'常江', '长河':'常河', '长空':'常空', '长夜':'常夜',
    '长亭':'常亭', '长歌':'常歌', '长城':'常城', '长路':'常路',
    '重山':'虫山', '重阳':'虫阳', '重楼':'虫楼', '重峦':'虫峦',
    '朝辞':'昭辞', '朝霞':'昭霞', '朝露':'昭露', '朝朝暮暮':'昭昭暮暮',
    '一叶扁舟':'一叶篇舟', '扁舟':'篇舟',
    '尽头':'进头', '尽收眼底':'进收眼底', '尽善尽美':'进善进美',
    '庾信': '雨信',
    '殷仲文': '因仲文',
    '剞劂': '机决',
    '槎枿': '茶聂',
    '睗睒': '是闪',
    '载瘿': '载影',
    '欹卧': '七卧',
    '盘坳': '盘傲',
    '水蹙': '水促',
    '唳鹤': '利鹤',
    '眩目': '炫目',
    '重重碎锦': '虫虫碎锦',
    '长年悲': '常年悲',
    '曲抱': '取抱',
    '鄱阳湖': '婆阳湖',
    '句读': '句豆',
    '可汗': '克寒',
    '龟裂': '军裂',
    '单于': '蝉于',
    '吐蕃': '土波',
    '回纥': '回河',
    '女红': '女工',
    '龟兹': '秋词',
    '大宛': '大冤',
    '月氏': '月支',
    '阏氏': '烟支',
    '汤汤': '商商',
    '亳州': '博州',
    '六安': '路安',
    '蚌埠': '蹦布',
}


def apply_pronunciation(text, extra=None):
    fixes = dict(PRONOUNCE_FIXES)
    if extra:
        fixes.update(extra)
    for word in sorted(fixes, key=len, reverse=True):
        if word:
            text = text.replace(word, fixes[word])
    return text


# ---- lexicon-aware English fixes (same rules as mobile normalizeEnglish / enLexiconFixes) ----
# lexicon-en-us.txt (inside model.zip) is an IPA word list; a word missing from it is OOV for
# sherpa and is skipped mid-sentence.  ALL-CAPS abbreviations, hyphen / underscore / dotted
# identifiers and unknown words are spelled out so every token the voice receives can be read.
_EN_LEX_LAST = None


def _en_lexicon_file():
    base = Path(__file__).resolve().parent
    import sys
    portable = Path(sys.executable).parent / 'data/speech/models/zipvoice/lexicon-en-us.txt'
    if portable.is_file():
        return portable
    for p in (base / 'zhuoban_tts' / 'model.zip', base / 'model.zip',
              base.parent / 'mobile' / 'android' / 'app' / 'src' / 'main' / 'assets' / 'zhuoban_tts' / 'model.zip'):
        if p.is_file():
            return p
    local = Path(os.environ.get('LOCALAPPDATA', '')) / 'Zhuoban' / 'speech' / 'models' / 'zipvoice' / 'lexicon-en-us.txt'
    return local if local.is_file() else None


def en_lexicon_words():
    """Lower-case single-word keys of lexicon-en-us.txt, minus the unusable entries."""
    global _EN_LEX_LAST
    if _EN_LEX_LAST is None:
        words = set()
        p = _en_lexicon_file()
        try:
            if p is not None and p.suffix == '.zip':
                import zipfile
                with zipfile.ZipFile(p) as z:
                    data = z.read('models/zipvoice/lexicon-en-us.txt').decode('utf-8', 'ignore')
            elif p is not None:
                data = p.read_text('utf-8', 'ignore')
            else:
                data = ''
            for line in data.splitlines():
                if not line or line.startswith('#'):
                    continue
                w = line.split(' ', 1)[0].strip().lower()
                if w.isalpha() and w not in ('i', 'a', 'an', 'the', 'is', 'are', 'was', 'were', 'be', 'been', 'am', 'and', 'or', 'but', 'if', 'of', 'to', 'in', 'on', 'at', 'by', 'for', 'with', 'from', 'as', 'it', 'its', 'this', 'that', 'these', 'those', 'he', 'she', 'they', 'we', 'you', 'his', 'her', 'their', 'my', 'your', 'our', 'not', 'no', 'yes', 'so', 'do', 'does', 'did', 'have', 'has', 'had', 'will', 'can', 'may', 'just', 'now', 'here', 'there', 'what', 'who', 'how', 'when', 'where', 'why', 'ok', 'okay', 'oh', 'ah', 'um', 'uh', 'hmm', 'wow', 'hi', 'hey', 'bye', 'thanks') and w not in ('a', 'e', 'i') and w != 'http':
                    words.add(w)
        except Exception:
            pass
        _EN_LEX_LAST = words
    return _EN_LEX_LAST


def _en_plain(tok):
    """One alphabetic word (original case kept): acronyms / unknown words -> letter names."""
    if len(tok) == 1:
        return tok
    # CamelCase / mixed-case identifiers: OpenMeteo -> Open Meteo, WeatherAPI -> Weather A P I
    if not tok.isupper() and not tok.islower():
        parts = re.findall(r'[A-Z]+(?![a-z])|[A-Z][a-z]*|[a-z]+', tok)
        if len(parts) > 1:
            return ' '.join(_en_plain(x) for x in parts)
    if tok.isupper():
        if tok in ('AM', 'PM'):
            return tok.lower()
        if tok in ('I', 'A'):
            return tok
        return ' '.join(tok)
    low = tok.lower()
    if low in ('i', 'a', 'an', 'the', 'is', 'are', 'was', 'were', 'be', 'been', 'am', 'and', 'or', 'but', 'if', 'of', 'to', 'in', 'on', 'at', 'by', 'for', 'with', 'from', 'as', 'it', 'its', 'this', 'that', 'these', 'those', 'he', 'she', 'they', 'we', 'you', 'his', 'her', 'their', 'my', 'your', 'our', 'not', 'no', 'yes', 'so', 'do', 'does', 'did', 'have', 'has', 'had', 'will', 'can', 'may', 'just', 'now', 'here', 'there', 'what', 'who', 'how', 'when', 'where', 'why', 'ok', 'okay', 'oh', 'ah', 'um', 'uh', 'hmm', 'wow', 'hi', 'hey', 'bye', 'thanks') or low == 'http':
        return tok
    if low in ('https', 'http'):
        return ' '.join(tok)  # not in the IPA list; spell it like the letters it is
    if tok.islower() and low in ('a', 'e', 'i'):
        return tok
    if low in ('a', 'e', 'i'):  # upper-case letter at the start of a word ("Apple" is known anyway)
        return tok
    if low in en_lexicon_words():
        return tok
    return ' '.join(tok)


def _en_words(tok):
    """Readable replacement for one ASCII token (may contain digits, dots, hyphens, underscores)."""
    if not tok:
        return tok
    if re.search(r'[-_\u2013\u2014]', tok):
        out = []
        for part in re.split(r'([-_\u2013\u2014])', tok):
            if part in ('-', '_', '\u2013', '\u2014'):
                out.append(' ')
            elif part:
                out.append(_en_words(part))
        return ''.join(out)
    if '.' in tok:
        # dotted identifiers: github.com -> github dot com, api.open-meteo.com -> api dot ...
        # A dotted number ("1.6.6"), an abbreviated phrase ("e.g.", "a.m.", "U.S.") or anything
        # with digits inside ("v1.2") is left to the number rules: those are handled before
        # the lexicon pass, which only sees complete words at this point.
        if re.search(r'\d', tok) or re.search(r'\.[A-Za-z]\.', tok) or re.search(r'(^|\.)[A-Za-z]\.($|\.)', tok):
            return tok
        ds = tok.split('.')
        if len(ds) >= 2 and all((not d) or d.isalpha() for d in ds):
            bits = [ _en_plain(d) for d in ds if d ]
            return ' dot '.join(bits) + ('' if ds[-1] else '.')
        return tok
    if tok.isdigit():
        return ' ' + tok + ' '
    m = re.fullmatch(r'([A-Za-z]*)(\d+)([A-Za-z]*)', tok)
    if m and (m.group(1) or m.group(3)):
        left, digits, right = m.groups()
        return (_en_plain(left) if left else '') + ' ' + digits + ' ' + (_en_plain(right) if right else '')
    if tok.isalpha():
        return _en_plain(tok)
    return tok


def en_lexicon_fixes(text):
    """INTJ -> I N T J, Open-Meteo -> Open M e t e o, temperature_2m -> temperature two m,
    github.com -> github dot com; unknown words are letter-spelled so sherpa skips nothing."""
    return re.sub(r"[A-Za-z][A-Za-z0-9'.\-_\u2013\u2014]*",
                  lambda mo: _en_words(mo.group(0)), text)


# ZipVoice tokens.txt has no % ° ℃ ~; a pure symbol/digit string synthesises an empty clip.
# Normalise percentages/temperatures/ranges/decimals/wind speed to Chinese readings before synthesis.
_ZH_DIGITS = '零一二三四五六七八九'
_ZH_UNITS = ('', '十', '百', '千')
_ZH_BIG = ('', '万', '亿')


def _zh_int_section(n):
    out, zero = '', False
    for i in range(3, -1, -1):
        d = (n // 10 ** i) % 10
        if d == 0:
            if out and i > 0:
                zero = True
        else:
            if zero:
                out += '零'
                zero = False
            out += _ZH_DIGITS[d] + _ZH_UNITS[i]
    return out


def zh_int(num):
    s = str(num).lstrip('0') or '0'
    if len(s) > 9:
        return ''.join(_ZH_DIGITS[int(c)] for c in s)
    n = int(s)
    if n == 0:
        return '零'
    parts, gi = [], 0
    while n > 0:
        seg = n % 10000
        if seg > 0:
            seg_text = _zh_int_section(seg) + _ZH_BIG[gi]
            if seg < 1000 and parts:
                seg_text = '零' + seg_text
            parts.insert(0, seg_text)
        elif parts and not parts[0].startswith('零'):
            parts.insert(0, '零')
        n //= 10000
        gi += 1
    out = re.sub('零+', '零', ''.join(parts))
    if out.startswith('一十'):
        out = out[1:]
    return out.rstrip('零')


def zh_num_str(s):
    s = str(s).strip().lstrip('0') or '0'
    if '.' in s:
        ip, fp = s.split('.', 1)
    else:
        ip, fp = s, ''
    out = zh_int(ip)
    if fp:
        out += '点' + ''.join(_ZH_DIGITS[int(c)] for c in fp)
    return out


# ---- English readings for digits/symbols ----------------------------------------------------
# ZipVoice has no espeak text-normalisation: tokens.txt has digits but neither lexicon has a
# numeric entry, so bare "19°C" leaves digits OOV (skipped) and clips the sentence.
# When a sentence is English (Latin letters, no Han) read digits/symbols as English words.
_EN_ONES = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten',
            'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen',
            'eighteen', 'nineteen']
_EN_TENS = ['', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety']
_EN_ORD_ONES = ['', 'first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth',
                'ninth', 'tenth', 'eleventh', 'twelfth', 'thirteenth', 'fourteenth', 'fifteenth',
                'sixteenth', 'seventeenth', 'eighteenth', 'nineteenth']
_EN_ORD_TENS = {'20': 'twentieth', '30': 'thirtieth', '40': 'fortieth', '50': 'fiftieth',
                '60': 'sixtieth', '70': 'seventieth', '80': 'eightieth', '90': 'ninetieth'}
_EN_SCALES = ((10 ** 12, 'trillion'), (10 ** 9, 'billion'), (10 ** 6, 'million'), (1000, 'thousand'))
_EN_ORD_SCALES = {10 ** 12: 'trillionth', 10 ** 9: 'billionth', 10 ** 6: 'millionth',
                  1000: 'thousandth', 100: 'hundredth'}
_EN_SYMBOLS = (('&', ' and '), ('+', ' plus '), ('=', ' equals '), ('@', ' at '), ('#', ' number '),
               ('×', ' times '), ('÷', ' divided by '), ('±', ' plus or minus '), ('~', ' to '),
               ('～', ' to '))
_CUR_WORD = {'$': ('dollar', 'dollars'), '€': ('euro', 'euros'), '£': ('pound', 'pounds'),
             '¥': ('yuan', 'yuan'), '￥': ('yuan', 'yuan')}
_CUR_RE = r'([$€£¥￥])\s*(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s+([mMbBkKtT])[.,]?(?![A-Za-z]))?'
_CUR_MULT = {'m': 'million', 'b': 'billion', 'k': 'thousand', 't': 'trillion'}


def en_int(n):
    """Cardinal reading of a non-negative integer."""
    if n < 20:
        return _EN_ONES[n]
    if n < 100:
        t, o = divmod(n, 10)
        return _EN_TENS[t] + (' ' + _EN_ONES[o] if o else '')
    if n < 1000:
        h, r = divmod(n, 100)
        return _EN_ONES[h] + ' hundred' + (' ' + en_int(r) if r else '')
    for value, name in _EN_SCALES:
        if n >= value:
            q, r = divmod(n, value)
            return en_int(q) + ' ' + name + (' ' + en_int(r) if r else '')
    # > 10^15: read digit by digit (huge ids, hashes...)
    return ' '.join(_EN_ONES[int(c)] for c in str(n))


def en_ordinal(n):
    if n <= 0:
        return en_int(n)
    if n < 20:
        return _EN_ORD_ONES[n]
    if n < 100:
        t, o = divmod(n, 10)
        return _EN_TENS[t] + ' ' + _EN_ORD_ONES[o] if o else _EN_ORD_TENS[str(n)]
    if n < 1000:
        h, r = divmod(n, 100)
        return _EN_ONES[h] + ' hundred' + (' ' + en_ordinal(r) if r else 'th')
    for value, name in _EN_SCALES:
        if n >= value and n % value == 0:
            return en_int(n // value) + ' ' + _EN_ORD_SCALES[value]
    return en_int(n) + 'th'


def en_number(s):
    """Read a digit string: decimals, years (2026 -> twenty twenty-six), leading zeros."""
    s = str(s).strip()
    sign = ''
    if re.fullmatch(r'\d+(?:\.\d+){2,}', s):
        # version-like dotted run: one point six point six
        return ' point '.join(en_int(int(p)) if i == 0 else ' '.join(_EN_ONES[int(c)] for c in p)
                               for i, p in enumerate(s.split('.')))
    if s[:1] in ('-', '\u2212'):
        sign, s = 'minus ', s[1:]
    elif s[:1] == '+':
        sign, s = 'plus ', s[1:]
    if ',' in s and re.match(r'^\d{1,3}(,\d{3})+(\.\d+)?$', s):
        s = s.replace(',', '')
    if '.' in s:
        ip, fp = s.split('.', 1)
        if not ip.isdigit() or not fp.isdigit() or not fp:
            return sign + (en_int(int(ip)) if ip.isdigit() and ip else 'zero') + ' point ' + ' '.join(
                _EN_ONES[int(c)] if c.isdigit() else _en_digits(c) for c in fp)
        return sign + (en_int(int(ip)) if ip else 'zero') + ' point ' + ' '.join(_EN_ONES[int(c)] for c in fp)
    if len(s) > 1 and s[0] == '0':
        return sign + ' '.join(_EN_ONES[int(c)] for c in s)
    if len(s) == 4 and 1100 <= int(s) <= 2099 and s[2:] != '00':
        hi, lo = int(s[:2]), int(s[2:])
        return sign + en_int(hi) + ' ' + (en_int(lo) if lo >= 10 else 'oh ' + _EN_ONES[lo])
    return sign + en_int(int(s))


def _en_digits(s):
    return ' '.join(_EN_ONES[int(c)] for c in s if c.isdigit())


def _en_clock(mo):
    h, m, ap = int(mo.group(1)), int(mo.group(2)), (mo.group(3) or '').replace(' ', '').lower()
    if m == 0:
        out = en_int(h)
        if ap in ('a.m.', 'a.m', 'am'):
            return out + ' a m'
        if ap in ('p.m.', 'p.m', 'pm'):
            return out + ' p m'
        return out + (" o'clock" if 1 <= h <= 12 else ' hundred')
    out = en_int(h) + ' ' + (_EN_ONES[m] if m < 10 else en_int(m))
    if ap in ('a.m.', 'a.m', 'am'):
        out += ' a m'
    elif ap in ('p.m.', 'p.m', 'pm'):
        out += ' p m'
    return out


def _en_temp(mo):
    out = en_number((mo.group(1) or '') + mo.group(2)) + ' degrees'
    unit = (mo.group(3) or '').upper()
    return out + (' Celsius' if unit == 'C' else ' Fahrenheit' if unit == 'F' else '')


def _money_amount(cur, val, unit):
    singular, plural = _CUR_WORD[cur]
    try:
        one = float(val.replace(',', '')) == 1.0
    except ValueError:
        one = False
    if unit:
        unit = unit.lower()
        scale = {'m': 'million', 'b': 'billion', 'k': 'thousand', 't': 'trillion'}.get(unit, unit)
        # "$1.5 million": the amount (incl. scale) reads as one number, then "dollars"
        return en_number(val) + ' ' + scale + ' ' + (singular if one else plural)
    ip, _, fp = val.partition('.')
    if not fp:
        return en_number(ip) + ' ' + (singular if one else plural)
    if cur == '$':
        frac = fp.lstrip('0')
        return en_number(ip) + ' ' + plural + (' and ' + en_number(frac) + ' cents' if frac else '')
    return en_number(val) + ' ' + plural


def _en_money(mo):
    return _money_amount(mo.group(1), mo.group(2), None)


def _en_money_scale(cur, val, unit):
    return _money_amount(cur, val, unit)


def _en_symbols(t):
    for k, v in _EN_SYMBOLS:
        t = t.replace(k, v)
    return t


def normalize_english(text):
    """Numbers/symbols in an English sentence -> words the English IPA lexicon can read."""
    t = str(text or '')
    # clock times: "6:05 a.m.", "5:30 p.m.", "6:00 a.m."
    t = re.sub(r'(?<![\d:])(\d{1,2}):(\d{2})\s*([AaPp]\.?\s?[Mm]\.?)', _en_clock, t)
    # bare meridiem: "at 6 a.m." -> "at six a m"
    t = re.sub(r'\b(\d{1,2})(\s*)([AaPp]\.?\s?[Mm]\.?)',
               lambda mo: en_int(int(mo.group(1))) + ' ' + mo.group(3)[0] + ' m', t)
    # ordinals: 1st, 2nd, 21st, 23rd
    t = re.sub(r'(?<![A-Za-z0-9])(\d+)(st|nd|rd|th)\b', lambda mo: en_ordinal(int(mo.group(1))), t, flags=re.I)
    # temperature values and ranges ("19°C", "-5°C", "5~12°C", "100.4°F")
    t = re.sub(r'(?<![\d.])([-\u2212+]?)(\d+(?:\.\d+)?)\s*[~～\-\u2013\u2014]\s*([-\u2212+]?)(\d+(?:\.\d+)?)\s*(?:°\s*([CcFf])(?![A-Za-z])|℃|℉)',
               lambda mo: en_number(mo.group(1) + mo.group(2)) + ' to '
               + en_number(mo.group(3) + mo.group(4)) + ' degrees'
               + ((' ' + ('Celsius' if mo.group(5).upper() == 'C' else 'Fahrenheit')) if mo.group(5) else ''),
               t)
    t = re.sub(r'(?<![\d.])([-\u2212+]?)(\d+(?:\.\d+)?)\s*(?:°\s*([CcFf])(?![A-Za-z])|℃|℉)', _en_temp, t)
    # percentages
    t = re.sub(r'(?<![\d.])([-\u2212+]?\d+(?:\.\d+)?)\s*[%％]', lambda mo: en_number(mo.group(1)) + ' percent', t)
    # currency: "$30", "$1.5 million", "US$30"
    t = re.sub(r'US\s*\$', '$', t)
    # "$1.5 million" / "$2.3b": a scale word directly after the amount belongs to the currency
    def _money_scale(mo):
        return _en_money_scale(mo.group(1), mo.group(2), mo.group(3))
    t = re.sub(r'([$€£¥￥])\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*(million|billion|thousand|trillion|[mMbBkKtT])\b', _money_scale, t)
    t = re.sub(r'([$€£¥￥])\s*(\d+(?:,\d{3})*(?:\.\d+)?)', _en_money, t)
    # temperatures with a unit word directly attached
    t = re.sub(r'(?<![\d.])([-\u2212+]?\d+(?:\.\d+)?)\s*(?:°|\u00ba)\b', lambda mo: en_number(mo.group(1)) + ' degrees', t)
    # "100 km/h" / "20 m/s" units -> words
    t = re.sub(r'(?<![\d.])(\d+(?:\.\d+)?)\s*km\s*/\s*h\b',
               lambda mo: en_number(mo.group(1)) + ' kilometers per hour', t, flags=re.I)
    t = re.sub(r'(?<![\d.])(\d+(?:\.\d+)?)\s*m\s*/\s*s\b',
               lambda mo: en_number(mo.group(1)) + ' meters per second', t, flags=re.I)
    # spell out acronym letters glued to digits (MP3 -> M P three, CO2 -> C O two, 4K -> four K)
    _en_letters = lambda word: ' '.join(word)
    t = re.sub(r'\b([A-Za-z]{2,})(\d+)', lambda mo: _en_letters(mo.group(1)) + ' ' + _en_digits(mo.group(2)), t)
    # number parts of alphanumerics: B2B -> B two B, 19x19 -> one nine x one nine
    t = re.sub(r'([A-Za-z])(\d+)', lambda mo: mo.group(1) + ' ' + _en_digits(mo.group(2)) + ' ', t)
    t = re.sub(r'(\d+)(?=[A-Za-z])', lambda mo: ' ' + _en_digits(mo.group(1)) + ' ', t)
    # digit runs joined by hyphens: "1-800-555-0199" (phone/id) vs "5-12" / "20-30" (range)
    def _dash_run(mo):
        run = mo.group(0)
        parts = re.split(r'\s*[-\u2013\u2014]\s*', run)
        is_range = len(parts) == 2 and 1 <= len(parts[0]) <= 2 and 1 <= len(parts[1]) <= 2 \
            and int(parts[0]) < int(parts[1])
        if is_range:
            return en_number(parts[0]) + ' to ' + en_number(parts[1])
        return ' ' + ' '.join(_en_digits(x) for x in parts) + ' '
    t = re.sub(r'(?<![\d.])\d+(?:\s*[-\u2013\u2014]\s*\d+)+(?!\d)', _dash_run, t)
    # plus/minus of a number embedded in a word ("x2", "H2O") was handled; plain numbers remain
    t = re.sub(r'(?<![\d.])(\d+(?:\.\d+){2,})(?![\d])(?!\.\d)', lambda mo: en_number(mo.group(1)), t)
    t = re.sub(r'(?<![\d.])([-\u2212+]?)(\d+(?:,\d{3})*(?:\.\d+)?)', lambda mo: en_number(mo.group(1) + mo.group(2)), t)
    return re.sub(r'[ \t]{2,}', ' ', en_lexicon_fixes(_en_symbols(t))).strip()


def normalize_speech_text(text):
    t = str(text or '')
    has_han = bool(re.search(r'[\u4e00-\u9fff]', t))
    has_latin = bool(re.search(r'[A-Za-z]', t))
    if has_latin and not has_han:
        t = normalize_english(t)
    cn = has_han or not has_latin

    def _range(mo):
        sa, a, sb, b = mo.group(1), mo.group(2), mo.group(3), mo.group(4)
        lo = ('零下' if sa else '') + zh_num_str(a)
        hi = ('零下' if sb else '') + zh_num_str(b)
        return lo + '到' + hi + '度'

    def _neg(mo):
        return '零下' + zh_num_str(mo.group(2)) + '度'

    def _temp(mo):
        return zh_num_str(mo.group(1)) + '度'

    def _pct(mo):
        return '百分之' + zh_num_str(mo.group(1))

    t = re.sub(r'([-\u2212]?)(\d+(?:\.\d+)?)\s*[~～\-–—]\s*([-\u2212]?)(\d+(?:\.\d+)?)\s*(?:°\s*[CcFf]|℃|℉|度)', _range, t)
    t = re.sub(r'([-\u2212])\s*(\d+(?:\.\d+)?)\s*(?:°\s*[CcFf]|℃|℉|度)', _neg, t)
    t = re.sub(r'(\d+(?:\.\d+)?)\s*(?:°\s*[CcFf]|℃|℉|°|度)', _temp, t)
    if cn:
        # plain ranges and negative numbers: 12-34 -> 十二到三十四, -1.1 -> 负一点一
        def _num_range(mo):
            lo = ('负' if mo.group(1) else '') + zh_num_str(mo.group(2))
            hi = ('负' if mo.group(3) else '') + zh_num_str(mo.group(4))
            return lo + '到' + hi
        t = re.sub(r'([-\u2212]?)(\d+(?:\.\d+)?)\s*[~～\-–—]\s*([-\u2212]?)(\d+(?:\.\d+)?)', _num_range, t)
        t = re.sub(r'([-\u2212])(\d+(?:\.\d+)?)', lambda mo: '负' + zh_num_str(mo.group(2)), t)
    t = re.sub(r'(\d+(?:\.\d+)?)\s*[%％]', _pct, t)
    t = re.sub(r'(\d+(?:\.\d+)?)\s*km\s*/\s*h', lambda mo: zh_num_str(mo.group(1)) + '公里每小时', t, flags=re.I)
    t = re.sub(r'(\d+(?:\.\d+)?)\s*m\s*/\s*s', lambda mo: zh_num_str(mo.group(1)) + '米每秒', t, flags=re.I)
    if cn:
        t = re.sub(r'(\d+)\.(\d+)', lambda mo: zh_int(mo.group(1)) + '点' + ''.join(_ZH_DIGITS[int(c)] for c in mo.group(2)), t)

        def _year(mo):
            m = mo.group(0)
            if len(m) == 4:
                return ''.join(_ZH_DIGITS[int(c)] for c in m)
            return zh_int(m)

        t = re.sub(r'\d+(?=年)', _year, t)
        t = re.sub(r'\d+', lambda mo: zh_int(mo.group(0)), t)
    t = re.sub(r'[°℃℉%％~～]', '', t)
    return t


def spoken_symbols(t):
    t = re.sub(r'[Ａ-Ｚａ-ｚ０-９＋＝＃＠＆／]', lambda m: chr(ord(m[0])-65248), t)
    t = re.sub('[①-⑳]', lambda m: str(ord(m[0])-9311), t)
    if t.strip() in ('%', '％', '℃', '℉', '*', '/', '°'):
        return {'%':'百分号','％':'百分号','℃':'摄氏度','℉':'华氏度','*':'星号','/':'斜杠','°':'度'}[t.strip()]
    t = re.sub(r'([A-Za-z])\.(?=[a-z]{2,}(?:[^A-Za-z]|$))',r'\1 dot ',t)
    t = re.sub(r'[“”‘’「」『』《》【】"]', ' ', t)
    t = re.sub(r'\.{3,}|…+|—{2,}', '，', t)
    t = re.sub(r'(?<![A-Za-z])Wi[- ]?Fi(?![A-Za-z])', ' wireless network ' if not re.search('[一-鿿]', t) else '无线网络', t, flags=re.I)
    t = re.sub(r'(?<![A-Za-z])(?:[A-Z]\.){2,}', lambda m: m[0].replace('.', ''), t)
    if not re.search('[一-鿿]', t) and re.search('[A-Za-z]', t):
        t = re.sub(r'(\d)\s*/\s*(?=\d)', r'\1 over ', t)
        t = re.sub(r'(\d)\s*\+\s*(?=\d)', r'\1 plus ', t)
        t = re.sub(r'(\d{1,2}):([0-5]\d)(?!\d|\s*[AaPp]\.?[Mm])', r'\1 \2', t)
        return t.replace('≤',' less than or equal to ').replace('≥',' greater than or equal to ').strip()
    def clock(m):
        a,b=m.groups()
        return a+'点'+('整' if b=='00' else ('零' if b[0]=='0' else '')+str(int(b))+'分')
    t = re.sub(r'(?<![\d:])([01]?\d|2[0-3])[:：]([0-5]\d)(?![\d:])',clock,t)
    t = re.sub(r'([￥¥$€£])\s*(\d+(?:,\d{3})*(?:\.\d+)?)',lambda m:m[2].replace(',','')+{'￥':'元','¥':'元','$':'美元','€':'欧元','£':'英镑'}[m[1]],t)
    t = re.sub(r'([a-zA-Z])-(?=\d)',r'\1 杠 ',t)
    t = re.sub(r'(\d)\s*/\s*(?=\d)',r'\1除以',t)
    t = re.sub(r'(\d)\s*[-−]\s*(?=\d+(?:\.\d+)?\s*=)',r'\1减',t)
    t = re.sub(r'(\d)\s*\*(?=\s*\d)',r'\1乘',t)
    t = re.sub(r'(\d+(?:\.\d+)?)\s*(kg|km|cm|mm|MB|GB|ml)(?![A-Za-z/])',lambda m:m[1]+{'kg':'千克','km':'公里','cm':'厘米','mm':'毫米','MB':'兆字节','GB':'吉字节','ml':'毫升'}[m[2]],t)
    for sign,word in {'+':'加','=':'等于','×':'乘','÷':'除以','±':'正负','≤':'小于等于','≥':'大于等于','≠':'不等于','≈':'约等于','<':'小于','>':'大于','@':'艾特','#':'井号','&':'和','㎡':'平方米','²':'平方','³':'立方'}.items():
        t=t.replace(sign,word)
    return t.strip()


def mixed_words(t):
    def say(m):
        part=en_lexicon_fixes(m[0])
        if m[0].isupper() or ' ' in part:
            part=' '.join({'A':'诶','I':'eye','E':'伊'}.get(k,k) for k in part.split())
        return ' '+part+' '
    return re.sub(r'\s+', ' ',re.sub(r"[A-Za-z]+(?:'[a-z]+)?",say,t)).strip()


def for_speech(text, extra=None):
    """Pronunciation fixes + digit/symbol normalisation, the last step before synthesis."""
    source = spoken_symbols(apply_pronunciation(text, extra))
    result = normalize_speech_text(source)
    return mixed_words(result) if re.search('[一-鿿]', source) and re.search('[a-zA-Z]', result) else result


def clean_text(text):
    text = str(text or '')
    text = re.sub(r'```.*?```', '', text, flags=re.S)
    text = re.sub(r'```.*$', '', text, flags=re.S)
    text = re.sub(r'`([^`]*)`', r'\1', text)
    text = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', text)
    text = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'https?://\S+', '', text)
    text = re.sub(r'<[^>]+>', '', text)
    text = html.unescape(text)
    text = re.sub(r'[*#>`~|]+', '', text)
    text = re.sub(r'(?<![A-Za-z0-9])_+|_+(?![A-Za-z0-9])', '', text)
    text = re.sub(r'^\s*(?:[-+•·]|\d+[.、)])\s*', '', text, flags=re.M)
    text = re.sub(r'[ \t\u3000]+', ' ', text)
    return text.strip()


def split_latin_sentences(text):
    """Break on Chinese punctuation anywhere, but a Latin . ! ? only when a space or the end
    follows, so "e.g.", "a.m.", "1.6.6" and "Mr." stay in one piece."""
    return re.split(r'(?<=[。！？!?；;…])|(?<=[.!?])(?=\s|$)|\n+', str(text or ''))


def split_sentences(text, max_len=120, min_len=80):
    text = clean_text(text)
    if not text:
        return []
    raw = split_latin_sentences(text)
    parts = []
    for part in raw:
        part = part.strip()
        if not part:
            continue
        while len(part) > max_len:
            cut = max(part.rfind('，', 0, max_len), part.rfind(',', 0, max_len), part.rfind('、', 0, max_len))
            if cut < max_len // 3:
                cut = max_len - 1
                # never cut inside an English word / number / unit: fall back to the last space
                for m in re.finditer(r'[A-Za-z0-9][A-Za-z0-9.,/%\-]*', part[:max_len + 2]):
                    if m.start() <= cut < m.end():
                        sp = part.rfind(' ', 0, max_len)
                        if sp >= max_len // 4:
                            cut = sp - 1
                        break
            parts.append(part[:cut + 1].strip())
            part = part[cut + 1:].strip()
        if part:
            parts.append(part)
    # Two Latin sentences are joined with a space so "INTJ. Use" never becomes "INTJ.Use".
    def _join(a, b):
        a, b = a.rstrip(), b.lstrip()
        # Latin sentence end before another Latin sentence: keep a space (never "INTJ.Use")
        if a and b and a[-1] in '.!?;' and re.match(r'[A-Za-z0-9]', b[0]):
            return a + ' ' + b
        return a + b
    # Keep short sentences together so the voice has enough context and is less likely to swallow an onset.
    out = []
    buf = ''
    for part in parts:
        if not buf:
            buf = part
        elif len(buf) + len(part) <= max_len:
            buf = _join(buf, part)
        else:
            out.append(buf)
            buf = part
        if len(buf) >= min_len:
            out.append(buf)
            buf = ''
    if buf:
        out.append(buf)
    # Avoid leaving a short phrase alone at the end of a long reading.
    if len(out) >= 2 and len(out[-1]) < 15:
        prev, tail = out[-2:]
        if len(prev + tail) <= max_len:
            out[-2:] = [_join(prev, tail)]
        else:
            cuts = [i+1 for i, ch in enumerate(prev) if ch in '。！？；，,!?'
                    and i+1 >= 20 and 18 <= len(prev)-i-1+len(tail) <= max_len]
            if cuts:
                cut = cuts[-1]
                out[-2:] = [prev[:cut], prev[cut:] + tail]
    return out


def natural_spoken_cut(text):
    '''Prefer a genuine clause break in long chunks; return a source offset.'''
    if len(text) <= 34:
        return len(text)
    candidates = []
    for i, ch in enumerate(text[:36]):
        if ch not in '\uFF0C,\u3001\uFF1A:' or not (11 <= i + 1 <= len(text) - 9):
            continue
        if text[i - 1].isdigit() and text[i + 1].isdigit():
            continue
        if ch in ',:' and text[i - 1].isascii() and text[i + 1].isascii():
            if text[i - 1].isalnum() and text[i + 1].isalnum():
                continue
        candidates.append(i + 1)
    return min(candidates, key=lambda cut: abs(cut - 24)) if candidates else len(text)


def _spoken_clauses(piece):
    while piece:
        cut = natural_spoken_cut(piece)
        yield piece[:cut]
        piece = piece[cut:]


def reading_plan(text):
    """Return chunks and target pauses for both playback and file export."""
    plan = []
    for paragraph in clean_text(text).splitlines():
        pieces = [clause for piece in split_sentences(paragraph, max_len=64, min_len=28)
                  for clause in _spoken_clauses(piece)]
        for i, piece in enumerate(pieces):
            tail = piece.rstrip('”’」』）》" ')
            if i == len(pieces)-1:
                pause = 1.35 if not plan and len(piece) <= 14 else .95
            elif tail.endswith(('。','！','？','!','?','…')):
                pause = .46
            elif tail.endswith(('；',';', '：', ':')):
                pause = .32
            else:
                pause = .15
            plan.append((piece, pause))
    if plan:
        plan[-1] = (plan[-1][0], 0.)
    return plan


def _gap_samples(x, sr, pause):
    """Count quiet time already supplied by the model toward the pause."""
    if pause <= 0:
        return 0
    count = int(sr * pause)
    active = np.flatnonzero(np.abs(x[-count:]) > .009)
    quiet = min(count, len(x)) - 1 - active[-1] if active.size else min(count, len(x))
    return max(0, count - int(quiet))


def read_wav(path):
    with wave.open(str(path), 'rb') as w:
        channels, width, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        data = w.readframes(frames)
    if width != 2:
        raise ValueError('声线参考音请使用 16 位 PCM WAV 格式。')
    if rate < 8000 or rate > 96000 or not data:
        raise ValueError('声线参考音无效或不完整。')
    arr = np.frombuffer(data, dtype='<i2').astype(np.float32) / 32768.0
    if channels > 1:
        arr = arr.reshape(-1, channels).mean(axis=1)
    if arr.size < rate * 0.5:
        raise ValueError('声线参考音太短，请使用 3 到 10 秒的清晰录音。')
    return arr, rate


def _limit_bandwidth(arr, sr, cutoff=6000.0, stop=7600.0):
    """Smooth low-pass that removes the high-frequency vocoder buzz ("电流音").

    Uses an FFT cosine roll-off instead of scipy so packaging stays small.
    """
    arr = np.asarray(arr, dtype=np.float32)
    if arr.size < 32 or sr <= stop:
        return arr
    pad = 2048
    padded = np.pad(arr, (pad, pad), mode='constant')
    spec = np.fft.rfft(padded)
    freqs = np.fft.rfftfreq(padded.size, 1.0 / float(sr))
    gain = np.ones(freqs.shape, dtype=np.float64)
    gain[freqs >= stop] = 0.0
    mid = (freqs > cutoff) & (freqs < stop)
    gain[mid] = 0.5 + 0.5 * np.cos(np.pi * (freqs[mid] - cutoff) / (stop - cutoff))
    # Zero-phase 70 Hz high-pass, combined with the existing treble roll-off.
    gain *= freqs**4 / (freqs**4 + 70.0**4)
    out = np.fft.irfft(spec * gain, n=padded.size)[pad:pad + arr.size]
    return out.astype(np.float32)


def _reduce_noise_floor(arr, sr, threshold=0.0068, ratio=2.6, floor_db=-14.0, balance=False):
    """Gentle downward expander: lowers hiss during pauses without touching speech.

    Only frames below the configured threshold are attenuated, with
    smoothed gain so no clicks or abrupt level jumps are introduced.
    """
    x = np.asarray(arr, dtype=np.float32)
    if x.size < 64:
        return x
    # 30 ms RMS at 5 ms intervals. Smooth in dB to preserve consonants.
    hop = max(1, int(sr * .005))
    points = np.arange(0, x.size, hop)
    radius = 3 * hop
    power = np.r_[0., np.cumsum(x.astype(np.float64)**2)]
    lo, hi = np.maximum(0, points-radius), np.minimum(x.size, points+radius)
    rms = np.sqrt(np.maximum((power[hi]-power[lo])/(hi-lo), 1e-12))
    gain_db = np.clip(20*np.log10(rms/threshold)*(ratio-1), floor_db, 0)
    kernel = np.exp(-.5*(np.arange(-8,9)/2.4)**2)
    smooth = np.convolve(np.pad(gain_db, 8, mode='edge'), kernel/kernel.sum(), 'valid')
    curve = np.interp(np.arange(x.size), points, smooth)
    out = x * np.power(10., curve/20).astype(np.float32)
    # Match loud syllables only for the complete polishing pipeline.
    # Leave the stand-alone noise reducer at unity gain.
    level = float(np.percentile(rms, 90)) if balance else 0.
    scale = min(1.25, .159 / level) if level > .035 else 1.
    out *= min(scale, .91 / max(.001, float(np.max(np.abs(out)))))
    return out


def _prepare_reference(x, sr):
    """Shorten long quiet gaps in memory. Keep breaths near speech and word tails."""
    hop = max(1, int(sr * .01))
    frames = x[:len(x)//hop*hop].reshape(-1, hop)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    quiet = rms < min(.007, np.percentile(rms, 90) * .04)
    edges = np.flatnonzero(np.diff(np.r_[0, quiet, 0])).reshape(-1, 2)
    pieces, pos = [], 0
    for i, j in edges:
        if i == 0 and j >= 25:
            pos = (j - 8) * hop
        elif i and j < len(frames) and j-i >= 50:
            # Join only quiet samples, with a 10 ms crossfade.
            a, b = (i + 17)*hop, (j - 15)*hop
            ramp = np.linspace(0, 1, hop, dtype=np.float32)
            pieces.extend([x[pos:a], x[a:a+hop]*(1-ramp) + x[b:b+hop]*ramp])
            pos = b + hop
    result = np.concatenate(pieces + [x[pos:]])
    return result if len(result) >= sr * 2 else x


class Speaker(QObject):
    notice = pyqtSignal(str)
    state = pyqtSignal(str, str)

    def __init__(self, folder):
        super().__init__()
        self.folder = Path(folder)
        self.model_dir = self.folder / 'models' / 'zipvoice'
        self.voices_dir = self.folder / 'voices'
        self.tmp_dir = self.folder / 'tmp'
        self.avatar = 'default'
        self.tts = None
        self.backend = "CPU"
        self._closed = False
        self._engine_key = None
        self._lock = threading.Lock()
        self._gen = 0
        self._busy = False
        self.queue = queue.Queue()
        self._worker = None

    def busy(self):
        return self._busy

    def model_ready(self):
        names = ['encoder.int8.onnx', 'decoder.int8.onnx', 'tokens.txt', 'lexicon.txt', 'vocos_24khz.onnx']
        return all((self.model_dir / n).is_file() for n in names) and (self.model_dir / 'espeak-ng-data').is_dir()

    def english_lexicon(self):
        """Optional English IPA lexicon (the Chinese lexicon only covers Hanzi)."""
        for d in (self.model_dir, self.folder / 'models' / 'zipvoice-en', self.folder / 'models'):
            p = d / 'lexicon-en-us.txt'
            if p.is_file():
                return p
        return None

    def pronunciation(self):
        fixes = {}
        path = self.folder / 'pronounce.txt'
        try:
            lines = path.read_text('utf8').splitlines()
        except OSError:
            return fixes
        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            for sep in ('=>', '=', '＝'):
                if sep in line:
                    word, value = (x.strip() for x in line.split(sep, 1))
                    if word and value:
                        fixes[word] = value
                    break
        return fixes

    def voice_path(self, aid):
        for key in (aid, 'default'):
            wav = self.voices_dir / (key + '.wav')
            txt = self.voices_dir / (key + '.txt')
            if wav.is_file() and txt.is_file():
                return key, wav, txt
        return None, None, None

    def voice_id(self, aid):
        return self.voice_path(aid)[0]

    def set_avatar(self, aid):
        aid = aid or 'default'
        changed = aid != self.avatar
        self.avatar = aid
        if changed:
            self.stop()

    def set_voice_files(self, aid, wav_path, text):
        text = str(text or '').strip()
        if not text:
            raise ValueError('请填写参考录音里说的准确文字。')
        if len(text) > 400:
            raise ValueError('参考文字过长，请使用 3 到 10 秒的录音和文字。')
        samples, rate = read_wav(wav_path)
        self.voices_dir.mkdir(parents=True, exist_ok=True)
        target = self.voices_dir / ((aid or 'default') + '.wav')
        shutil.copyfile(str(wav_path), str(target))
        (self.voices_dir / ((aid or 'default') + '.txt')).write_text(text, 'utf8')
        return len(samples) / rate

    def has_voice(self, aid):
        key = aid or 'default'
        return (self.voices_dir / (key + '.wav')).is_file() and (self.voices_dir / (key + '.txt')).is_file()

    def voice_text(self, aid):
        _key, _wav, txt = self.voice_path(aid)
        if not txt:
            return ''
        try:
            return txt.read_text('utf8').strip()
        except OSError:
            return ''

    def set_voice_text(self, aid, text):
        text = str(text or '').strip()
        if not text:
            raise ValueError('请填写参考录音里说的准确文字。')
        if len(text) > 400:
            raise ValueError('参考文字过长，请使用 3 到 10 秒的录音和文字。')
        key = aid or 'default'
        if not (self.voices_dir / (key + '.wav')).is_file():
            raise ValueError('这个角色还没有专属参考录音，请先选择录音文件。')
        self.voices_dir.mkdir(parents=True, exist_ok=True)
        (self.voices_dir / (key + '.txt')).write_text(text, 'utf8')

    def clear_voice(self, aid):
        key = aid or 'default'
        if key == 'default':
            raise ValueError('默认声线不能移除，可以替换参考录音。')
        removed = False
        for ext in ('.wav', '.txt', '.speed.txt'):
            f = self.voices_dir / (key + ext)
            if f.exists():
                try:
                    f.unlink()
                    removed = True
                except OSError:
                    pass
        return removed

    def _ensure_worker(self):
        with self._lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._loop, daemon=True, name='zhuoban-speech')
                self._worker.start()

    def _ensure_engine(self):
        if self.tts is not None:
            return self.tts
        if sherpa_onnx is None:
            raise RuntimeError('朗读组件不可用，请重新安装桌伴。')
        if not self.model_ready():
            raise RuntimeError('还没有安装本地语音模型，无法朗读。')
        gpu = self.folder / 'gpu'
        if (gpu / 'decoder.gpu.onnx').is_file() and (gpu / 'onnxruntime.dll').is_file() and not (self.folder / 'cpu-only.txt').exists():
            try:
                self.tts = GPU(self.folder)
                return self.tts
            except OSError:
                pass
        self.tts = self._build_engine('cpu', self.model_dir / 'decoder.int8.onnx')
        return self.tts

    def _build_engine(self, provider, decoder):
        m = self.model_dir
        lexicons = [str(m / 'lexicon.txt')]
        en = self.english_lexicon()
        if en is not None:
            # sherpa-onnx splits the lexicon option on ',' and loads every file into one lexicon.
            lexicons.append(str(en))
        config = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(
                zipvoice=sherpa_onnx.OfflineTtsZipvoiceModelConfig(
                    tokens=str(m / 'tokens.txt'),
                    encoder=str(m / 'encoder.int8.onnx'),
                    decoder=str(decoder),
                    vocoder=str(m / 'vocos_24khz.onnx'),
                    data_dir=str(m / 'espeak-ng-data'),
                    lexicon=','.join(lexicons),
                ),
                num_threads=min(4, os.cpu_count() or 2),
                provider=provider,
                debug=False,
            ),
            rule_fsts='',
            max_num_sentences=1,
        )
        return sherpa_onnx.OfflineTts(config)

    def _reference(self, aid):
        key, wav, txt = self.voice_path(aid)
        if not wav:
            raise RuntimeError('当前形象还没有声线，可在右键菜单里设置声线参考音。')
        samples, rate = read_wav(wav)
        text = txt.read_text('utf8').strip()
        if not text:
            raise RuntimeError('当前形象的声线参考文字是空的。')
        return _prepare_reference(samples, rate), rate, text, key

    def _write_wav(self, samples, rate, path):
        arr = np.asarray(samples, dtype=np.float32)
        pcm = np.clip(arr * 32767.0, -32768, 32767).astype('<i2')
        with wave.open(str(path), 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(int(rate))
            w.writeframes(pcm.tobytes())

    def speech_speed(self):
        try:
            raw = (self.folder / 'speed.txt').read_text('utf8').strip().splitlines()[0].strip()
            value = float(raw)
            if 0.6 <= value <= 1.5:
                return value
        except (OSError, ValueError, IndexError):
            pass
        return 0.9

    def voice_speed(self, key=None):
        """Per-voice speed from voices/<voice>.speed.txt, else the global speed."""
        if key:
            try:
                raw = (self.voices_dir / (key + '.speed.txt')).read_text('utf8').strip().splitlines()[0].strip()
                value = float(raw)
                if 0.6 <= value <= 1.5:
                    return value
            except (OSError, ValueError, IndexError):
                pass
        return self.speech_speed()

    def _generate(self, tts, text, ref):
        samples, rate, ref_text = ref[:3]
        key = ref[3] if len(ref) > 3 else None
        spoken = for_speech(text, self.pronunciation())
        speed = self.voice_speed(key)
        def once():
            engine = tts
            if isinstance(tts, GPU):
                if not tts.failed:
                    try:
                        result = tts.run(spoken, ref_text, samples, rate, speed, 6)
                        self.backend = 'GPU'
                        return result
                    except Exception:
                        if self._closed:
                            raise
                        tts.failed = True
                        tts.close()
                        self.backend = 'CPU'
                        self.tts = self._build_engine('cpu', self.model_dir / 'decoder.int8.onnx')
                engine = self.tts
            audio = engine.generate(spoken, ref_text, samples, rate, speed=speed, num_steps=4)
            return np.asarray(audio.samples, dtype=np.float32), float(audio.sample_rate or rate)
        def quality(arr, sr):
            # Lower is better. Penalise two ZipVoice failure modes:
            # 1) click/pop glitches (very large sample-to-sample jumps);
            # 2) a nearly silent opening compared with the rest (swallowed first word).
            if not arr.size or not np.isfinite(arr).all() or np.max(np.abs(arr)) < .0005:
                return float("inf")
            score = 0.0
            if arr.size > 1:
                jumps = np.abs(np.diff(arr))
                score += float(np.sum(jumps > 0.55)) * 10.0
                score += max(0.0, float(jumps.max()) - 0.50) * 12.0
            if len(arr) > sr * 0.45:
                head_n = max(1, int(sr * 0.32))
                head = float(np.sqrt(np.mean(arr[:head_n] ** 2) + 1e-12))
                body = float(np.sqrt(np.mean(arr[head_n:] ** 2) + 1e-12))
                threshold = max(0.018, body * 0.22)
                if head < threshold:
                    score += 5.0 + (threshold - head) * 100.0
            return score
        # Generate up to three candidates and keep the cleanest one, so a single
        # glitchy sample can never make it into the final reading.
        best, best_score = None, None
        for _ in range(3):
            candidate, sr = once()
            score = quality(candidate, sr)
            if best_score is None or score < best_score:
                best, best_score = (candidate, sr), score
            if score <= 0.0:
                break
        if not np.isfinite(best_score):
            raise RuntimeError("\u6ca1\u6709\u751f\u6210\u6709\u6548\u8bed\u97f3\uff0c\u8bf7\u91cd\u8bd5\u5f53\u524d\u6bb5\u843d\u3002")
        arr, sr = best
        return self._polish_audio(arr, sr)

    def _polish_audio(self, arr, sr):
        arr = np.asarray(arr, dtype=np.float32)
        if arr.size < int(sr * 0.25):
            return arr, sr
        # Do not trim by loudness: an unvoiced onset is often much quieter than
        # the first vowel. A very short fade prevents clicks without removing PCM.
        arr = arr.copy()
        fade_in = min(arr.size // 2, int(sr * .0015))
        fade_out = min(arr.size // 2, int(sr * .008))
        if fade_in > 0:
            arr[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
        if fade_out > 0:
            arr[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)
        # Filter rumble and hiss before matching loud syllables across chunks.
        arr = _limit_bandwidth(arr, sr)
        arr = _reduce_noise_floor(arr, sr, threshold=10**(-31/20), ratio=2.5, floor_db=-16., balance=True)
        return arr, sr

    def synthesize(self, text, aid=None, out_path=None, speed=1.0):
        """Synthesize text into a WAV file (no playback). Returns (path, duration)."""
        plan = reading_plan(text)
        if not plan:
            raise ValueError('没有可朗读的文字。')
        aid = self.avatar if aid is None else aid
        tts = self._ensure_engine()
        ref = self._reference(aid)
        chunks = []
        for piece, pause in plan:
            arr, sr = self._generate(tts, piece, ref)
            chunks.extend((arr, np.zeros(_gap_samples(arr, sr, pause), dtype=np.float32)))
        arr = np.concatenate(chunks)
        out = Path(out_path) if out_path else self.tmp_dir / ('preview_%d.wav' % int(time.time() * 1000))
        out.parent.mkdir(parents=True, exist_ok=True)
        self._write_wav(arr, sr, out)
        return out, len(arr) / float(sr)

    def speak(self, text, aid=None):
        if aid is not None:
            self.avatar = aid
        plan = reading_plan(text)
        sentences = [piece for piece, _ in plan]
        if not sentences:
            return
        self._gen += 1
        gen = self._gen
        while True:
            try:
                self.queue.get_nowait()
            except queue.Empty:
                break
        self.queue.put({'gen': gen, 'sentences': sentences, 'pauses': [gap for _, gap in plan], 'aid': self.avatar})
        self._busy = True
        self.state.emit('loading', self.avatar)
        self._ensure_worker()

    def stop(self):
        self._gen += 1
        while True:
            try:
                self.queue.get_nowait()
            except queue.Empty:
                break
        was_busy = self._busy
        self._busy = False
        if was_busy:
            self.state.emit('idle', '')

    def close(self):
        self._closed = True
        self.stop()
        if isinstance(self.tts, GPU):
            self.tts.close()
        try:
            self.queue.put(None)
        except Exception:
            pass

    def _sound_start(self, path):
        try:
            import winsound
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return True
        except Exception:
            return False

    def _sound_stop(self):
        try:
            import winsound
            winsound.PlaySound(None, 0)
        except Exception:
            pass

    def _speak_job(self, job):
        gen = job['gen']
        aid = job['aid']
        if gen != self._gen:
            return
        tts = self._ensure_engine()
        ref = self._reference(aid)
        sentences = job['sentences']
        if not sentences:
            return
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        arr, sr = self._generate(tts, sentences[0], ref)
        for idx, sentence in enumerate(sentences):
            if gen != self._gen:
                return
            if idx == 0:
                self.state.emit('reading', aid)
            gap = _gap_samples(arr, sr, job['pauses'][idx]) if 'pauses' in job else 0
            duration = (len(arr) + gap) / float(sr)
            path = self.tmp_dir / ('tts_%d_%d_%d.wav' % (gen, idx, int(time.time() * 1000)))
            started = False
            try:
                self._write_wav(arr, sr, path)
                if gen != self._gen:
                    return
                started = self._sound_start(path)
                if not started:
                    raise RuntimeError("\u64ad\u653e\u5931\u8d25\uff0c\u5df2\u505c\u6b62\u6717\u8bfb\u3002\u8bf7\u68c0\u67e5\u58f0\u97f3\u8f93\u51fa\u3002")
                # Start counting after the device accepts the chunk, then leave
                # a short margin before the next asynchronous sound replaces it.
                end = time.monotonic() + max(0.05, duration + .04)
                # Generate the next chunk while the current one is playing to avoid gaps.
                nxt = None
                if idx + 1 < len(sentences):
                    nxt = self._generate(tts, sentences[idx + 1], ref)
                    if gen != self._gen:
                        self._sound_stop()
                        return
                while time.monotonic() < end:
                    if gen != self._gen:
                        self._sound_stop()
                        return
                    time.sleep(0.02)
            finally:
                try:
                    path.unlink()
                except OSError:
                    pass
            if gen != self._gen:
                return
            if nxt is None:
                break
            arr, sr = nxt
        if gen == self._gen:
            self._busy = False
            self.state.emit('idle', '')

    def _loop(self):
        while True:
            job = self.queue.get()
            if job is None:
                return
            if job['gen'] != self._gen:
                continue
            try:
                self._speak_job(job)
            except Exception as exc:
                if job['gen'] == self._gen:
                    self._busy = False
                    self.state.emit('idle', '')
                    self.notice.emit(str(exc) or '朗读失败，请检查声线设置。')
