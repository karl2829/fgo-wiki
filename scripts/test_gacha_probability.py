#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回归：全局抽卡概率规则契约（data/gacha_probability.json）。"""
import json
import unittest
from pathlib import Path

WIKI = Path(__file__).resolve().parent.parent
PROBABILITY = WIKI / "data" / "gacha_probability.json"
GACHA_IDS = WIKI / "data" / "gacha_ids.json"


class GachaProbabilityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(PROBABILITY.read_text(encoding="utf-8"))
        cls.sources = {s["id"]: s for s in cls.data["sources"]}

    def test_schema_sources_and_refs(self):
        d = self.data
        self.assertEqual(d["schema_version"], 2)
        self.assertEqual(d["kind"], "gacha_probability")
        self.assertEqual(d["region"], "CN")
        self.assertTrue(d["verified_at"])
        self.assertEqual(len(self.sources), len(d["sources"]))
        for source in d["sources"]:
            self.assertTrue(source["id"])
            self.assertIn(source["type"], ("official", "community_wiki", "community_guide"))
            self.assertTrue(source["title"])
            self.assertTrue(source["url"].startswith("https://"))
            self.assertTrue(source["retrieved_at"])
        for block in (
            d["base_rates"],
            d["pickup_rates"],
            d["summon"],
            d["pity"],
            d["special"]["lucky_bag"],
            d["special"]["friend_point"],
        ):
            ids = block["source_ids"]
            self.assertTrue(ids)
            for sid in ids:
                self.assertIn(sid, self.sources)

    def test_base_rates(self):
        rates = self.data["base_rates"]
        self.assertEqual(rates["servant"], {"5": 0.01, "4": 0.03, "3": 0.4})
        self.assertEqual(rates["ce"], {"5": 0.04, "4": 0.12, "3": 0.4})
        total = sum(rates["servant"].values()) + sum(rates["ce"].values())
        self.assertAlmostEqual(total, 1.0, places=12)

    def test_pickup_rates_do_not_exceed_tier(self):
        base = self.data["base_rates"]
        pickup = self.data["pickup_rates"]
        expected = {
            "servant": {"5": {"1": 0.008, "2": 0.004}, "4": {"1": 0.021, "2": 0.012, "3": 0.008}, "3": {"1": 0.04}},
            "ce": {"5": {"1": 0.028}, "4": {"1": 0.04}, "3": {"1": 0.08}},
        }
        for kind in ("servant", "ce"):
            self.assertEqual(set(pickup[kind]), set(base[kind]))
            for rarity, by_count in pickup[kind].items():
                self.assertEqual(by_count, expected[kind][rarity], (kind, rarity))
                tier = base[kind][rarity]
                for count, each in by_count.items():
                    self.assertGreater(each, 0)
                    self.assertLessEqual(int(count) * each, tier + 1e-12, (kind, rarity, count))

    def test_summon_and_pity_rules(self):
        summon = self.data["summon"]
        ten = summon["ten_pull"]
        self.assertEqual(summon["single"], {"cost_quartz": 3, "cost_ticket": 1, "draws": 1})
        self.assertEqual(ten["base_draws"] + ten["bonus_draws"], ten["total_draws"])
        self.assertEqual((ten["cost_quartz"], ten["base_draws"], ten["bonus_draws"], ten["total_draws"]),
                         (30, 10, 1, 11))
        guarantees = summon["guarantees"]
        self.assertEqual(guarantees["minimum_four_star_plus_cards"], 1)
        self.assertEqual(guarantees["minimum_three_star_plus_servants"], 1)
        self.assertEqual(guarantees["slot_distribution"], "not_published")

        pity = self.data["pity"]
        self.assertEqual(pity["threshold_summons"], 330)
        self.assertEqual(pity["scope"], "limited_pickup")
        self.assertEqual(pity["target"], "featured_5star_servant")
        self.assertTrue(pity["per_gacha_page_counter"])
        self.assertFalse(pity["carry_over_between_pools"])
        self.assertTrue(pity["new_pool_starts_at_zero"])
        self.assertTrue(pity["reset_on_target"])
        self.assertEqual(pity["equivalent_cost_quartz_at_ten_pull"], 900)
        self.assertEqual(
            pity["equivalent_cost_quartz_at_ten_pull"],
            ten["cost_quartz"] * pity["threshold_summons"] // ten["total_draws"],
        )

    def test_pity_history_has_three_phases(self):
        phases = self.data["pity"]["history"]
        self.assertEqual([p["mode"] for p in phases],
                         ["none", "once_per_pool", "repeat_every_330"])
        self.assertEqual([p["max_guarantees"] for p in phases], [0, 1, None])
        self.assertEqual([p["first_gacha_id"] for p in phases], [None, 5002666, 5002906])
        self.assertEqual(phases[1]["effective_from"], "2024-07-18T19:00:00+08:00")
        self.assertEqual(phases[1]["effective_to"], "2025-07-28T14:00:00+08:00")
        self.assertEqual(phases[2]["effective_from"], "2025-07-28T14:00:00+08:00")
        for phase in phases[1:]:
            self.assertEqual(phase["threshold_summons"], 330)
            ids = phase["source_ids"]
            self.assertTrue(ids)
            for sid in ids:
                self.assertIn(sid, self.sources)
        gacha = json.loads(GACHA_IDS.read_text(encoding="utf-8"))["items"]
        for gid in (5002666, 5002906):
            self.assertIn(str(gid), gacha)

    def test_special_and_unverified(self):
        lucky = self.data["special"]["lucky_bag"]
        self.assertEqual(lucky["cost_paid_quartz"], 15)
        self.assertEqual(lucky["draws"], 11)
        self.assertFalse(lucky["pity_330"])
        self.assertIsNone(lucky["per_servant_rates"])
        self.assertEqual(lucky["guarantees"]["limited_five_star_servants"], 1)

        fp = self.data["special"]["friend_point"]
        self.assertEqual(fp["cost"], {"1": 200, "10": 2000, "100": 20000})
        self.assertEqual(fp["daily_free_draws"], 10)
        self.assertEqual(fp["pickup_four_star_multiplier"], 3)
        self.assertIsNone(fp["base_rates"])
        self.assertEqual(fp["base_rates_status"], "not_officially_disclosed")

        ids = {item["id"] for item in self.data["unverified"]}
        self.assertEqual(ids, {
            "multi_ce_pickup_rates",
            "non_featured_individual_rates",
            "guaranteed_slot_distribution",
            "friend_point_base_rates",
            "lucky_bag_per_servant_rates",
        })

    def test_human_page_exists(self):
        page = WIKI / "entities" / "mechanics" / "gacha_probability.md"
        self.assertTrue(page.is_file())
        text = page.read_text(encoding="utf-8")
        for token in ("11 抽", "330 抽", "900 石", "2.10%",
                      "2024-07-18", "2025-07-28", "5002666", "5002906"):
            self.assertIn(token, text)

    def test_gacha_ids_do_not_duplicate_probability(self):
        gacha = json.loads(GACHA_IDS.read_text(encoding="utf-8"))
        self.assertEqual(gacha["schema_version"], 1)
        forbidden = {"rate", "rates", "probability", "probabilities"}
        for gid, item in gacha["items"].items():
            self.assertFalse(forbidden & set(item), gid)


if __name__ == "__main__":
    unittest.main()
