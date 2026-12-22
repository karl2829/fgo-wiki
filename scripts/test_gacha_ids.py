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


if __name__ == "__main__":
    unittest.main()
