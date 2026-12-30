#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""servant_dates：日期来源优先级、活动类型过滤、日服回推与更新时间。"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WIKI not in sys.path:
    sys.path.insert(0, WIKI)

from scripts import servant_dates as sd  # noqa: E402

CN_TZ = timezone(sd.dt.timedelta(hours=8))
JP_TZ = timezone(sd.dt.timedelta(hours=9))


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")


def _ts(day: str, tz) -> int:
    return int(datetime.fromisoformat(day + "T12:00:00").replace(tzinfo=tz).timestamp())


def _servant(w: Path, region: str, sid: str, cno: int, name: str) -> None:
    _write(w / f"raw/servants/{region}/{sid}.json",
           {"id": int(sid), "collectionNo": cno, "name": name})


class TestServantDates(unittest.TestCase):
    def test_dates_sources(self):
        with tempfile.TemporaryDirectory() as td:
            w = Path(td)
            _servant(w, "CN", "1", 1, "测试·剑")
            _servant(w, "JP", "1", 1, "テスト・セイバー")
            _servant(w, "CN", "2", 2, "活动从者")
            _servant(w, "JP", "2", 2, "イベントサーヴァント")
            _servant(w, "CN", "3", 3, "卡池从者")
            _servant(w, "JP", "3", 3, "ガチャサーヴァント")
            _servant(w, "CN", "4", 4, "回推从者")
            _servant(w, "JP", "4", 4, "推定サーヴァント")
            _servant(w, "JP", "5", 5, "日服先行サーヴァント")

            # 1: CN 开服卡池；2: 活动 join；3: 日服同名卡池；4: 只有 condJoin，需回推；5: JP-only 首次 featured
            _write(w / "raw/gacha/gacha_raw.json", {"gachas": {
                "g1": {"region": "CN", "start_date": "2016-09-29",
                       "servant_ids": [1]},
                "g3": {"region": "CN", "start_date": "2020-01-01",
                       "servant_ids": [3]},
                "g4": {"region": "CN", "start_date": "2020-06-01",
                       "servant_ids": [4]},
            }})
            _write(w / "raw/atlas/nice_event_CN.json", [
                {"id": 1, "startedAt": _ts("2019-05-06", CN_TZ),
                 "svts": [{"svtId": 2, "type": "join",
                           "startedAt": _ts("2019-05-06", CN_TZ)}]},
            ])
            _write(w / "raw/atlas/nice_event_JP.json", [
                {"id": 1, "startedAt": _ts("2018-04-04", JP_TZ),
                 "svts": [{"svtId": 2, "type": "join",
                           "startedAt": _ts("2018-04-04", JP_TZ)}]},
                {"id": 4, "startedAt": _ts("2019-12-01", JP_TZ),
                 "svts": [{"svtId": 4, "type": "condJoin",
                           "startedAt": _ts("2019-12-01", JP_TZ)}]},
            ])
            _write(w / "raw/atlas/nice_gacha_JP.json", [
                {"id": 1, "openedAt": _ts("2019-01-01", JP_TZ),
                 "name": "2020年\nテスト･セイバー ピックアップ召喚", "featuredSvtIds": []},
                {"id": 2, "openedAt": _ts("2019-01-01", JP_TZ),
                 "name": "ガチャサーヴァント ピックアップ召喚", "featuredSvtIds": []},
                {"id": 5, "openedAt": _ts("2021-03-01", JP_TZ),
                 "name": "日服先行サーヴァント ピックアップ召喚",
                 "featuredSvtIds": [5]},
            ])
            _write(w / "data/servant_sync_state_CN.json", {
                "sigs": {}, "updated": {"1": "2026-12-29", "2": "2026-12-28"}})
            _write(w / "data/servant_sync_state_JP.json", {
                "sigs": {}, "updated": {"1": "2026-12-27"}})

            items = sd.build(w)["items"]
            self.assertEqual(items["1"]["cn_release_at"], "2016-09-29")
            self.assertEqual(items["1"]["jp_release_at"], "2015-07-30")
            self.assertFalse(items["1"]["jp_release_estimated"])
            self.assertEqual(items["1"]["updated_at"], "2026-12-29")

            self.assertEqual(items["2"]["cn_release_at"], "2019-05-06")
            self.assertEqual(items["2"]["jp_release_at"], "2018-04-04")
            self.assertEqual(items["2"]["jp_source"], "event")

            # 同名卡池按标点归一化匹配；只取国服前约一年的首发窗口
            self.assertEqual(items["3"]["cn_release_at"], "2020-01-01")
            self.assertEqual(items["3"]["jp_release_at"], "2019-01-01")
            self.assertEqual(items["3"]["jp_source"], "gacha_name")

            self.assertTrue(items["4"]["jp_release_estimated"])
            self.assertEqual(items["4"]["jp_source"], "estimated_from_cn")
            self.assertNotEqual(items["4"]["jp_release_at"], "2019-12-01")

            self.assertEqual(items["5"]["jp_release_at"], "2021-03-01")
            self.assertEqual(items["5"]["cn_release_at"], "")

    def test_cond_join_is_not_release(self):
        events = [{"startedAt": 100, "svts": [
            {"svtId": 7, "type": "condJoin", "startedAt": 100}]}]
        self.assertEqual(sd._event_dates(events, CN_TZ), {})
        events = [{"startedAt": 100, "svts": [
            {"svtId": 7, "type": "directJoin", "startedAt": 100}]}]
        self.assertEqual(sd._event_dates(events, CN_TZ), {"7": sd._date_from_ts(100, CN_TZ)})


if __name__ == "__main__":
    unittest.main()
