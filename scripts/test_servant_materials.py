#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从者素材需求契约回归（纯函数，不联网）。"""
import os
import sys
import unittest
from pathlib import Path

WIKI = Path(__file__).resolve().parent.parent
SCRIPTS = WIKI / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import gen_servant_materials as gsm  # noqa: E402


def _stage(ids=(), qp=0, region="CN"):
    return {
        "qp": qp,
        "items": [
            {"item": {"id": iid, "name": f"{region}素材{iid}"}, "amount": 1 + i}
            for i, iid in enumerate(ids)
        ],
    }


def _raw(cno, *, asc=None, skill=None, append=None, skills=("1", "2", "3"),
         appended=5, region="CN"):
    return {
        "id": 1,
        "collectionNo": cno,
        "ascensionMaterials": asc,
        "skillMaterials": skill,
        "appendSkillMaterials": append,
        "skills": [{"num": int(n)} for n in skills],
        "appendPassive": [{}] * appended,
    }


def _full(ids, region="CN"):
    return {
        "asc": {str(i): _stage(ids, 100 + i, region) for i in range(4)},
        "skill": {str(i): _stage(ids, 200 + i, region) for i in range(1, 10)},
        "append": {str(i): _stage(ids, 300 + i, region) for i in range(1, 10)},
    }


class TestBuild(unittest.TestCase):
    def test_field_cn_preferred_and_jp_fallback(self):
        cn = _raw(1, asc=_full([10], "CN")["asc"], region="CN")
        cn["skillMaterials"] = {}
        cn["appendSkillMaterials"] = {}
        jp = _raw(1, **_full([20], "JP"), appended=7)
        payload = gsm.build_payload({"1": cn}, {"1": jp})
        item = payload["items"]["1"]
        self.assertEqual(item["ascension"]["region"], "CN")
        self.assertEqual(item["ascension"]["stages"][0]["qp"], 100)
        self.assertEqual(item["ascension"]["stages"][0]["items"][0]["name"], "CN素材10")
        self.assertEqual(item["skill"]["region"], "JP")
        self.assertEqual(item["append_skill"]["region"], "JP")
        self.assertEqual(item["skill"]["stages"][0]["items"][0]["id"], 20)
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["counts"], {
            "servants": 1,
            "with_ascension": 1,
            "with_skill": 1,
            "with_append_skill": 1,
            "cn_fields": 1,
            "jp_fields": 2,
        })
        self.assertEqual(gsm.validate_payload(payload), [])

    def test_empty_fields_and_empty_append_count(self):
        raw = _raw(2, appended=0)
        payload = gsm.build_payload({"2": raw}, {})
        item = payload["items"]["2"]
        for key in ("ascension", "skill", "append_skill"):
            self.assertEqual(item[key], {"region": "", "stages": []})
        self.assertEqual(item["append_skill_count"], 0)
        self.assertEqual(item["skill_count"], 3)
        self.assertEqual(payload["counts"]["servants"], 1)
        self.assertEqual(payload["counts"]["with_ascension"], 0)

    def test_counts_skill_and_append(self):
        cn = _raw(1, **_full([10]))
        cn["skills"] = [{"num": 1}, {"num": 2}, {"num": 3}, {"num": 2}]
        cn["appendPassive"] = [{}, {}]
        payload = gsm.build_payload({"1": cn}, {})
        self.assertEqual(payload["items"]["1"]["skill_count"], 3)
        self.assertEqual(payload["items"]["1"]["append_skill_count"], 2)

    def test_stage_order_and_qp_items_preserved(self):
        cn = _raw(1, **_full([10]))
        # raw 阶段顺序打乱；输出必须按 0..3 / 1..9 升序
        cn["ascensionMaterials"] = {
            "3": cn["ascensionMaterials"]["3"],
            "1": cn["ascensionMaterials"]["1"],
            "0": cn["ascensionMaterials"]["0"],
            "2": cn["ascensionMaterials"]["2"],
        }
        payload = gsm.build_payload({"1": cn}, {})
        stages = payload["items"]["1"]["ascension"]["stages"]
        self.assertEqual([s["stage"] for s in stages], [0, 1, 2, 3])
        self.assertEqual(stages[0]["qp"], 100)
        self.assertEqual(stages[0]["items"][0]["amount"], 1)

    def test_incomplete_stage_rejected(self):
        cn = _raw(1, asc={"0": _stage([10], 100)})
        with self.assertRaises(gsm.ContractError):
            gsm.build_payload({"1": cn}, {})

    def test_invalid_payload_detected(self):
        payload = gsm.build_payload({"1": _raw(1, **_full([10]))}, {})
        bad = [dict(payload), dict(payload["items"])]
        bad[0]["count"] = 99
        self.assertTrue(any("count" in e for e in gsm.validate_payload(bad[0])))
        broken = payload["items"]["1"]["ascension"]["stages"][0]["items"][0]
        broken["amount"] = 0
        self.assertTrue(any("amount" in e for e in gsm.validate_payload(payload)))
        duplicate = payload["items"]["1"]["ascension"]["stages"][0]
        duplicate["items"].append(dict(duplicate["items"][0]))
        self.assertTrue(any("重复" in e for e in gsm.validate_payload(payload)))

    def test_count_drop_guard(self):
        self.assertFalse(gsm.count_drop_blocked(None, 10))
        self.assertFalse(gsm.count_drop_blocked(100, 91))
        self.assertTrue(gsm.count_drop_blocked(100, 90))
        self.assertTrue(gsm.count_drop_blocked(10, 9))

    @unittest.skipUnless((WIKI / "raw/servants/JP/106500.json").is_file(),
                         "raw 未拉取")
    def test_real_sample_106500(self):
        raws = gsm._load_raws()
        payload = gsm.build_payload(raws["CN"], raws["JP"])
        self.assertEqual(gsm.validate_payload(payload), [])
        item = payload["items"]["106500"]
        expected_region = "CN" if (WIKI / "raw/servants/CN/106500.json").is_file() else "JP"
        self.assertEqual(item["ascension"]["region"], expected_region)
        self.assertEqual(sum(s["qp"] for s in item["ascension"]["stages"]), 4_400_000)
        self.assertEqual(sum(s["qp"] for s in item["skill"]["stages"]), 54_400_000)
        self.assertEqual(item["skill_count"], 3)
        self.assertEqual(item["append_skill_count"], 5)


if __name__ == "__main__":
    unittest.main()
