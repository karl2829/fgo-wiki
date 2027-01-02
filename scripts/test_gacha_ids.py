#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归：特殊池可获得从者补录进入 gacha_ids.json 契约。"""
import os
import sys
import unittest

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("FGO_WIKI", WIKI)
if WIKI not in sys.path:
    sys.path.insert(0, WIKI)

from scripts import gen_machine_data as gm  # noqa: E402


class TestGachaAvailable(unittest.TestCase):

    def test_gacha_date_override_applies(self):
        dates = gm.load_gacha_dates()
        self.assertEqual(len(dates), 59)
        self.assertEqual(dates[5003436], {"opened_at": 1785279600})
        payload = gm.gen_gacha_ids()
        items = payload["items"]
        for gid in range(5003428, 5003487):
            self.assertEqual(items[str(gid)]["opened_at"], 1785279600)
            self.assertEqual(items[str(gid)]["closed_at"], 1788415199)
        # 11 月第二批复刻保持原时间
        self.assertEqual(items["5003651"]["opened_at"], 1793858400)

    def test_override_shape_and_2026_lists(self):
        available = gm.load_gacha_available()
        self.assertEqual(len(available), 20)
        for gid, ids in available.items():
            self.assertTrue(ids, gid)
            self.assertEqual(len(ids), len(set(ids)), gid)
            self.assertTrue(all(isinstance(x, int) for x in ids), gid)
        self.assertEqual(len(available[5003386]), 13)   # 简中版10周年PV纪念
        self.assertEqual(len(available[5003762]), 19)   # 英灵极点
        self.assertEqual(len(available[5003342]), 19)   # OTS JUNE
        self.assertEqual(len(available[5003555]), 13)   # OTS SEPTEMBER

    def test_manual_featured_override_wins(self):
        manual = gm.load_gacha_featured()
        self.assertEqual(len(manual), 22)
        payload = gm.gen_gacha_ids()
        items = payload["items"]
        for gid, ids in manual.items():
            self.assertEqual(items[str(gid)]["featured"], ids, gid)
        self.assertEqual(items["5002525"]["featured"], [604200])
        self.assertEqual(items["5001426"]["featured"],
                         [100700, 100900, 101200, 102000, 200800, 401200, 500900])
        self.assertEqual(items["5002318"]["featured"], [1100200])
        self.assertEqual(items["5002319"]["featured"], [701400])

    def test_gen_gacha_ids_attaches_available_only_to_special(self):
        payload = gm.gen_gacha_ids()
        self.assertIsNotNone(payload)
        items = payload["items"]
        available = gm.load_gacha_available()
        for gid, ids in available.items():
            item = items[str(gid)]
            self.assertEqual(item["available"], ids)
            self.assertEqual(item["featured"], [])
        self.assertEqual(payload["counts"]["with_available"], len(available))
        ordinary = next(v for k, v in items.items() if int(k) not in available)
        self.assertNotIn("available", ordinary)

    def test_daily_schedules_cover_all_daily_gachas_and_drive_featured(self):
        schedules = gm.load_gacha_daily_schedules()
        payload = gm.gen_gacha_ids()
        self.assertIsNotNone(payload)
        items = payload["items"]
        daily_gids = {int(gid) for gid, item in items.items()
                      if "每日替换" in str(item.get("name") or "")}
        self.assertEqual(set(schedules), daily_gids)
        self.assertEqual(len(schedules), 898)
        for gid in daily_gids:
            self.assertEqual(items[str(gid)]["featured"], schedules[gid], gid)
        self.assertEqual(payload["counts"]["with_daily_schedule"], len(schedules))

    def test_daily_schedule_examples_are_not_event_unions(self):
        payload = gm.gen_gacha_ids()
        items = payload["items"]
        # 2022 6 周年：首日只有一个 UP，不是整期并集。
        self.assertEqual(items["5002124"]["featured"], [604200])
        self.assertEqual(items["5002125"]["featured"], [103600, 103900, 104200, 604200])
        self.assertNotEqual(items["5002126"]["featured"], items["5002125"]["featured"])
        # 日替/职阶池：按日映射、按职阶展开。
        self.assertEqual(items["5001554"]["featured"], [103500, 103700])
        self.assertEqual(items["5001692"]["featured"], [1100500])
        self.assertIn(100100, items["5001984"]["featured"])
        self.assertNotIn(200100, items["5001984"]["featured"])
        self.assertIn(400100, items["5001992"]["featured"])
        self.assertNotIn(100100, items["5001992"]["featured"])
        # CE 池为空；固定池沿用固定名单。
        self.assertEqual(items["5001740"]["featured"], [])
        self.assertEqual(items["5002080"]["featured"], [204200, 703800, 2300400])
        # 页面日期错字/维护后/边界行也已纳入。
        self.assertEqual(items["5001831"]["featured"],
                         [101300, 104100, 203300, 400400, 500400, 701100])
        self.assertEqual(items["5002266"]["featured"], [2500200])

    def test_daily_schedule_file_metadata(self):
        import json
        path = os.path.join(WIKI, "overrides", "gacha_daily_schedules.json")
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
        self.assertEqual(payload["count"], 898)
        self.assertEqual(sum(payload["sources"].values()), 898)
        self.assertEqual(set(payload["sources"]), {"scheduled", "fixed", "ce_only", "class"})
        for gid, entry in payload["items"].items():
            self.assertIsInstance(int(gid), int)
            self.assertTrue(str(entry["source"]))
            self.assertEqual(entry["featured"], sorted(set(entry["featured"])))

    def test_old_gacha_featured_backfilled_from_mooncell(self):
        payload = gm.gen_gacha_ids()
        items = payload["items"]
        # 2023 水怪危机 摩根推荐召唤：Atlas 旧导出无 featured，Mooncell 有 UP 名单。
        self.assertEqual(items["5002385"]["featured"], [602700, 704000])
        # 剧情召唤没有 UP 名单，不应被硬配。
        self.assertEqual(items["500121"]["featured"], [])
        # 名字里的英文职阶（Berserker）与国服中文职阶（狂战士）视为同一池。
        self.assertIn(704700, items["5002689"]["featured"])
        # 旧池名带 UP 从者名、Mooncell 池名是活动名时，用从者名反向匹配。
        self.assertIn(1001600, items["5002626"]["featured"])
        self.assertIn(1001600, items["5002748"]["featured"])
        self.assertIn(505500, items["5002875"]["featured"])
        # 名称缺少区分词时不能把普通池配到男性池；共同事件词可跨译名匹配。
        self.assertIn(2300400, items["5001777"]["featured"])
        self.assertIn(404300, items["5002292"]["featured"])
        # 2018 年起旧池也纳入兜底（Mooncell 有数据的部分）。
        self.assertEqual(items["5000560"]["featured"], [1100200])
        # Chaldea 旧 CN gachaId 补入；福袋不能误配到普通推荐池。
        self.assertIn("5000500", items)
        self.assertEqual(items["5000500"]["featured"], [500800])
        self.assertEqual(items["5000876"]["featured"], [])
        self.assertGreater(payload["counts"]["with_featured"], 3228)
        # 已有 Atlas featured 的现代池不被旧数据回填覆盖。
        self.assertTrue(items["5004541"]["featured"])


if __name__ == "__main__":
    unittest.main()
