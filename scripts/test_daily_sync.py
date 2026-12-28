#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fgo-wiki 每日同步失败补偿：标记/补跑次数/恢复/锁跳过/手工 dry-run 隔离。"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WIKI not in sys.path:
    sys.path.insert(0, WIKI)

from scripts import daily_sync as ds  # noqa: E402


class _Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.failed = tmp / "daily_sync_failed.json"
        self.alert_log = tmp / "alerts.log"
        self.alerts = []
        self.orig_alert = ds._alert
        self.patches = [
            mock.patch.object(ds, "FAILED", self.failed),
            mock.patch.object(ds, "ALERT_LOG", self.alert_log),
            mock.patch.object(ds, "_alert", lambda msg: self.alerts.append(msg)),
            mock.patch.object(ds, "_today_str", lambda: "2026-12-28"),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self._tmp.cleanup()

    def marker(self, attempts: int, day: str = "2026-12-28") -> str:
        return json.dumps({"date": day, "failed_at": f"{day}T20:00:00+08:00",
                           "attempts": attempts, "max_attempts": ds.MAX_ATTEMPTS,
                           "exit_code": 1})


class TestFailureCompensation(_Base):
    def test_failure_writes_marker_and_first_alert(self):
        with mock.patch.object(ds, "_sync_once", lambda a: 1):
            self.assertEqual(ds.main([]), 1)
        marker = json.loads(self.failed.read_text(encoding="utf-8"))
        self.assertEqual(marker["attempts"], 1)
        self.assertEqual(marker["date"], "2026-12-28")
        self.assertEqual(marker["max_attempts"], ds.MAX_ATTEMPTS)
        self.assertEqual(len(self.alerts), 1)
        self.assertIn("20:05", self.alerts[0])

    def test_retry_without_marker_does_nothing(self):
        called = []
        with mock.patch.object(ds, "_sync_once", lambda a: called.append(a) or 0):
            self.assertEqual(ds.main(["--retry-if-failed"]), 0)
        self.assertEqual(called, [])

    def test_retry_failure_increments_until_exhausted(self):
        self.failed.write_text(self.marker(4), encoding="utf-8")
        with mock.patch.object(ds, "_sync_once", lambda a: 1):
            self.assertEqual(ds.main(["--retry-if-failed"]), 1)
        marker = json.loads(self.failed.read_text(encoding="utf-8"))
        self.assertEqual(marker["attempts"], ds.MAX_ATTEMPTS)
        self.assertTrue(any("连续失败" in x for x in self.alerts))

        called = []
        with mock.patch.object(ds, "_sync_once", lambda a: called.append(a) or 0):
            self.assertEqual(ds.main(["--retry-if-failed"]), 0)
        self.assertEqual(called, [])
        self.assertTrue(self.failed.is_file())

    def test_retry_success_clears_marker_and_alerts_recovery(self):
        self.failed.write_text(self.marker(2), encoding="utf-8")
        with mock.patch.object(ds, "_sync_once", lambda a: 0):
            self.assertEqual(ds.main(["--retry-if-failed"]), 0)
        self.assertFalse(self.failed.exists())
        self.assertTrue(any("已恢复" in x for x in self.alerts))

    def test_stale_marker_is_not_retried(self):
        self.failed.write_text(self.marker(1, day="2026-12-27"), encoding="utf-8")
        called = []
        with mock.patch.object(ds, "_sync_once", lambda a: called.append(a) or 0):
            self.assertEqual(ds.main(["--retry-if-failed"]), 0)
        self.assertEqual(called, [])
        self.assertTrue(self.failed.is_file())
        self.assertEqual(self.alerts, [])

    def test_lock_skipped_does_not_clear_or_count(self):
        self.failed.write_text(self.marker(1), encoding="utf-8")
        with mock.patch.object(ds, "_sync_once", lambda a: ds.LOCK_SKIPPED):
            self.assertEqual(ds.main(["--retry-if-failed"]), 0)
        marker = json.loads(self.failed.read_text(encoding="utf-8"))
        self.assertEqual(marker["attempts"], 1)
        self.assertEqual(self.alerts, [])

    def test_dry_run_does_not_write_marker(self):
        with mock.patch.object(ds, "_sync_once", lambda a: 1):
            self.assertEqual(ds.main(["--dry-run"]), 1)
        self.assertFalse(self.failed.exists())
        self.assertEqual(self.alerts, [])

    def test_alert_appends_local_log(self):
        with mock.patch.object(ds, "_alert", self.orig_alert), \
             mock.patch.object(ds, "_alert_webhook_url", lambda: ""):
            ds._alert("测试失败")
        self.assertIn("测试失败", self.alert_log.read_text(encoding="utf-8"))


class TestSyncOnceGuards(_Base):
    def test_refuses_non_main_branch(self):
        tmp_wiki = Path(self._tmp.name) / "wiki"
        tmp_wiki.mkdir()
        with mock.patch.object(ds, "WIKI", tmp_wiki), \
             mock.patch.object(ds, "LOCK", Path(self._tmp.name) / "lock"), \
             mock.patch.object(ds, "_git") as git:
            git.return_value = mock.Mock(stdout="feature\n", stderr="", returncode=0)
            self.assertEqual(ds._sync_once(mock.Mock(dry_run=False)), 1)

    def test_dry_run_never_calls_sync_all(self):
        tmp_wiki = Path(self._tmp.name) / "wiki"
        tmp_wiki.mkdir()
        with mock.patch.object(ds, "WIKI", tmp_wiki), \
             mock.patch.object(ds, "LOCK", Path(self._tmp.name) / "lock"), \
             mock.patch.object(ds, "_git") as git, \
             mock.patch.object(ds, "_sync_all") as sync:
            git.return_value = mock.Mock(stdout="main\n", stderr="", returncode=0)
            self.assertEqual(ds._sync_once(mock.Mock(dry_run=True)), 0)
        sync.assert_not_called()


if __name__ == "__main__":
    unittest.main()
