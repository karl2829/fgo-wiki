#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归：旧池 banner 补全脚本不再依赖 Hermes 缓存。"""
import os
import sys
import unittest

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("FGO_WIKI", WIKI)
if WIKI not in sys.path:
    sys.path.insert(0, WIKI)

from scripts import enrich_gacha_md as eg  # noqa: E402


class TestParsePageImages(unittest.TestCase):
    def test_markdown_cache(self):
        text = (
            "[![卡池](https://media.fgo.wiki/thumb/a/b/x.png/350px-x.png)]"
            "(https://fgo.wiki/w/%E6%96%B0%E5%B9%B42027%E6%8E%A8%E8%8D%90%E5%8F%AC%E5%94%A4)\n"
        )
        got = eg.parse_page_images(text)
        self.assertEqual(got.get("新年2027推荐召唤"),
                         "https://media.fgo.wiki/thumb/a/b/x.png/350px-x.png")

    def test_html_page(self):
        text = (
            '<a href="/w/%E7%AC%AC2%E9%83%A8%E9%80%9A%E5%85%B3%E5%BA%94%E6%8F%B4%E7%A6%8F%E8%A2%8B%E5%8F%AC%E5%94%A4_%E7%AC%AC2%E5%BC%B9" '
            'title="x"><img src="https://media.fgo.wiki/thumb/2/2d/a.png/350px-a.png"></a>'
        )
        got = eg.parse_page_images(text)
        self.assertEqual(got.get("第2部通关应援福袋召唤_第2弹"),
                         "https://media.fgo.wiki/thumb/2/2d/a.png/350px-a.png")


if __name__ == "__main__":
    unittest.main()
