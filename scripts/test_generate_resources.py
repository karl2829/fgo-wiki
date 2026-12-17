#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归：日服 raw 的 NP/暴击星资源段必须绑定数值表（不能只出文字）。"""
import os
import sys
import unittest

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WIKI not in sys.path:
    sys.path.insert(0, WIKI)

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


if __name__ == "__main__":
    unittest.main()
