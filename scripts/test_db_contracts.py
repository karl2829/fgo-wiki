#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_db_contracts：语音 / 羁绊加成 / 羁绊礼装反查 / 旧 events_gacha 契约回归。"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WIKI not in sys.path:
    sys.path.insert(0, WIKI)

from scripts import gen_db_contracts as gc  # noqa: E402


def _write(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


class TestVoice(unittest.TestCase):
    def test_cn_priority_and_markup_clean(self):
        with tempfile.TemporaryDirectory() as td:
            w = Path(td)
            _write(w / "raw/servants/CN/1.json", json.dumps({
                "profile": {"voices": [{"voiceLines": [
                    {"condType": "svtGet", "text": ["[ruby=x]你好[/ruby][r]御主"]}]}]}
            }, ensure_ascii=False))
            _write(w / "raw/servants/JP/1.json", json.dumps({
                "profile": {"voices": [{"voiceLines": [
                    {"condType": "svtGet", "text": ["JP"]}]}]}
            }, ensure_ascii=False))
            _write(w / "raw/servants/JP/2.json", json.dumps({
                "profile": {"voices": [{"voiceLines": [
                    {"condType": "svtGet", "text": ["こんにちは"]}]}]}
            }, ensure_ascii=False))
            out = gc.build_voices(w)
            self.assertEqual(out["items"], {"1": "你好\n御主", "2": "こんにちは"})
            self.assertEqual(out["count"], 2)


class TestBondContracts(unittest.TestCase):
    def test_bondce_and_bonus_parse(self):
        with tempfile.TemporaryDirectory() as td:
            w = Path(td)
            _write(w / "entities/bond-ce/index.md",
                   "| No.2020 | [迦勒底之晨](x.md) | 〔秩序〕 | 4% | 20% | 1 | 国服 |\n")
            _write(w / "entities/bond-ce/从者适配反查.md",
                   "| 测试(#1) | 盾兵 | ★★★★ | 〔秩序〕 +20%（No.2020） |\n")
            bc = gc.build_bondce(w)
            rows = bc["items"]["1"]
            self.assertEqual(rows[0]["no"], "No.2020")
            self.assertEqual(rows[0]["short"], "秩序")
            self.assertEqual(rows[0]["bonus"], "+20%")

            _write(w / "entities/bond-ce/羁绊礼装：No.2020 迦勒底之晨.md", """# 羁绊礼装：No.2020 迦勒底之晨

> **图鉴编号**: 2020 | **星级**: ★★★★ | **服务器**: 国服

## 未满破效果
- **加成对象条件**: 〔秩序〕
- **加成倍率**: 4%

## 最大解放效果
- **加成对象条件**: 〔秩序〕
- **加成倍率**: 20%

## 达标从者
### 盾兵（1）
- ★★★★ 玛修·基列莱特(#1)
""")
            bb = gc.build_bond_bonus(w)
            ce = next(x for x in bb["items"] if x["ce_no"] == "2020")
            self.assertEqual((ce["base"], ce["mx"], ce["server"]), ("4%", "20%", "国服"))
            self.assertEqual(ce["svts"], [{"cno": 1, "name": "玛修·基列莱特",
                                           "cls": "盾兵", "rarity": 4, "jp": 0}])
            self.assertEqual(bb["counts"]["svts"], 1)


class TestEventsGacha(unittest.TestCase):
    def test_raw_enrich_and_contract_shape(self):
        with tempfile.TemporaryDirectory() as td:
            w = Path(td)
            _write(w / "data/servant_cno.json", json.dumps({
                "schema_version": 1, "items": {"100100": 2}}))
            _write(w / "data/servant_cards.json", json.dumps({
                "schema_version": 1, "items": {"100100": {
                    "regions": {"CN": {"name": "阿尔托莉雅"}}}}}))
            _write(w / "entities/events/123.md", """# 123

- **ID**: 123
- **类型**: eventQuest
- **国服实装**: ✅

## 档期
| 项目 | 国服 | 日服 |
|---|---|---|
| 开始时间 | 2026-12-01 | 2025-12-01 |
| 结束时间 | 2026-12-10 | 2025-12-10 |
""")
            _write(w / "entities/gacha/77.md", """# 测试卡池

> **ID**: 77 | **类型**: 推荐召唤 | **状态**: 未来 | **国服实装**: ✅

## 时间
| 开始 | 结束 |
|---|---|
| 2026-12-01 | 2026-12-10 |
""")
            _write(w / "raw/gacha/gacha_raw.json", json.dumps({
                "gachas": {"77": {"servant_ids": [2], "banner": "https://x/b.png"}}}))
            _write(w / "raw/events/CN/123.json", json.dumps({
                "id": 123, "name": "测试活动正式名", "banner": "https://x/e.png"}))
            eg = gc.build_events_gacha(w)
            ev = next(x for x in eg["events"] if x["region"] == "CN")
            self.assertEqual(ev["name"], "测试活动正式名")
            self.assertEqual(ev["banner"], "https://x/e.png")
            self.assertEqual(ev["start_time"], "2026-12-01")
            ga = next(x for x in eg["gacha"] if x["id"] == "77")
            self.assertEqual(ga["up_ids"], "100100")
            self.assertEqual(ga["up_servants"], "阿尔托莉雅")
            self.assertEqual(ga["banner"], "https://x/b.png")
            self.assertEqual(eg["counts"], {"events": 1, "gacha": 1})


class TestBaseAndMystic(unittest.TestCase):
    def test_servants_base_alias_filter(self):
        with tempfile.TemporaryDirectory() as td:
            w = Path(td)
            _write(w / "data/servant_cards.json", json.dumps({
                "schema_version": 1,
                "items": {"1": {"regions": {"CN": {"name": "测试从者"}}}}}))
            _write(w / "data/alias_map.json", json.dumps({
                "1": [{"id": "1"}], "小名": [{"id": "1"}]}, ensure_ascii=False))
            _write(w / "entities/servants/1.md", """# 测试从者｜テスト

> **图鉴编号**: 1 | **职阶**: saber | **星级**: ★★★★
> **国服实装**: ✅ 已实装（2019-05-06）
> **日服实装**: 约 2018-04-04
> **最近更新**: 2026-12-30

## 基础

- 属性 / 阵营 / 性别：秩序 / 地 / 女性
- 编队消耗 / 卡池：7 / 圣晶石常驻
- 别名：小名
- 特性：地、善

## 数值

| 属性 | 值 |
|---|---|
| 基础攻击力 | 100 |
| 满级攻击力(Lv.80) | 200 |
| 基础 HP | 300 |
| 满级 HP(Lv.80) | 400 |
| 出星率 | 10% |
| 被即死率 | 20% |
""")
            out = gc.build_servants_base(w)
            s = out["items"]["1"]
            self.assertEqual(s["name_cn"], "测试从者")
            self.assertEqual(s["name_jp"], "テスト")
            self.assertEqual(s["servant_class"], "saber")
            self.assertEqual(s["rarity"], 4)
            self.assertEqual(s["cost"], 7)
            self.assertEqual(s["aliases"], ["小名"])  # 自身图鉴编号 1 被过滤
            self.assertEqual((s["atk_max"], s["hp_max"], s["max_level"]), (200, 400, 80))
            self.assertEqual(s["cn_released"], 1)
            self.assertEqual(s["cn_release_at"], "2019-05-06")
            self.assertEqual(s["jp_release_at"], "2018-04-04")
            self.assertTrue(s["jp_release_estimated"])
            self.assertEqual(s["updated_at"], "2026-12-30")

    def test_servants_base_missing_dates(self):
        with tempfile.TemporaryDirectory() as td:
            w = Path(td)
            _write(w / "data/servant_cards.json", json.dumps({
                "schema_version": 1, "items": {"1": {"regions": {"JP": {}}}}}))
            _write(w / "data/alias_map.json", "{}")
            _write(w / "entities/servants/1.md", """# 测试｜テスト

> **图鉴编号**: 1 | **职阶**: saber | **星级**: ★★★★
> **国服实装**: ❌ 未实装
> **日服实装**: 未知
> **最近更新**: 未知
""")
            s = gc.build_servants_base(w)["items"]["1"]
            self.assertEqual((s["cn_released"], s["cn_release_at"],
                              s["jp_release_at"], s["jp_release_estimated"],
                              s["updated_at"]), (0, "", "", False, ""))

    def test_mystic_codes_build(self):
        with tempfile.TemporaryDirectory() as td:
            w = Path(td)
            _write(w / "entities/mystic-codes/10.md", """# 测试礼装

> **ID**: 10 | **名称**: 测试礼装 | **日文名**: テスト礼装

## 基本信息
| 项目 | 值 |
|---|---|
| 名称 | 测试礼装 |
| 日文名 | テスト礼装 |

## 技能列表
| 技能名 | 效果 | CD |
|---|---|---|
| 技能甲 | 攻击提升 | 7 |
""")
            _write(w / "raw/mystic-codes/all.json", json.dumps([{
                "id": 10, "originalName": "テスト礼装", "maxLv": 10,
                "detail": "说明", "skills": [{
                    "name": "技能甲", "coolDown": [7, 6, 5],
                    "detail": "攻击提升[{0}]",
                    "functions": [{"funcType": "gainNp", "svals": [{"Value": 30}]}],
                }],
                "extraAssets": {"item": {"female": "icon.png"},
                                "masterFigure": {"female": "fig.png"}}}]))
            out = gc.build_mystic_codes(w)
            m = out["items"]["10"]
            self.assertEqual(m["name_jp"], "テスト礼装")
            self.assertEqual(m["lv_max"], 10)
            self.assertEqual(m["icon_url"], "icon.png")
            self.assertEqual(m["skills"][0]["cd"], "7→6→5")
            self.assertTrue(m["skills"][0]["effects"])
            self.assertEqual(m["skills"][0]["effects"][0]["vals"], ["30"])


class TestAliasExceptions(unittest.TestCase):
    def test_build_alias_exceptions(self):
        with tempfile.TemporaryDirectory() as td:
            w = Path(td)
            _write(w / "overrides/alias_exceptions.json", json.dumps({
                "keep": ["懂人心", "式姐", 1]}, ensure_ascii=False))
            out = gc.build_alias_exceptions(w)
            self.assertEqual(out["keep"], ["懂人心", "式姐", "1"])
            self.assertEqual(out["count"], 3)


if __name__ == "__main__":
    unittest.main()
