#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归：日服 raw 的 NP/暴击星资源段必须绑定数值表（不能只出文字）。"""
import json
import os
import sys
import unittest

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WIKI not in sys.path:
    sys.path.insert(0, WIKI)
os.environ.setdefault("FGO_WIKI", WIKI)

import generate  # noqa: E402


def _skill(detail, func_type="gainNp", popup="NP増加", values=(1000, 1100, 1200)):
    return {
        "detail": detail,
        "functions": [{
            "funcType": func_type, "funcTargetType": "ptAll",
            "funcPopupText": popup, "buffs": [],
            "svals": [{"Value": v, "Rate": 1000} for v in values],
        }],
    }


class TestResourceValues(unittest.TestCase):
    def test_jp_np_gain_table(self):
        out = generate.format_skill_detail(_skill("NPを増やす"), "")
        self.assertIn("NPを増やす", out)
        self.assertIn("| 10% | 11% | 12% |", out)

    def test_jp_self_np_gain_after_fullwidth_plus(self):
        sk = _skill("自身のNPを増やす", values=(3000, 3200, 3400))
        out = generate.format_skill_detail(sk, "")
        self.assertIn("| 30% | 32% | 34% |", out)

    def test_jp_star_gain_table(self):
        sk = _skill("スターを大量獲得", func_type="gainStar",
                    popup="スター獲得", values=(30, 32, 34))
        out = generate.format_skill_detail(sk, "")
        self.assertIn("| 30 | 32 | 34 |", out)


class TestSkillValueRegressions(unittest.TestCase):
    """CN/JP 同源解析回归：托勒密多形态、奥伯龙延迟 NP 减少、No.488 日服新从者。"""

    def _load(self, sid: str, region: str) -> dict:
        with open(f"{WIKI}/raw/servants/{region}/{sid}.json", encoding="utf-8") as f:
            return json.load(f)

    def _skill_md(self, sid: str, region: str, num: int) -> str:
        data = self._load(sid, region)
        sk = [s for s in generate.get_current_skills(data["skills"]) if s.get("num") == num][0]
        return generate.format_skill_detail(sk, "")

    @staticmethod
    def _next_block(md: str, label: str) -> str:
        idx = md.index(label)
        return md[idx:idx + 600]

    def test_ptolemy_skill3_all_forms_both_regions(self):
        for region, cast1, np_up, cast2 in (
            ("CN", "自身变化为第3阶段形象", "宝具值增加", "宝具值获得量提升"),
            ("JP", "自身を第3段階の姿に変貌させる", "NPを増やす", "NP獲得量をアップ"),
        ):
            md = self._skill_md("205000", region, 3)
            # 两个形态各自都有再临/灵衣切换文字，但变身本身不带数值表
            self.assertNotIn(f"{cast1}<宝具发生变化>\n\n| Lv.1", md)
            self.assertIn(np_up, md)
            block = self._next_block(md, np_up)
            self.assertIn("| 20% | 21% | 22% | 23% | 24% | 25% | 26% | 27% | 28% | 30% |", block)
            self.assertIn(cast2, md)
            self.assertIn("| 300% | 320% | 340% | 360% | 380% | 400% | 420% | 440% | 460% | 500% |", md)
            self.assertIn("| 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 20 |", md)
        # 形态切换版本不是强化前（不能出现在旧版里）
        data = self._load("205000", "CN")
        sk3 = [s for s in generate.get_current_skills(data["skills"]) if s.get("num") == 3][0]
        self.assertEqual(len(sk3.get("_form_versions") or []), 2)
        self.assertEqual(sk3.get("_old_versions"), [])

    def test_ptolemy_skill1_regain_hp_is_points_both_regions(self):
        for region in ("CN", "JP"):
            md = self._skill_md("205000", region, 1)
            self.assertIn("| 500 | 550 | 600 | 650 | 700 | 750 | 800 | 850 | 900 | 1000 |", md)
            self.assertNotIn("| 50% | 55% |", md)

    def test_oberon_skill2_delayed_np_loss_and_np_gain_both_regions(self):
        for region, np_gain, loss, star in (
            ("CN", "宝具值增加", "宝具值减少", "获得暴击星"),
            ("JP", "NPを増やす", "NPを減らす", "スター獲得"),
        ):
            md = self._skill_md("2800100", region, 2)
            self.assertIn("| 30% | 32% | 34% | 36% | 38% | 40% | 42% | 44% | 46% | 50% |", md)
            # 延迟 NP 减少段只出固定 20%，不能把后面的暴击星表绑上来
            loss_to_star = md[md.index(loss):md.index(star)]
            self.assertIn("20%", loss_to_star)
            self.assertNotIn("| Lv.1 |", loss_to_star)
            block = self._next_block(md, star)
            self.assertIn("| 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 | 20 |", block)

    def test_no488_jp_skills_values_and_no_01_percent_artifacts(self):
        md2 = self._skill_md("306500", "JP", 2)
        self.assertIn("| 30 | 32 | 34 | 36 | 38 | 40 | 42 | 44 | 46 | 50 |", md2)
        self.assertIn("| 1000 | 1100 | 1200 | 1300 | 1400 | 1500 | 1600 | 1700 | 1800 | 2000 |", md2)
        self.assertNotIn("100% | 110%", md2)
        md3 = self._skill_md("306500", "JP", 3)
        self.assertNotIn("0.1%", md3)
        self.assertIn("| 30% | 32% | 34% | 36% | 38% | 40% | 42% | 44% | 46% | 50% |", md3)


class TestNpSpecialAttackValues(unittest.TestCase):
    """宝具特攻数值：固定/OC 特攻取 Value2，状态计数特攻保留 Correction。"""

    def _current_np_md(self, sid: str, region: str) -> str:
        with open(f"{WIKI}/raw/servants/{region}/{sid}.json", encoding="utf-8") as f:
            data = json.load(f)
        nps = data["noblePhantasms"]
        np = max(nps, key=lambda n: int(n.get("priority") or 0))
        return generate.format_np_new(np, True)

    def test_musashi_saber_fixed_special_attack_is_150_percent(self):
        for region, target in (
            ("CN", "对〔他人格〕〔月之癌〕特攻"),
            ("JP", "对〔アルターエゴ〕〔ムーンキャンサー〕特攻"),
        ):
            md = self._current_np_md("101700", region)
            self.assertIn(target, md)
            self.assertIn("固定值: 150%", md)
            self.assertNotIn("固定值: 0%", md)
            self.assertNotIn("Over Charge时特攻威力提升", md)

    def test_state_stack_special_attack_keeps_correction_fixed(self):
        md = self._current_np_md("1101700", "CN")
        self.assertIn("对〔灼伤〕特攻", md)
        self.assertIn("固定值: 10%", md)

    def test_oc_special_attack_keeps_value2_curve(self):
        md = self._current_np_md("203400", "CN")
        self.assertIn("对〔回避状态(除无法解除的状态)〕特攻<Over Charge时特攻威力提升>", md)
        self.assertIn("| 200% | 212.5% | 225% | 237.5% | 250% |", md)

    def test_charge_stage_up_is_integer_not_percent(self):
        # 摩根/莱妮丝：充能阶段提升 1 级不能被 /10 显示成 0.1%
        for sid in ("704000", "403200"):
            for region in ("CN", "JP"):
                md = self._current_np_md(sid, region)
                self.assertNotIn("0.1%", md)
                self.assertIn("固定值: 1", md)

    def test_charge_down_is_integer_not_percent(self):
        for region in ("CN", "JP"):
            md = self._current_np_md("103300", region)
            self.assertNotIn("0.1%", md)
            self.assertIn("固定值: 1", md)


if __name__ == "__main__":
    unittest.main()
