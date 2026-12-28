#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""官网公告契约回归：清洗、分类、日期/详情合并、一年保留与结构校验（不联网）。"""
import json
import os
import sys
import unittest
from datetime import date
from pathlib import Path

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(WIKI, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import fetch_official_announcements as fa  # noqa: E402


class TestCleaning(unittest.TestCase):
    def test_clean_title_only_removes_layout_symbols(self):
        self.assertEqual(
            fa.clean_title("【限时】『「第2部 终章」开幕前夕纪念活动』举办！"),
            "「第2部 终章」开幕前夕纪念活动举办",
        )
        self.assertEqual(fa.clean_title("【限时】「最终物资补给作战」举办！"),
                         "「最终物资补给作战」举办")

    def test_explainer_and_welfare_are_excluded(self):
        self.assertIsNone(fa.classify("召唤", "介绍Saber职阶的推荐召唤内容！"))
        self.assertEqual(fa.classify("召唤", "『「冠位戴冠战：Caster」推荐召唤』！"), "gacha")
        self.assertIsNone(fa.classify("活动", "【限时】赠送使用…的纪念概念礼装！"))
        self.assertIsNone(fa.classify("活动", "使用特别兑换券交换获得「关西区域」的「英灵星行」！"))
        self.assertEqual(fa.classify("活动", "【限时】「最终物资补给作战」举办！"), "event")

    def test_missing_dates_are_not_guessed(self):
        rec = fa.to_record({"id": "1", "title": "「某活动」举办！", "kind": "活动",
                            "start_at": "", "end_at": ""})
        self.assertEqual(rec["start_at"], "")
        self.assertEqual(rec["end_at"], "")

    def test_pv_preview_is_not_maint_or_event(self):
        self.assertEqual(fa.classify("维护", "活动维护公告（2026年12月10日 14时）"), "maint")
        self.assertIsNone(
            fa.classify("维护", "【公告PV公开中！】「第2部 终章」12月20日（周日）维护后开幕！"))

    def test_official_announcement_opening_is_event(self):
        self.assertEqual(fa.classify("公告", "「第2部 终章」开幕！"), "event")
        self.assertEqual(fa.classify("公告", "「冠位戴冠战：Caster」开幕！"), "event")
        self.assertEqual(fa.classify("公告", "「第2部 终章_序」开幕！"), "event")
        rec = fa.to_record({
            "id": "18734", "kind": "公告", "title": "「第2部 终章」开幕",
            "ctime": "2026-12-18 14:23:22",
            "start_at": "2026-12-20", "end_at": "2026-12-31 23:59",
            "img_url": "https://example.invalid/banner.png",
        })
        self.assertEqual(rec["kind"], "event")
        self.assertEqual(rec["title"], "「第2部 终章」开幕")
        self.assertEqual(rec["start_at"], "2026-12-20")
        self.assertEqual(rec["end_at"], "2026-12-31")
        self.assertIsNone(fa.to_record({
            "id": "18705", "kind": "公告",
            "title": "【公告PV公开中！】「第2部 终章」12月20日（周日）维护后开幕！",
            "start_at": "", "end_at": "", "ctime": "2026-12-11 14:03:10",
        }))

    def test_parse_schedule_and_main_range(self):
        text = "【活动时间】2026年12月10日（周四）维护后~12月20日（周日）12:59\n【领取时间】2026年12月21日"
        items = fa.parse_schedule(text)
        main = fa.pick_main_range(items)
        self.assertIsNotNone(main)
        self.assertTrue(main["start"].startswith("2026-12-10"))
        self.assertTrue(main["end"].startswith("2026-12-20"))

    def test_parse_span_day_range(self):
        s, e = fa.parse_span("活动期间：2026年12月10日～12月20日", "2026-12-01")
        self.assertEqual((s, e), ("2026-12-10", "2026-12-20"))


class TestBuildAndMerge(unittest.TestCase):
    def test_build_rows_uses_detail_for_missing_date_and_banner(self):
        items = [
            {"id": "100", "title": "「测试活动」开幕！", "ctime": "2026-12-01 12:00:00",
             "content": "活动详情请见公告。"},
            {"id": "101", "title": "「测试卡池」推荐召唤", "ctime": "2026-12-02 12:00:00",
             "content": "时间：2026年12月2日～12月9日"},
        ]
        calls = []

        def fake_detail(nid):
            calls.append(nid)
            if nid == "100":
                return ("<p>活动时间：2026年12月3日～12月10日</p>"
                        '<img src="//i0.hdslb.com/bfs/game/banner.png">')
            return '<img src="//i0.hdslb.com/bfs/game/banner2.png">'

        rows = fa.build_rows(items, old={}, detail_fetcher=fake_detail, sleep=0,
                             today=date(2026, 12, 5))
        self.assertEqual(calls, ["100", "101"])
        by_id = {r["id"]: r for r in rows}
        self.assertEqual(by_id["100"]["start_at"], "2026-12-03")
        self.assertEqual(by_id["100"]["end_at"], "2026-12-10")
        self.assertEqual(by_id["100"]["img_url"], "https://i0.hdslb.com/bfs/game/banner.png")
        self.assertEqual(by_id["101"]["start_at"], "2026-12-02")
        self.assertEqual(by_id["101"]["end_at"], "2026-12-09")
        self.assertEqual(by_id["101"]["img_url"], "https://i0.hdslb.com/bfs/game/banner2.png")

    def test_build_rows_reuses_archive_without_detail_fetch(self):
        items = [{"id": "100", "title": "「测试活动」开幕！", "ctime": "2026-12-01",
                  "content": ""}]
        old = {"events": [{"id": "100", "kind": "event", "title": "「测试活动」开幕",
                           "raw_title": "「测试活动」开幕！", "start_at": "2026-12-03",
                           "end_at": "2026-12-10", "detail_url": "",
                           "banner_url": "https://example.invalid/b.png",
                           "source": "official"}], "gacha": []}
        calls = []

        def fake_detail(nid):
            calls.append(nid)
            return ""

        rows = fa.build_rows(items, old=old, detail_fetcher=fake_detail, sleep=0,
                             today=date(2026, 12, 5))
        self.assertEqual(calls, [])
        self.assertEqual(rows[0]["start_at"], "2026-12-03")
        self.assertEqual(rows[0]["end_at"], "2026-12-10")
        self.assertEqual(rows[0]["img_url"], "https://example.invalid/b.png")

    def test_merge_drops_stale_reclassified_but_keeps_old_history(self):
        old = {"events": [{"id": "18705", "kind": "maint"},
                          {"id": "keep-old", "kind": "event"}], "gacha": []}
        new = {"events": [{"id": "18734", "kind": "event"}], "gacha": []}
        merged = fa.merge_records(old, new, {"18705", "18734"})
        ids = {r["id"] for r in merged["events"].values()}
        self.assertEqual(ids, {"18734", "keep-old"})

    def test_build_payload_retains_one_year_and_sorts(self):
        rows = [
            {"id": "2", "title": "「新活动」举办！", "kind": "活动",
             "ctime": "2026-12-20", "start_at": "2026-12-20", "end_at": "2026-12-31"},
            {"id": "1", "title": "「旧活动」举办！", "kind": "活动",
             "ctime": "2024-01-01", "start_at": "2024-01-01", "end_at": "2024-01-10"},
        ]
        old = {"events": [{"id": "old-keep", "title": "旧档", "kind": "event",
                           "raw_title": "旧档", "start_at": "2026-06-01",
                           "end_at": "2026-06-10", "detail_url": "",
                           "banner_url": "", "source": "official"}], "gacha": []}
        payload = fa.build_payload(rows, old, {"1", "2"}, today=date(2026, 12, 28))
        self.assertEqual(payload["schema_version"], 1)
        self.assertEqual([r["id"] for r in payload["events"]], ["old-keep", "2"])
        self.assertNotIn("1", [r["id"] for r in payload["events"]])
        self.assertEqual(fa.validate_payload(payload), [])

    def test_payload_equal_ignores_built_at(self):
        a = {"schema_version": 1, "source": "official", "built_at": "2026-12-27",
             "events": [{"id": "1"}], "gacha": []}
        b = dict(a, built_at="2026-12-28")
        self.assertTrue(fa.payload_equal(a, b))
        b["events"] = [{"id": "2"}]
        self.assertFalse(fa.payload_equal(a, b))

    def test_validate_payload_reports_bad_shape(self):
        errs = fa.validate_payload({"schema_version": 2, "source": "x",
                                    "built_at": "2026-12-28",
                                    "events": [{"id": "1", "kind": "bad"}],
                                    "gacha": "nope"})
        self.assertTrue(errs)

    def test_repo_contract_file_is_valid(self):
        path = Path(WIKI) / "data" / "official_announcements.json"
        if not path.is_file():
            self.skipTest("no official_announcements.json")
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(fa.validate_payload(payload), [])


if __name__ == "__main__":
    unittest.main()
