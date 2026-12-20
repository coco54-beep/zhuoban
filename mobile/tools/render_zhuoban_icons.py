# -*- coding: utf-8 -*-
"""把 gen_zhuoban_icons.py 生成的 SVG 栅格化为 App 需要的位图（只在本地生成，仓库不提交这些图片）。

- www/avatars/default/*.svg                      -> assets/public/avatars/default/<frame>.webp (448, 悬浮桌宠/原生用)
- www/avatars/default/*.svg                      -> 同步 SVG 到 assets/public/avatars/default/ (WebView 用)
- design/zhuoban-icon.svg                        -> mipmap-*dpi/ic_launcher.png + splash*.png
- design/zhuoban-icon-round.svg                  -> mipmap-*dpi/ic_launcher_round.png
- design/zhuoban-mascot.svg                      -> mipmap-*dpi/ic_launcher_foreground.png
自适应图标（API 26+）用 res/drawable 下的矢量 XML，上面的 PNG 只作旧系统回退和 splash。

依赖：pip install playwright pillow && playwright install chromium
用法：python mobile/tools/render_zhuoban_icons.py
"""
import io
import os
import shutil
import sys
from pathlib import Path

MOBILE = Path(__file__).resolve().parent.parent
WWW = MOBILE / "www"
WWW_DEFAULT = WWW / "avatars" / "default"
DESIGN = MOBILE / "design"
ASSETS_PUBLIC = MOBILE / "android" / "app" / "src" / "main" / "assets" / "public"
ASSETS_DEFAULT = ASSETS_PUBLIC / "avatars" / "default"
RES = MOBILE / "android" / "app" / "src" / "main" / "res"

FRAMES = ["front", "read", "think", "talk", "wave", "tea", "happy", "care", "curious", "serious", "write", "nap"]
DENSITIES = [("mdpi", 48, 108), ("hdpi", 72, 162), ("xhdpi", 96, 216), ("xxhdpi", 144, 324), ("xxxhdpi", 192, 432)]
SPLASH = {
    "drawable/splash.png": (480, 320),
    "drawable-land-mdpi/splash.png": (480, 320),
    "drawable-land-hdpi/splash.png": (800, 480),
    "drawable-land-xhdpi/splash.png": (1280, 720),
    "drawable-land-xxhdpi/splash.png": (1600, 960),
    "drawable-land-xxxhdpi/splash.png": (1920, 1280),
    "drawable-port-mdpi/splash.png": (320, 480),
    "drawable-port-hdpi/splash.png": (480, 800),
    "drawable-port-xhdpi/splash.png": (720, 1280),
    "drawable-port-xxhdpi/splash.png": (960, 1600),
    "drawable-port-xxxhdpi/splash.png": (1280, 1920),
}
AVATAR_PX = 448
SPLASH_BG = "#F6F1E7"
SPLASH_ICON_RATIO = 426.0 / 1280.0


def read_svg(path):
    return path.read_text(encoding="utf-8")


def resize_markup(svg, size):
    old = 'width="512" height="512"' if 'width="512" height="512"' in svg else 'width="108" height="108"'
    assert old in svg, "unexpected svg root"
    return svg.replace(old, 'width="%d" height="%d" style="display:block"' % (size, size), 1)


def shot_svg(page, svg, size, transparent=True):
    from PIL import Image
    page.set_viewport_size({"width": size, "height": size})
    bg = "transparent" if transparent else SPLASH_BG
    page.set_content("<html><body style='margin:0;background:%s'>%s</body></html>" % (bg, resize_markup(svg, size)))
    data = page.screenshot(omit_background=transparent, type="png")
    return Image.open(io.BytesIO(data)).convert("RGBA")


def shot_splash(page, icon_svg, w, h):
    from PIL import Image
    size = int(round(min(w, h) * SPLASH_ICON_RATIO))
    page.set_viewport_size({"width": w, "height": h})
    html = ("<html><body style='margin:0;width:%dpx;height:%dpx;overflow:hidden;background:%s;"
            "display:flex;align-items:center;justify-content:center'>%s</body></html>"
            % (w, h, SPLASH_BG, resize_markup(icon_svg, size)))
    page.set_content(html)
    data = page.screenshot(omit_background=False, type="png")
    return Image.open(io.BytesIO(data)).convert("RGB")


def main():
    from playwright.sync_api import sync_playwright
    from PIL import Image, features
    assert features.check("webp"), "Pillow 缺少 WebP 支持"

    ASSETS_DEFAULT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(device_scale_factor=1)

        # 1) 默认角色 12 帧：assets 里放 WebP（原生悬浮桌宠/兼容回退用），SVG 同步给 WebView
        print("[1/4] avatar frames ->", ASSETS_DEFAULT)
        for name in FRAMES:
            src = WWW_DEFAULT / (name + ".svg")
            svg = read_svg(src)
            im = shot_svg(page, svg, AVATAR_PX, transparent=True)
            out = ASSETS_DEFAULT / (name + ".webp")
            im.save(out, "WEBP", quality=92, method=6)
            shutil.copy2(src, ASSETS_DEFAULT / (name + ".svg"))
            print("  %-14s webp %6d B  svg %5d B" % (name + ".webp", out.stat().st_size, src.stat().st_size))
        meta = WWW_DEFAULT / "meta.json"
        if meta.is_file():
            shutil.copy2(meta, ASSETS_DEFAULT / "meta.json")

        # 2) 传统启动图标（mipmap-*dpi 回退）与自适应前景（108dp）
        print("[2/4] mipmap pngs ->", RES)
        icon_svg = read_svg(DESIGN / "zhuoban-icon.svg")
        round_svg = read_svg(DESIGN / "zhuoban-icon-round.svg")
        mascot_svg = read_svg(DESIGN / "zhuoban-mascot.svg")
        for dens, px, fg_px in DENSITIES:
            d = RES / ("mipmap-" + dens)
            d.mkdir(parents=True, exist_ok=True)
            shot_svg(page, icon_svg, px).save(d / "ic_launcher.png", "PNG")
            shot_svg(page, round_svg, px).save(d / "ic_launcher_round.png", "PNG")
            shot_svg(page, mascot_svg, fg_px).save(d / "ic_launcher_foreground.png", "PNG")
            print("  %-8s launcher=%d round=%d foreground=%d" % (dens, px, px, fg_px))

        # 3) Splash 启动页（奶油底 + 居中图标）
        print("[3/4] splash pngs ->", RES)
        for rel, (w, h) in SPLASH.items():
            out = RES / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shot_splash(page, icon_svg, w, h).save(out, "PNG", optimize=True)
            print("  %-38s %dx%d  %d B" % (rel, w, h, out.stat().st_size))

        browser.close()
    print("done.")


if __name__ == "__main__":
    # Windows 控制台编码兼容
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
