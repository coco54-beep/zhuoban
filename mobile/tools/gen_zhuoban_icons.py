# -*- coding: utf-8 -*-
"""桌伴（Zhuoban）矢量图标生成器（仅标准库）。

生成：
  www/avatars/default/<frame>.svg        默认角色「桌伴」的 12 个 SVG 动作头像（WebView 直接显示）
  design/zhuoban-icon.svg                 App 图标（圆角方形 512）
  design/zhuoban-icon-round.svg           圆形图标（512）
  design/zhuoban-mascot.svg               自适应图标前景（108 视口，透明底）
  android/.../res/drawable/ic_launcher_background.xml   自适应图标背景（108dp）
  android/.../res/drawable/ic_launcher_foreground.xml   自适应图标前景（108dp 矢量）
  android/.../res/drawable/ic_stat_zhuoban.xml           通知栏小图标（24dp 白色剪影）
  android/.../res/mipmap-anydpi-v26/ic_launcher.xml
  android/.../res/mipmap-anydpi-v26/ic_launcher_round.xml

栅格化（PNG / WebP 回退图、splash）由 render_zhuoban_icons.py 负责。
设计：品牌绿圆底 + 奶油色「书芽」桌宠（头顶两片嫩芽，12 个表情动作）。
"""
import math
from pathlib import Path

MOBILE = Path(__file__).resolve().parent.parent
WWW_DEFAULT = MOBILE / "www" / "avatars" / "default"
DESIGN = MOBILE / "design"
RES = MOBILE / "android" / "app" / "src" / "main" / "res"

FRAMES = ["front", "read", "think", "talk", "wave", "tea", "happy", "care", "curious", "serious", "write", "nap"]

CREAM = "#FBF3E2"
EYE = "#223A32"
BLUSH = "#F2A38F"
NOSE = "#C97F63"
MOUTH = "#6B3328"
TONGUE = "#F39184"
LEAF_L = "#F6E3BE"
LEAF_R = "#B9E3CF"
MINT_LIGHT = "#E6F4EC"
BUBBLE = "#F6F1E7"

# 自适应图标前景：把 512 画布里的吉祥物缩放/平移到 108dp 画布中央（安全区 66dp 圆内）
FG_SCALE = 0.132
FG_TX = 54 - 256 * FG_SCALE
FG_TY = 54 - 246 * FG_SCALE
# 通知栏小图标：24dp 画布里的白色剪影
NT_SCALE = 0.0455
NT_TX = 12 - 256 * NT_SCALE
NT_TY = 12 - 243 * NT_SCALE


def f(v):
    v = float(v)
    if abs(v) < 0.005:
        return "0"
    return ("%.2f" % v).rstrip("0").rstrip(".")


def P(d, fill=None, opacity=1.0, stroke=None, sw=0.0, cap="round", join="round"):
    return {"t": "path", "d": d, "fill": fill, "opacity": float(opacity), "stroke": stroke,
            "sw": float(sw), "cap": cap, "join": join}


def ELL(cx, cy, rx, ry, fill=None, opacity=1.0, stroke=None, sw=0.0):
    return {"t": "ellipse", "cx": float(cx), "cy": float(cy), "rx": float(rx), "ry": float(ry),
            "fill": fill, "opacity": float(opacity), "stroke": stroke, "sw": float(sw)}


def CIRC(cx, cy, r, fill=None, opacity=1.0, stroke=None, sw=0.0):
    return ELL(cx, cy, r, r, fill, opacity, stroke, sw)


def RRECT(x, y, w, h, rx, ry=None, fill=None, opacity=1.0, stroke=None, sw=0.0):
    if ry is None:
        ry = rx
    rx = min(float(rx), w / 2.0)
    ry = min(float(ry), h / 2.0)
    if rx <= 0 and ry <= 0:
        d = "M %s %s H %s V %s H %s Z" % (f(x), f(y), f(x + w), f(y + h), f(x))
    else:
        d = ("M %s %s L %s %s Q %s %s %s %s L %s %s Q %s %s %s %s L %s %s Q %s %s %s %s L %s %s Q %s %s %s %s Z"
             % (f(x + rx), f(y), f(x + w - rx), f(y), f(x + w), f(y), f(x + w), f(y + ry),
                f(x + w), f(y + h - ry), f(x + w), f(y + h), f(x + w - rx), f(y + h),
                f(x + rx), f(y + h), f(x), f(y + h), f(x), f(y + h - ry),
                f(x), f(y + ry), f(x), f(y), f(x + rx), f(y)))
    return P(d, fill=fill, opacity=opacity, stroke=stroke, sw=sw)


def star(cx, cy, s, fill, opacity=1.0):
    k = s * 0.18
    d = ("M %s %s Q %s %s %s %s Q %s %s %s %s Q %s %s %s %s Q %s %s %s %s Z" % (
        f(cx), f(cy - s), f(cx + k), f(cy - k), f(cx + s), f(cy),
        f(cx + k), f(cy + k), f(cx), f(cy + s), f(cx - k), f(cy + k),
        f(cx - s), f(cy), f(cx - k), f(cy - k), f(cx), f(cy - s)))
    return P(d, fill=fill, opacity=opacity)


def heart(cx, cy, s, fill, opacity=1.0):
    d = ("M %s %s C %s %s %s %s %s %s C %s %s %s %s %s %s Z" % (
        f(cx), f(cy + 0.55 * s),
        f(cx - 0.95 * s), f(cy - 0.05 * s), f(cx - 0.55 * s), f(cy - 0.88 * s), f(cx), f(cy - 0.28 * s),
        f(cx + 0.55 * s), f(cy - 0.88 * s), f(cx + 0.95 * s), f(cy - 0.05 * s), f(cx), f(cy + 0.55 * s)))
    return P(d, fill=fill, opacity=opacity)


HEAD_D = ("M 256 116 C 358 116 430 184 430 290 C 430 394 356 448 256 448 "
          "C 156 448 82 394 82 290 C 82 184 154 116 256 116 Z")


def sprout():
    return [
        P("M 256 126 L 256 76", stroke=LEAF_L, sw=12),
        P("M 250 94 C 216 54 178 40 140 50 C 150 92 190 118 246 104 Z", fill=LEAF_L),
        P("M 238 96 C 212 82 184 66 158 58", stroke="#D9BE8F", sw=5, opacity=0.75),
        P("M 262 88 C 298 46 338 34 374 44 C 366 88 324 114 268 100 Z", fill=LEAF_R),
        P("M 274 90 C 302 76 330 62 356 52", stroke="#8FC7AD", sw=5, opacity=0.8),
    ]


def base_prims():
    p = sprout()
    p.append(P(HEAD_D, fill=CREAM))
    p.append(P("M 140 206 Q 166 164 210 150", stroke="#FFFFFF", sw=8, opacity=0.55))
    p.append(star(56, 192, 12, MINT_LIGHT, 0.9))
    p.append(star(472, 322, 9, MINT_LIGHT, 0.9))
    return p


def open_eyes(p, l=(194, 286), r=(318, 286), rr=(27, 33), look=(0, 0), hi=1.0):
    rx, ry = rr
    for cx, cy in (l, r):
        p.append(ELL(cx, cy, rx, ry, EYE))
        p.append(CIRC(cx - 9 + look[0], cy - 12 + look[1], 9 * hi, "#FFFFFF"))
        p.append(CIRC(cx + 9 + look[0], cy + 13 + look[1], 4 * hi, "#FFFFFF", opacity=0.85))


def happy_eyes(p, y=292):
    p.append(P("M 168 %s Q 194 %s 220 %s" % (f(y), f(y - 36), f(y)), stroke=EYE, sw=10))
    p.append(P("M 292 %s Q 318 %s 344 %s" % (f(y), f(y - 36), f(y)), stroke=EYE, sw=10))


def down_eyes(p, y=286):
    p.append(P("M 168 %s Q 194 %s 220 %s" % (f(y), f(y + 20), f(y)), stroke=EYE, sw=10))
    p.append(P("M 292 %s Q 318 %s 344 %s" % (f(y), f(y + 20), f(y)), stroke=EYE, sw=10))


def brows(p, left, right, sw=6.5):
    p.append(P(left, stroke=EYE, sw=sw))
    p.append(P(right, stroke=EYE, sw=sw))


def blush(p, opacity=0.65):
    p.append(ELL(138, 338, 28, 16, BLUSH, opacity=opacity))
    p.append(ELL(374, 338, 28, 16, BLUSH, opacity=opacity))


def nose(p):
    p.append(P("M 243 316 Q 256 309 269 316 Q 270 325 256 331 Q 242 325 243 316 Z", fill=NOSE))


def smile(p, d="M 226 342 Q 256 374 286 342"):
    p.append(P(d, stroke=EYE, sw=9))


def pencil(p, x0=322.0, y0=454.0, length=128.0):
    dx, dy = math.cos(math.radians(-45)), math.sin(math.radians(-45))
    nx, ny = -dy, dx

    def pt(t, w):
        return (x0 + dx * t + nx * w, y0 + dy * t + ny * w)

    def poly(points, fill, stroke=None, sw=0.0, opacity=1.0):
        d = "M " + " L ".join("%s %s" % (f(x), f(y)) for x, y in points) + " Z"
        p.append(P(d, fill=fill, stroke=stroke, sw=sw, opacity=opacity))

    tip = (x0, y0)
    # 木头笔尖 + 铅笔芯
    poly([tip, pt(30, 12), pt(30, -12)], "#EBC9A0")
    poly([tip, pt(11, 4.6), pt(11, -4.6)], "#3B3733")
    # 笔杆
    poly([pt(28, 12), pt(length - 3, 12), pt(length - 3, -12), pt(28, -12)], "#F2B84B", stroke="#C68B2A", sw=2.5)
    # 金属箍 + 橡皮
    poly([pt(length - 4, 13.2), pt(length + 3, 13.2), pt(length + 3, -13.2), pt(length - 4, -13.2)], "#CFD6D3")
    poly([pt(length + 2, 12.5), pt(length + 18, 12.5), pt(length + 18, -12.5), pt(length + 2, -12.5)], "#F28B82")
    ex, ey = pt(length + 18, 0)
    p.append(CIRC(ex, ey, 12.5, "#F28B82"))
    # 握着铅笔的小爪子
    px, py = pt(80, 0)
    p.append(ELL(px, py, 27, 26, CREAM, stroke="#E2D0B0", sw=4))
    p.append(ELL(px, py + 4, 12, 9, BLUSH, opacity=0.85))
    p.append(CIRC(px - 12, py - 11, 4.8, BLUSH, opacity=0.85))
    p.append(CIRC(px, py - 15, 4.8, BLUSH, opacity=0.85))
    p.append(CIRC(px + 12, py - 11, 4.8, BLUSH, opacity=0.85))


def build_frame(name):
    p = base_prims()
    if name == "front":
        open_eyes(p); blush(p); nose(p); smile(p)
    elif name == "happy":
        happy_eyes(p); blush(p); nose(p)
        p.append(P("M 222 338 Q 256 404 290 338 Q 256 358 222 338 Z", fill=MOUTH))
        p.append(ELL(256, 362, 13, 6.5, TONGUE))
        p.append(star(398, 148, 13, BUBBLE, 0.95))
    elif name == "talk":
        open_eyes(p)
        brows(p, "M 164 240 Q 190 231 220 240", "M 292 240 Q 322 231 348 240", sw=6)
        blush(p); nose(p)
        p.append(ELL(256, 350, 17, 15, MOUTH))
        p.append(ELL(256, 356, 10, 6, TONGUE))
    elif name == "read":
        down_eyes(p); blush(p); nose(p)
        p.append(P("M 152 390 Q 204 374 256 394 Q 308 374 360 390 L 360 452 Q 308 436 256 456 Q 204 436 152 452 Z", fill="#7B5638"))
        p.append(P("M 160 386 Q 206 372 256 392 L 256 444 Q 206 426 160 440 Z", fill="#FFFDF6"))
        p.append(P("M 256 392 Q 306 372 352 386 L 352 440 Q 306 426 256 444 Z", fill="#FFFDF6"))
        p.append(P("M 256 393 L 256 443", stroke="#D9CBB2", sw=4))
        for d in ["M 174 398 Q 200 390 238 402", "M 174 412 Q 200 404 238 416", "M 174 426 Q 200 418 238 430",
                  "M 274 402 Q 312 390 338 398", "M 274 416 Q 312 404 338 412", "M 274 430 Q 312 418 338 426"]:
            p.append(P(d, stroke="#C9BBA3", sw=4, opacity=0.9))
    elif name == "think":
        open_eyes(p, l=(196, 284), r=(320, 284), look=(7, -6))
        brows(p, "M 166 236 Q 192 226 222 236", "M 294 222 Q 320 210 348 222", sw=6)
        blush(p); nose(p)
        p.append(ELL(262, 350, 9, 11, MOUTH))
        p.append(ELL(404, 168, 8, 8, BUBBLE))
        p.append(ELL(419, 140, 11, 11, BUBBLE))
        p.append(ELL(430, 104, 14.5, 14.5, BUBBLE))
    elif name == "wave":
        open_eyes(p); blush(p); nose(p); smile(p)
        p.append(ELL(404, 396, 32, 39, CREAM, stroke="#E2D0B0", sw=4))
        p.append(ELL(404, 404, 17, 13, BLUSH, opacity=0.85))
        p.append(CIRC(385, 381, 7.5, BLUSH, opacity=0.85))
        p.append(CIRC(404, 373, 7.5, BLUSH, opacity=0.85))
        p.append(CIRC(423, 381, 7.5, BLUSH, opacity=0.85))
        p.append(P("M 436 370 Q 444 386 436 402", stroke=MINT_LIGHT, sw=6, opacity=0.95))
        p.append(P("M 444 356 Q 454 386 444 414", stroke=MINT_LIGHT, sw=6, opacity=0.95))
    elif name == "tea":
        happy_eyes(p); blush(p)
        p.append(P("M 230 374 C 220 362 240 354 232 340", stroke="#8FA99B", sw=6, opacity=0.85))
        p.append(P("M 280 374 C 270 362 290 354 282 340", stroke="#8FA99B", sw=6, opacity=0.85))
        p.append(P("M 308 408 C 342 404 346 446 308 448", stroke="#E7CFA4", sw=12))
        p.append(RRECT(200, 384, 112, 78, 22, fill="#F1D9AF", stroke="#D9BC8E", sw=3))
        p.append(ELL(256, 392, 42, 8, "#B9794B"))
        p.append(RRECT(202, 416, 108, 14, 0, fill="#3F8A74", opacity=0.92))
    elif name == "care":
        open_eyes(p, hi=1.1); blush(p); nose(p); smile(p)
        p.append(heart(390, 178, 33, "#F58E86"))
        p.append(ELL(380, 165, 6, 4.5, "#FFFFFF", opacity=0.55))
    elif name == "curious":
        open_eyes(p, rr=(30, 35), hi=1.15)
        brows(p, "M 164 234 Q 190 220 220 232", "M 292 232 Q 322 218 346 232", sw=6.5)
        blush(p); nose(p)
        p.append(ELL(256, 352, 10, 12, MOUTH))
        p.append(P("M 382 136 Q 382 108 409 108 Q 436 108 436 134 Q 436 152 414 160 L 414 174", stroke=BUBBLE, sw=13))
        p.append(CIRC(414, 199, 8, BUBBLE))
    elif name == "serious":
        open_eyes(p, l=(194, 290), r=(318, 290), rr=(27, 30), hi=0.85)
        brows(p, "M 164 236 L 220 252", "M 348 236 L 292 252", sw=9)
        blush(p, opacity=0.5); nose(p)
        p.append(P("M 232 350 Q 256 342 280 350", stroke=EYE, sw=9))
    elif name == "write":
        open_eyes(p, l=(194, 288), r=(318, 288), rr=(26, 30), look=(0, 4), hi=0.95)
        brows(p, "M 170 240 L 216 248", "M 342 240 L 296 248", sw=7)
        blush(p); nose(p)
        p.append(P("M 236 344 Q 256 362 276 344", stroke=EYE, sw=9))
        pencil(p)
    elif name == "nap":
        down_eyes(p, y=288); blush(p); nose(p)
        p.append(ELL(256, 350, 8, 10, MOUTH))
        p.append(P("M 358 154 L 382 154 L 358 178 L 382 178", stroke=BUBBLE, sw=6))
        p.append(P("M 392 102 L 428 102 L 392 134 L 428 134", stroke=BUBBLE, sw=7))
    else:
        raise ValueError("unknown frame: %s" % name)
    return p


def f4(v):
    return ("%.4f" % float(v)).rstrip("0").rstrip(".")


def svg_prim(p):
    if p["t"] == "ellipse":
        s = '<ellipse cx="%s" cy="%s" rx="%s" ry="%s" fill="%s"' % (
            f(p["cx"]), f(p["cy"]), f(p["rx"]), f(p["ry"]), p["fill"] or "none")
        if p["fill"] and p["opacity"] < 0.999:
            s += ' fill-opacity="%s"' % f(p["opacity"])
        if p["stroke"]:
            s += ' stroke="%s" stroke-width="%s"' % (p["stroke"], f(p["sw"]))
            if p["opacity"] < 0.999:
                s += ' stroke-opacity="%s"' % f(p["opacity"])
        return s + "/>"
    s = '<path d="%s" fill="%s"' % (p["d"], p["fill"] or "none")
    if p["fill"] and p["opacity"] < 0.999:
        s += ' fill-opacity="%s"' % f(p["opacity"])
    if p["stroke"]:
        s += ' stroke="%s" stroke-width="%s" stroke-linecap="%s" stroke-linejoin="%s"' % (
            p["stroke"], f(p["sw"]), p["cap"], p["join"])
        if p["opacity"] < 0.999:
            s += ' stroke-opacity="%s"' % f(p["opacity"])
    return s + "/>"


SVG_DEFS = (
    '  <defs>\n'
    '    <linearGradient id="zbBg" x1="0" y1="0" x2="1" y2="1">\n'
    '      <stop offset="0" stop-color="#3F8A74"/>\n'
    '      <stop offset="1" stop-color="#28604F"/>\n'
    '    </linearGradient>\n'
    '    <radialGradient id="zbGlow" cx="0.28" cy="0.2" r="0.9">\n'
    '      <stop offset="0" stop-color="#FFFFFF" stop-opacity="0.16"/>\n'
    '      <stop offset="1" stop-color="#FFFFFF" stop-opacity="0"/>\n'
    '    </radialGradient>\n'
    '  </defs>\n'
)


def avatar_svg(name):
    body = "\n".join("  " + svg_prim(p) for p in build_frame(name))
    bg = ('  <circle cx="256" cy="256" r="256" fill="url(#zbBg)"/>\n'
          '  <circle cx="256" cy="256" r="256" fill="url(#zbGlow)"/>\n'
          '  <circle cx="256" cy="256" r="250.5" fill="none" stroke="#FFFFFF" stroke-opacity="0.16" stroke-width="5"/>\n')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512" role="img" aria-label="Zhuoban avatar %s">\n'
            '%s%s%s\n</svg>\n' % (name, SVG_DEFS, bg, body))


def icon_svg():
    body = "\n".join("  " + svg_prim(p) for p in build_frame("front"))
    bg = ('  <rect x="0" y="0" width="512" height="512" rx="116" fill="url(#zbBg)"/>\n'
          '  <rect x="0" y="0" width="512" height="512" rx="116" fill="url(#zbGlow)"/>\n'
          '  <rect x="10" y="10" width="492" height="492" rx="108" fill="none" stroke="#FFFFFF" stroke-opacity="0.12" stroke-width="5"/>\n')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512" role="img" aria-label="Zhuoban app icon">\n'
            '%s%s%s\n</svg>\n' % (SVG_DEFS, bg, body))


def mascot_svg():
    body = "\n".join("    " + svg_prim(p) for p in build_frame("front"))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 108 108" width="108" height="108" role="img" aria-label="Zhuoban mascot">\n'
            '  <g transform="translate(%s %s) scale(%s)">\n%s\n  </g>\n</svg>\n'
            % (f4(FG_TX), f4(FG_TY), f4(FG_SCALE), body))


def vec_circle_d(cx, cy, r):
    return "M %s,%s a %s,%s 0 1 0 %s,0 a %s,%s 0 1 0 -%s,0 z" % (
        f(cx - r), f(cy), f(r), f(r), f(2 * r), f(r), f(r), f(2 * r))


def vec_d(p):
    if p["t"] == "ellipse":
        return vec_circle_d(p["cx"], p["cy"], p["rx"]) if abs(p["rx"] - p["ry"]) < 1e-6 else (
            "M %s,%s a %s,%s 0 1 0 %s,0 a %s,%s 0 1 0 -%s,0 z" % (
                f(p["cx"] - p["rx"]), f(p["cy"]), f(p["rx"]), f(p["ry"]),
                f(2 * p["rx"]), f(p["rx"]), f(p["ry"]), f(2 * p["rx"])))
    return p["d"]


def vec_path(p, ind="        "):
    parts = ['android:pathData="%s"' % vec_d(p), 'android:fillColor="%s"' % (p["fill"] or "#00000000")]
    if p["fill"] and p["opacity"] < 0.999:
        parts.append('android:fillAlpha="%s"' % f(p["opacity"]))
    if p["stroke"]:
        parts.append('android:strokeColor="%s"' % p["stroke"])
        parts.append('android:strokeWidth="%s"' % f(p["sw"]))
        parts.append('android:strokeLineCap="round"')
        parts.append('android:strokeLineJoin="round"')
        if p["opacity"] < 0.999:
            parts.append('android:strokeAlpha="%s"' % f(p["opacity"]))
    return ind + "<path " + " ".join(parts) + " />"


def vector_doc(width, height, vw, vh, body):
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
            '    android:width="%sdp"\n    android:height="%sdp"\n'
            '    android:viewportWidth="%s"\n    android:viewportHeight="%s">\n%s\n</vector>\n'
            % (f(width), f(height), f(vw), f(vh), body))


def launcher_foreground_xml():
    paths = "\n".join(vec_path(p) for p in build_frame("front"))
    body = ('    <group\n'
            '        android:scaleX="%s"\n        android:scaleY="%s"\n'
            '        android:translateX="%s"\n        android:translateY="%s">\n%s\n    </group>'
            % (f4(FG_SCALE), f4(FG_SCALE), f4(FG_TX), f4(FG_TY), paths))
    return vector_doc(108, 108, 108, 108, body)


def launcher_background_xml():
    body = ('    <path android:fillColor="#2F6F5E" android:pathData="M0,0h108v108h-108z" />\n'
            '    <path android:fillColor="#FFFFFF" android:fillAlpha="0.07" android:pathData="%s" />\n'
            '    <path android:fillColor="#000000" android:fillAlpha="0.10" android:pathData="%s" />'
            % (vec_circle_d(24, 20, 66), vec_circle_d(94, 100, 72)))
    return vector_doc(108, 108, 108, 108, body)


def notification_icon_xml():
    white = "#FFFFFF"
    prims = [
        P("M 256 126 L 256 76", stroke=white, sw=12),
        P("M 250 94 C 216 54 178 40 140 50 C 150 92 190 118 246 104 Z", fill=white),
        P("M 262 88 C 298 46 338 34 374 44 C 366 88 324 114 268 100 Z", fill=white),
        P(HEAD_D, fill=white),
    ]
    paths = "\n".join(vec_path(p) for p in prims)
    body = ('    <group\n'
            '        android:scaleX="%s"\n        android:scaleY="%s"\n'
            '        android:translateX="%s"\n        android:translateY="%s">\n%s\n    </group>'
            % (f4(NT_SCALE), f4(NT_SCALE), f4(NT_TX), f4(NT_TY), paths))
    return vector_doc(24, 24, 24, 24, body)


ADAPTIVE_XML = ('<?xml version="1.0" encoding="utf-8"?>\n'
                '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
                '    <background android:drawable="@drawable/ic_launcher_background" />\n'
                '    <foreground android:drawable="@drawable/ic_launcher_foreground" />\n'
                '</adaptive-icon>\n')


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    print("  wrote %-72s %6d B" % (str(path.relative_to(MOBILE)), len(text.encode("utf-8"))))


def main():
    print("[avatar svg] ->", WWW_DEFAULT)
    for name in FRAMES:
        write_text(WWW_DEFAULT / (name + ".svg"), avatar_svg(name))
    print("[design svg] ->", DESIGN)
    write_text(DESIGN / "zhuoban-icon.svg", icon_svg())
    write_text(DESIGN / "zhuoban-icon-round.svg", avatar_svg("front"))
    write_text(DESIGN / "zhuoban-mascot.svg", mascot_svg())
    print("[android vector] ->", RES)
    write_text(RES / "drawable" / "ic_launcher_background.xml", launcher_background_xml())
    write_text(RES / "drawable" / "ic_launcher_foreground.xml", launcher_foreground_xml())
    write_text(RES / "drawable" / "ic_stat_zhuoban.xml", notification_icon_xml())
    write_text(RES / "mipmap-anydpi-v26" / "ic_launcher.xml", ADAPTIVE_XML)
    write_text(RES / "mipmap-anydpi-v26" / "ic_launcher_round.xml", ADAPTIVE_XML)
    print("done.")


if __name__ == "__main__":
    main()
