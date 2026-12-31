#!/usr/bin/env python3
"""enrich_gacha_md.py — 从 Mooncell 卡池一览补全卡池横幅（banner）到 gacha_raw.json。

只更新 raw 的 banner 字段，**不生成 MD**（MD 由 gen_gacha_md.py 统一生成）。
默认直接抓取 Mooncell 卡池一览页；也可用 ``--cache`` 或环境变量
``FGO_WIKI_GACHA_CACHE`` 指定离线缓存（markdown 或 HTML 均可）。
用法: python3 scripts/enrich_gacha_md.py [--cache 文件]
"""
import argparse
import html as _html
import json
import os
import re
import sys
import urllib.request
from urllib.parse import unquote

WIKI = os.path.expanduser(os.environ.get("FGO_WIKI", "~/fgo-wiki"))
RAW_GACHA = os.path.join(WIKI, "raw/gacha/gacha_raw.json")
MOONCELL_MAIN = "https://fgo.wiki/w/%E5%8D%A1%E6%B1%A0%E4%B8%80%E8%A7%88"


def parse_page_images(text: str) -> dict[str, str]:
    """从 Mooncell 页面（markdown 缓存或 HTML）提取 池页面路径 → banner 图 URL。"""
    page_images: dict[str, str] = {}
    text = str(text or "")
    # Hermes/旧缓存常见的 markdown 图片链接格式
    for img_url, page_path in re.findall(
            r'\[!\[[^\]]*\]\(([^)]+)\)\]\(https://fgo\.wiki/w/([^)]+)\)', text):
        page_images[unquote(_html.unescape(page_path))] = img_url
    # 直接抓取的 HTML：<a href="/w/<池页面>"><img src="..."></a>
    for href, img in re.findall(
            r'<a\b[^>]*href="([^"]*?/w/[^"]+)"[^>]*>'
            r'(?:(?!</a>).)*?<img\b[^>]*src="([^"]+)"',
            text, re.S | re.I):
        href = _html.unescape(href)
        img = _html.unescape(img)
        if "/w/" not in href:
            continue
        page = unquote(href.split("/w/", 1)[1].split("#", 1)[0])
        if page:
            page_images[page] = img
    return page_images


def fetch_page(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "fgo-wiki/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", errors="ignore")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="从 Mooncell 卡池一览补全 gacha_raw 横幅")
    ap.add_argument("--cache", default=os.environ.get("FGO_WIKI_GACHA_CACHE", ""),
                    help="离线缓存页面（markdown/HTML）；不指定则抓取 Mooncell")
    args = ap.parse_args(argv)

    raw_gacha = json.load(open(RAW_GACHA, encoding="utf-8"))
    if args.cache:
        cache = os.path.expanduser(args.cache)
        if not os.path.exists(cache):
            print(f"⚠ 缓存页面不存在: {cache}")
            return 1
        page = open(cache, encoding="utf-8").read()
    else:
        try:
            page = fetch_page(MOONCELL_MAIN)
        except Exception as e:
            print(f"⚠ 抓取 Mooncell 卡池一览失败: {e}")
            print("   可先手动下载页面，再用 --cache 或 FGO_WIKI_GACHA_CACHE 指定")
            return 1

    page_images = parse_page_images(page)
    if not page_images:
        print("⚠ 页面中没有找到可用的卡池横幅链接")
        return 1

    hits = 0
    for gid, g in raw_gacha["gachas"].items():
        if g.get("banner") and "cdn.jsdelivr.net" in g["banner"]:
            continue
        name = g.get("name", "")
        banner = ""
        for page_path, img in page_images.items():
            for kw in name.split()[:5]:
                if len(kw) >= 3 and kw in page_path:
                    banner = re.sub(r'/thumb(.*?)/\d+px-', r'\1/', img)
                    if not banner.startswith("http"):
                        banner = "https://media.fgo.wiki" + banner
                    banner = re.sub(
                        r'(https?://media\.fgo\.wiki/[^/]+/[^/]+/[^?]+)/[^?]+(\?[^)]+)?',
                        r'\1', banner)
                    break
            if banner:
                break
        if banner:
            g["banner"] = banner
            hits += 1

    json.dump(raw_gacha, open(RAW_GACHA, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(f"✅ 补全 banner {hits} 个（共 {len(raw_gacha['gachas'])} 卡池）")
    print("提示: 新 banner 需手动上传 CDN（karl2829/fgo-images）后更新 gacha_raw 的 banner 字段")
    return 0


if __name__ == "__main__":
    sys.exit(main())
