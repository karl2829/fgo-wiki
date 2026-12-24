#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""素材掉落契约生成规则回归（纯函数，不联网）。"""
import json
import os
import sys
import unittest
from pathlib import Path

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(WIKI, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import gen_material_drops as gmd  # noqa: E402


def _item(iid, name, type_="skillLvUp", icon="", region="JP", background="", drop_priority=0, priority=0,
          started_at=0, ended_at=0):
    return {"id": iid, "name": name, "type": type_, "icon": icon or f"{region}/{iid}.png",
            "background": background, "dropPriority": drop_priority, "priority": priority,
            "startedAt": started_at, "endedAt": ended_at}


class TestMaterialDropsBuild(unittest.TestCase):
    def test_latest_phase_per_free_quest(self):
        rows = [
            {"id": 93000001, "phase": 1, "type": "free"},
            {"id": 93000001, "phase": 3, "type": "free"},
            {"id": 93000001, "phase": 2, "type": "free"},
            {"id": 93000002, "phase": 1, "type": "free"},
            {"id": 93000003, "phase": 9, "type": "main"},   # 非 free 不收录
        ]
        self.assertEqual(gmd.select_latest_free_phases(rows),
                         [(93000001, 3), (93000002, 1)])

    def test_cn_name_preferred_and_jp_fallback(self):
        cn = [_item(6512, "龙之牙", region="CN"), _item(6001, "剑之辉石", region="CN")]
        jp = [_item(6512, "竜の牙"), _item(6001, "剣の輝石"),
              _item(6516, "凶骨")]
        phase_items = [
            (93000001, 3, {
                "name": "屋敷跡", "warLongName": "特異点F", "spotName": "屋敷跡",
                "type": "free", "consume": 3, "consumeType": "ap",
                "flags": ["displayLoopmark"],
                "drops": [
                    {"type": "item", "objectId": 6512, "num": 1, "runs": 292,
                     "dropCount": 27, "dropExpected": 27 / 292, "dropVariance": 0.08},
                    {"type": "item", "objectId": 6516, "num": 1, "runs": 292,
                     "dropCount": 9, "dropExpected": 9 / 292, "dropVariance": 0.03},
                    {"type": "servant", "objectId": 9701200, "num": 1, "runs": 292,
                     "dropCount": 20, "dropExpected": 20 / 292, "dropVariance": 0.0},
                ],
            }),
        ]
        payload = gmd.build_payload(cn, jp, phase_items)
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual(payload["items"]["6512"]["name"], "龙之牙")
        self.assertEqual(payload["items"]["6512"]["name_region"], "CN")
        self.assertEqual(payload["items"]["6512"]["name_jp"], "竜の牙")
        self.assertEqual(payload["items"]["6516"]["name"], "凶骨")
        self.assertEqual(payload["items"]["6516"]["name_region"], "JP")
        q = payload["quests"][0]
        self.assertEqual(q["quest_id"], 93000001)
        self.assertEqual(q["phase"], 3)
        self.assertEqual([d["item_id"] for d in q["drops"]], [6512, 6516])
        self.assertEqual(payload["counts"], {
            "items": 3, "quests": 1, "drops": 2,
            "categories": {"free": 1, "white_paper": 0, "crown": 0, "event": 0},
        })
        self.assertTrue(payload["items"]["6512"]["farmable"])
        self.assertEqual(payload["items"]["6512"]["background"], "")
        self.assertEqual(payload["items"]["6512"]["drop_priority"], 0)
        self.assertEqual(payload["items"]["6512"]["priority"], 0)
        self.assertEqual(payload["items"]["6512"]["started_at"], 0)
        self.assertEqual(payload["items"]["6512"]["ended_at"], 0)
        self.assertEqual(payload["quests"][0]["enemies"], [])
        self.assertEqual(gmd.validate_payload(payload), [])

    def test_item_expiry_fields_cn_preferred_and_jp_fallback(self):
        cn = [_item(94054401, "灵脉石", type_="continueItem", region="CN",
                    started_at=100, ended_at=200)]
        jp = [_item(94054401, "霊脈石", type_="continueItem", region="JP",
                    started_at=90, ended_at=190),
              _item(94065501, "JP only", type_="skillLvUp", region="JP",
                    started_at=300, ended_at=400)]
        phase = {
            "name": "测试", "type": "free", "consume": 3, "consumeType": "ap",
            "stages": [], "drops": [{"type": "item", "objectId": 94054401, "num": 1,
                                      "runs": 100, "dropCount": 50,
                                      "dropExpected": 0.5, "dropVariance": 0.1}],
        }
        payload = gmd.build_payload(cn, jp, [(1, 1, phase)])
        it = payload["items"]["94054401"]
        self.assertEqual(it["name"], "灵脉石")
        self.assertEqual(it["started_at"], 100)
        self.assertEqual(it["ended_at"], 200)
        jp_it = payload["items"]["94065501"]
        self.assertEqual(jp_it["name_region"], "JP")
        self.assertEqual(jp_it["started_at"], 300)
        self.assertEqual(jp_it["ended_at"], 400)
        self.assertEqual(gmd.validate_payload(payload), [])
        bad = json.loads(json.dumps(payload))
        bad["items"]["94054401"]["ended_at"] = "200"
        self.assertTrue(any("ended_at" in e for e in gmd.validate_payload(bad)))

    def test_non_free_and_empty_drops_skipped(self):
        phase_items = [
            (1, 1, {"type": "event", "name": "活动", "drops": [
                {"type": "item", "objectId": 1, "num": 1, "runs": 10,
                 "dropCount": 1, "dropExpected": 0.1, "dropVariance": 0},
            ]}),
            (2, 1, {"type": "free", "consume": 3, "consumeType": "ap",
                    "drops": [{"type": "servant", "objectId": 1, "num": 1,
                               "runs": 10, "dropCount": 1, "dropExpected": 0.1,
                               "dropVariance": 0}]}),
        ]
        payload = gmd.build_payload([], [_item(1, "QP", type_="qp")], phase_items)
        self.assertEqual(payload["quests"], [])
        self.assertEqual(payload["counts"]["quests"], 0)

    def test_select_white_paper_and_crown_phases(self):
        white_war = {"spots": [{"quests": [
            {"id": 93040101, "type": "free", "afterClear": "repeatLast",
             "closedAt": 1893423600, "phases": [1], "flags": ["displayLoopmark"]},
            {"id": 93040150, "type": "free", "afterClear": "close",
             "closedAt": 1893423600, "phases": [1]},          # 一次性高难
            {"id": 94086401, "type": "free", "afterClear": "close",
             "closedAt": 1893423600, "phases": [1, 2]},       # 奥尔加玛丽关卡
            {"id": 93040102, "type": "free", "afterClear": "repeatLast",
             "closedAt": 1700000000, "phases": [1]},          # 限时/已关闭
            {"id": 94086620, "type": "free", "afterClear": "repeatLast",
             "closedAt": 1893423600, "phases": [1],
             "flags": ["notRetrievable"]},                    # 不可重刷
        ]}]}
        self.assertEqual(gmd.select_white_paper_phases(white_war), [(93040101, 1)])
        crown_war = {"spots": [{"quests": [
            {"id": 94145431, "type": "event", "name": "冠位研鑽戦〔セイバー〕Ⅰ",
             "afterClear": "repeatLast", "closedAt": 1893423600, "phases": [1]},
            {"id": 94145401, "type": "event", "name": "冠位研鑽戦〔セイバー〕Ⅰ",
             "afterClear": "repeatLast", "closedAt": 1796788799, "phases": [1]},
            {"id": 94145400, "type": "event", "name": "冠位解放戦〔セイバー〕",
             "afterClear": "close", "closedAt": 1893423600, "phases": [1]},
            {"id": 94163702, "type": "event", "name": "冠位名代 迎撃戦Ⅰ",
             "afterClear": "repeatLast", "closedAt": 1893423600, "phases": [1]},
        ]}]}
        self.assertEqual(gmd.select_crown_phases(crown_war), [(94145431, 1)])

    def test_cn_spot_map_and_spot_cn_field(self):
        wars = [
            {"id": 401, "longName": "Ordeal Call", "spots": [
                {"name": "", "quests": [{"id": 4000100}]},
                {"name": "俄罗斯区域", "quests": [{"id": 93040101}]},
                {"name": "大洋洲南部区域", "quests": [{"id": 94100501}]},
            ]},
            {"id": 8396, "longName": "冠位戴冠战\n剑士", "spots": [
                {"name": "迦勒底之门", "quests": []},
                {"name": "", "quests": [{"id": 94145431}]},
            ]},
        ]
        mp = gmd.build_cn_spot_map(wars)
        self.assertEqual(mp[93040101], "俄罗斯区域")
        self.assertEqual(mp[94100501], "大洋洲南部区域")
        self.assertEqual(mp[94145431], "迦勒底之门")
        self.assertNotIn(4000100, mp)
        phase = {
            "name": "凍土の試練", "type": "free", "consume": 40, "consumeType": "ap",
            "warLongName": "オーディール・コール", "spotName": "ロシアエリア",
            "stages": [], "drops": [{"type": "item", "objectId": 1, "num": 1,
                                    "runs": 100, "dropCount": 50,
                                    "dropExpected": 0.5, "dropVariance": 0.1}],
        }
        payload = gmd.build_payload(
            [_item(1, "量子")], [_item(1, "QP")],
            [("white_paper", 93040101, 1, phase)], mp)
        q = payload["quests"][0]
        self.assertEqual(q["spot_cn"], "俄罗斯区域")
        self.assertEqual(q["spot_jp"], "ロシアエリア")
        self.assertEqual(gmd.validate_payload(payload), [])

    def test_select_event_wars_and_phases(self):
        now = 1_800_000_000
        events = [
            {"id": 1, "type": "eventQuest", "warIds": [9001], "startedAt": now - 100,
             "endedAt": now + 100},  # 当前活动
            {"id": 2, "type": "eventQuest", "warIds": [9002], "startedAt": now + 100,
             "endedAt": now + 200},  # 未来活动
            {"id": 6, "type": "eventQuest", "warIds": [9006], "startedAt": now - 200 * 86400,
             "endedAt": now - 100 * 86400},  # 近一年内已结束（应收录）
            {"id": 3, "type": "eventQuest", "warIds": [9003], "startedAt": now - 400 * 86400,
             "endedAt": now - 366 * 86400},  # 超过 365 天历史（不收录）
            {"id": 4, "type": "eventQuest", "warIds": [9004], "startedAt": now - 100,
             "endedAt": 1893423600},  # 永久哨兵（不归活动）
            {"id": 5, "type": "combineCampaign", "warIds": [9005], "startedAt": now - 100,
             "endedAt": now + 100},
        ]
        infos = gmd.select_event_war_infos(events, now)
        self.assertEqual(set(infos), {9001, 9002, 9006})
        self.assertEqual(infos[9006]["event_name"], "")
        war = {"spots": [{"quests": [
            {"id": 94165501, "type": "event", "afterClear": "repeatLast",
             "consumeType": "ap", "closedAt": now + 100, "phases": [1]},
            {"id": 94165502, "type": "event", "afterClear": "repeatLast",
             "consumeType": "item", "closedAt": now + 100, "phases": [1]},  # 非 AP
            {"id": 94165503, "type": "event", "afterClear": "close",
             "consumeType": "ap", "closedAt": now + 100, "phases": [1]},      # 一次性剧情
            {"id": 94165401, "type": "main", "afterClear": "repeatLast",
             "consumeType": "ap", "closedAt": now + 100, "phases": [1]},      # 主线
            {"id": 94165504, "type": "event", "afterClear": "repeatLast",
             "consumeType": "ap", "closedAt": now - 1, "phases": [1]},        # 已关闭但仍属近一年活动
            {"id": 94165505, "type": "event", "afterClear": "repeatLast",
             "consumeType": "ap", "closedAt": now + 100, "flags": ["notRetrievable"],
             "phases": [1]},
            {"id": 94165506, "type": "event", "afterClear": "repeatLast",
             "consumeType": "apAndItem", "closedAt": now + 100, "phases": [2, 3]},
        ]}]}
        self.assertEqual(gmd.select_event_phases(war), [
            (94165501, 1), (94165504, 1), (94165506, 3)])

    def test_event_category_roundtrip(self):
        now = 1_800_000_000
        phase = {
            "name": "黒くつした集め 雪道の緊急往診", "type": "event",
            "warLongName": "清麗の夜は仄かな淡雪のようで", "spotName": "雪道",
            "recommendLv": "90++",
            "consume": 30, "consumeType": "ap", "stages": [],
            "drops": [{"type": "item", "objectId": 6535, "num": 1, "runs": 200,
                       "dropCount": 50, "dropExpected": 0.25, "dropVariance": 0.1}],
        }
        payload = gmd.build_payload(
            [], [_item(6535, "永远结冰")],
            [("event", 94165501, 1, phase)], {},
            {94165501: {"event_name": "夏予習版:雀のお宿の活動日誌～閻魔亭繁盛記～",
                        "started_at": 1781229600, "ended_at": 1782417599}})
        self.assertEqual(payload["counts"]["categories"],
                         {"free": 0, "white_paper": 0, "crown": 0, "event": 1})
        self.assertEqual(payload["quests"][0]["category"], "event")
        self.assertEqual(payload["quests"][0]["event_name_jp"],
                         "夏予習版:雀のお宿の活動日誌～閻魔亭繁盛記～")
        self.assertEqual(payload["quests"][0]["event_start_at"], 1781229600)
        self.assertEqual(payload["quests"][0]["event_end_at"], 1782417599)
        self.assertEqual(payload["quests"][0]["recommend_lv"], "90++")
        self.assertTrue(payload["items"]["6535"]["farmable"])
        self.assertEqual(gmd.validate_payload(payload), [])

    def test_categories_enemies_and_farmable(self):
        cn = [
            _item(6512, "龙之牙", region="CN"),
            _item(6534, "遗灵盒", region="CN"),
            _item(55, "星冠结晶〔剑士〕", region="CN"),
            _item(6999, "传承结晶", region="CN"),
            _item(7999, "圣杯", type_="tdLvUp", region="CN"),
            _item(2, "圣晶石", type_="stone", region="CN"),
        ]
        jp = [dict(x, **{"name": "JP" + x["name"]}) for x in cn]
        spot_map = {93040101: "俄罗斯区域", 94145431: "迦勒底之门"}
        phase_items = [
            ("free", 93000306, 3, {
                "name": "竜たちの楽園", "type": "free", "consume": 14, "consumeType": "ap",
                "stages": [
                    {"enemies": [{"svt": {"name": "ワイバーン"}, "hp": 9071},
                                 {"svt": {"name": "ワイバーン"}, "hp": 9071}]},
                    {"enemies": [{"svt": {"name": "ドラゴン"}, "hp": 22116}]},
                ],
                "drops": [{"type": "item", "objectId": 6512, "num": 1, "runs": 100,
                           "dropCount": 50, "dropExpected": 0.5, "dropVariance": 0.2}],
            }),
            ("white_paper", 93040101, 1, {
                "name": "凍土の試練", "type": "free", "consume": 40, "consumeType": "ap",
                "stages": [{"enemies": [{"svt": {"name": "ラズルシャーチ"}, "hp": 108774}]}],
                "drops": [{"type": "item", "objectId": 6534, "num": 1, "runs": 100,
                           "dropCount": 40, "dropExpected": 0.4, "dropVariance": 0.1}],
            }),
            ("crown", 94145431, 1, {
                "name": "冠位研鑽戦〔セイバー〕Ⅰ", "type": "event",
                "consume": 40, "consumeType": "ap",
                "stages": [{"enemies": [{"svt": {"name": "宮本武蔵"}, "hp": 352130}]}],
                "drops": [{"type": "item", "objectId": 55, "num": 2, "runs": 100,
                           "dropCount": 50, "dropExpected": 0.5, "dropVariance": 0.1}],
            }),
        ]
        payload = gmd.build_payload(cn, jp, phase_items, spot_map)
        self.assertEqual(payload["counts"]["categories"],
                         {"free": 1, "white_paper": 1, "crown": 1, "event": 0})
        self.assertTrue(payload["items"]["6512"]["farmable"])
        self.assertTrue(payload["items"]["6534"]["farmable"])
        self.assertTrue(payload["items"]["55"]["farmable"])
        for iid in ("6999", "7999", "2"):
            self.assertFalse(payload["items"][iid]["farmable"], iid)
        qs = {q["quest_id"]: q for q in payload["quests"]}
        self.assertEqual(qs[93040101]["category"], "white_paper")
        self.assertEqual(qs[93040101]["spot_cn"], "俄罗斯区域")
        self.assertEqual(qs[94145431]["category"], "crown")
        self.assertEqual(qs[94145431]["spot_cn"], "迦勒底之门")
        self.assertEqual(qs[93000306]["enemies"][0][0], {"name": "ワイバーン", "hp": 9071})
        self.assertEqual(qs[93040101]["enemies"][0][0]["name"], "ラズルシャーチ")
        self.assertEqual(gmd.validate_payload(payload), [])

    def test_contract_file_uses_cn_names(self):
        path = Path(WIKI) / "data" / "material_drops.json"
        if not path.is_file():
            self.skipTest("尚未生成 data/material_drops.json")
        payload = gmd._load(path)
        self.assertEqual(gmd.validate_payload(payload), [])
        item = (payload.get("items") or {}).get("6512")
        self.assertIsNotNone(item)
        self.assertEqual(item["name"], "龙之牙")
        self.assertEqual(item["name_region"], "CN")
        self.assertTrue(item["farmable"])
        for bad in ("6999", "7999", "2"):
            self.assertFalse(payload["items"][bad]["farmable"], bad)
        cats = {q["category"] for q in payload["quests"]}
        self.assertTrue({"free", "white_paper", "crown"} <= cats <= {
            "free", "white_paper", "crown", "event"})
        self.assertEqual(set(payload["counts"]["categories"]),
                         {"free", "white_paper", "crown", "event"})
        by_id = {q["quest_id"]: q for q in payload["quests"]}
        self.assertEqual(by_id[93040101]["category"], "white_paper")
        self.assertEqual(by_id[94145431]["category"], "crown")
        self.assertEqual(by_id[94100501]["spot_cn"], "大洋洲南部区域")
        self.assertEqual(by_id[94145431]["spot_cn"], "迦勒底之门")
        for iid in ("6512", "6001", "6548"):
            it = payload["items"][iid]
            self.assertIsInstance(it.get("background"), str)
            self.assertIsInstance(it.get("drop_priority"), int)
            self.assertIsInstance(it.get("priority"), int)
            self.assertIsInstance(it.get("started_at"), int)
            self.assertIsInstance(it.get("ended_at"), int)
        for q in payload["quests"]:
            self.assertIsInstance(q.get("event_name_jp"), str)
            self.assertIsInstance(q.get("event_start_at"), int)
            self.assertIsInstance(q.get("event_end_at"), int)
            self.assertIsInstance(q.get("recommend_lv"), str)
            if q["category"] == "event":
                self.assertTrue(q["event_name_jp"])
                self.assertGreater(q["event_start_at"], 0)
                self.assertGreater(q["event_end_at"], q["event_start_at"])
        for q in payload["quests"]:
            self.assertIsInstance(q.get("enemies"), list)


if __name__ == "__main__":
    unittest.main()
