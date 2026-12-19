#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""素材掉落契约生成规则回归（纯函数，不联网）。"""
import os
import sys
import unittest
from pathlib import Path

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(WIKI, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import gen_material_drops as gmd  # noqa: E402


def _item(iid, name, type_="skillLvUp", icon="", region="JP"):
    return {"id": iid, "name": name, "type": type_, "icon": icon or f"{region}/{iid}.png"}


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
        self.assertEqual(payload["counts"], {"items": 3, "quests": 1, "drops": 2})
        self.assertEqual(gmd.validate_payload(payload), [])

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
        for q in payload["quests"]:
            self.assertEqual(q["type"], "free")


if __name__ == "__main__":
    unittest.main()
