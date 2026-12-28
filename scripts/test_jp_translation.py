#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""JP-only 中文试译：校验/TM/hash/人工优先级/canonical/card 契约自测。"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import canonical_v2 as C  # noqa: E402
import gen_canonical_servants as GC  # noqa: E402
from gen_jp_translations import _needs_translation  # noqa: E402
from jp_translation import (MANUAL_PATH, SCHEMA_VERSION, TM, _field_pairs_for_raw,  # noqa: E402
                            has_translation, jp_only_ids, load_cache, load_manual,
                            load_raw, lookup_translation, sha, translate_jp_md,
                            translated_raw, validate_translation)


class JpTranslationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gen = GC.load_generate()
        cls.manual = load_manual()
        cls.cache = load_cache()

    def test_cache_and_manual_are_valid_for_all_jp_only(self):
        import jp_translation as T
        ids = T.jp_only_ids()
        # 数量随官方 CN 实装变化（2026-12-28 起为 29），不写死具体条数
        self.assertTrue(ids)
        self.assertTrue(self.manual.get("servants"))
        for sid in ids:
            jp = load_raw(sid, "JP")
            self.assertTrue(has_translation(sid, jp, self.manual, self.cache))
            for key, text in _field_pairs_for_raw(jp):
                if not _needs_translation(text):
                    continue
                cn = lookup_translation(sid, key, text,
                                        manual=self.manual, cache=self.cache)
                self.assertTrue(cn, f"{sid}/{key} 缺译文")
                self.assertFalse(validate_translation(
                    text, cn, is_name=key.endswith((":name", "servant:name"))),
                    f"{sid}/{key} 译文结构不合法：{text} → {cn}")

    def test_validation_rejects_broken_structure(self):
        self.assertTrue(validate_translation("攻撃力アップ(3ターン)", "攻击力提升(4回合)"))
        self.assertFalse(validate_translation("NPを10%増やす", "宝具值增加10%"))
        self.assertEqual(validate_translation("NPを10%増やす", "宝具值增加10%"), [])
        # 假名（排除中文标点 ・）不应残留
        self.assertTrue(validate_translation("攻撃力アップ", "攻击力アップ"))
        # 占位符必须保留
        self.assertTrue(validate_translation(
            "自身のNPを{{1:Value:y}}%チャージ", "自身宝具值充能"))
        self.assertEqual(validate_translation(
            "自身のNPを{{1:Value:y}}%チャージ",
            "自身宝具值充能{{1:Value:y}}%"), [])

    def test_hash_mismatch_invalidates_cache_and_manual(self):
        sid = "2501700"
        jp = load_raw(sid, "JP")
        text = jp["name"]
        good = {"entries": {sid: {"servant:name": {
            "jp": text, "jp_hash": sha(text), "cn": "炸药利休", "method": "ai"}}}}
        bad = {"entries": {sid: {"servant:name": {
            "jp": text, "jp_hash": sha("changed"), "cn": "错误译文", "method": "ai"}}}}
        self.assertEqual(lookup_translation(sid, "servant:name", text,
                                            manual={}, cache=good), "炸药利休")
        self.assertIsNone(lookup_translation(sid, "servant:name", text,
                                             manual={}, cache=bad))
        manual = {"servants": {sid: {"fields": {"servant:name": {
            "jp": text, "jp_hash": sha("old"), "cn": "人工旧译"}}}}}
        # 人工 hash 失效时不应用，但可回退到与当前原文匹配的缓存
        self.assertEqual(lookup_translation(sid, "servant:name", text,
                                            manual=manual, cache=good), "炸药利休")
        self.assertIsNone(lookup_translation(sid, "servant:name", text,
                                             manual=manual, cache={}))

    def test_manual_overrides_cache(self):
        sid = "2501700"
        jp = load_raw(sid, "JP")
        text = jp["name"]
        manual = {"servants": {sid: {"fields": {"servant:name": {
            "jp": text, "jp_hash": sha(text), "cn": "人工覆盖名", "method": "human"}}}}}
        cache = {"entries": {sid: {"servant:name": {
            "jp": text, "jp_hash": sha(text), "cn": "缓存名", "method": "ai"}}}}
        self.assertEqual(lookup_translation(sid, "servant:name", text,
                                            manual=manual, cache=cache), "人工覆盖名")

    def test_tm_extracts_official_clauses(self):
        tm = TM(ROOT)
        self.assertEqual(tm.translate_name("春の鼓動 EX"), "春之搏动 EX")
        # 记忆库按子句/占位符替换，不改变数字
        out = tm.translate_detail("自身のクリティカル威力をアップ(3ターン)")
        self.assertEqual(out, "自身的暴击威力提升(3回合)")
        tpl = tm.translate_detail("自身のExtra Attackカードの性能を{{1:Value:m}}%アップする")
        if tpl:
            self.assertIn("{{1:Value:m}}", tpl)

    def test_translated_raw_does_not_mutate_original(self):
        sid = "2501700"; jp = load_raw(sid, "JP")
        before = json.dumps(jp, ensure_ascii=False, sort_keys=True)
        tl, hits = translated_raw(sid, jp, manual=self.manual, cache=self.cache)
        self.assertGreater(hits, 20)
        self.assertEqual(tl["name"], "炸药利休")
        self.assertEqual(json.dumps(jp, ensure_ascii=False, sort_keys=True), before)
        # 追加技能占位符保留，由卡片解析器替换实际数值
        self.assertIn("{{1:Value:m}}", tl["appendPassive"][0]["skill"]["detail"])

    def test_canonical_build_trial_marker_and_status(self):
        sid = "2501700"; jp = load_raw(sid, "JP")
        jp_md = self.gen.generate(jp)
        cn_md = translate_jp_md(jp_md, sid, jp, manual=self.manual, cache=self.cache)
        md = C.build(sid, cn_md, jp_md, cn_official=False, cn_translated=True)
        self.assertTrue(md.startswith("# 炸药利休｜ダイナマイト利休"))
        self.assertIn("**国服实装**: ❌ 未实装", md)
        self.assertIn("- 中文名：炸药利休（日服试译，非官方）", md)
        self.assertIn("- 中文说明（日服试译）：", md)
        self.assertIn("- 日文说明：", md)
        # 资料/语音未被误标成中文段
        profile = md.split("## 资料", 1)[1].split("## 语音", 1)[0]
        self.assertNotIn("### 中文", profile)
        # 数值表仍在（来自 JP functions，而不是被翻译文本破坏）
        self.assertIn("| 20% | 21% |", md)

    def test_official_cn_ignores_trial_translation(self):
        sid = "704700"
        cn_data, jp_data = load_raw(sid, "CN"), load_raw(sid, "JP")
        cn_md, jp_md = self.gen.generate(cn_data), self.gen.generate(jp_data)
        md = C.build(sid, cn_md, jp_md, cn_official=True, cn_translated=False)
        self.assertIn("**国服实装**: ✅ 已实装", md)
        self.assertIn("# 阿尔托莉雅·卡斯特｜アルトリア・キャスター", md)
        self.assertNotIn("日服试译", md)

    def test_servant_cards_contract_projection(self):
        payload = json.loads((ROOT / "data" / "servant_cards.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["schema_version"], 1)
        items = payload["items"]
        tl_ids = sorted((sid for sid, it in items.items()
                         if "CN_TL" in (it.get("regions") or {})),
                        key=lambda x: int(x) if x.isdigit() else 0)
        self.assertEqual(set(tl_ids), set(jp_only_ids()))
        for sid in tl_ids:
            regions = items[sid]["regions"]
            self.assertNotIn("CN", regions)
            self.assertIn("JP", regions)
            tl = regions["CN_TL"]
            self.assertTrue(tl.get("translated"))
            self.assertEqual(tl["name_jp"], regions["JP"]["name_jp"])
            self.assertEqual(
                [[(e.get("values"), e.get("fixed")) for e in sk.get("effects") or []]
                 for sk in tl.get("skills") or []],
                [[(e.get("values"), e.get("fixed")) for e in sk.get("effects") or []]
                 for sk in regions["JP"].get("skills") or []])
        # 国服已实装从者没有 CN_TL
        self.assertNotIn("CN_TL", items["704700"]["regions"])


if __name__ == "__main__":
    unittest.main()
