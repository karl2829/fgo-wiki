#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fgo-wiki 每日数据同步与发布（默认 20:00，一天一次）。

流程：
  1. 在当前 wiki 仓库（必须在 main 分支）运行 scripts/sync_all.py；
  2. 把 entities / data / references 的变更提交为 `data: 每日同步 YYYY-MM-DD`；
  3. 推送到 origin main；推送失败时保留本地提交，重试会继续推送。

FGOUID 的每日同步只读取已推送的 main（HEAD == origin/main 且数据路径干净），
构建 fgo.db 并发布；它不再驱动 wiki 同步，也不再提交/推送 wiki。

失败补偿（cron）：
  * 标准 20:00 运行失败（exit != 0）写失败标记
    `~/.config/fgo-wiki/daily_sync_failed.json`，告警写入 `~/fgo/logs/wiki_sync_alerts.log`；
  * cron 在 20:05 / 20:10 / 20:15 / 20:20 运行 `--retry-if-failed`，
    仅当当天存在失败标记才补跑一轮；最多 5 次（首次 + 4 次补跑）；
  * 成功（或补跑成功）清除标记并记录恢复；失败达到上限后停止自动补跑并告警；
  * 可选 webhook：环境变量 `FGO_WIKI_ALERT_WEBHOOK` 或
    `~/.config/fgo-wiki/alert_webhook`（POST JSON {"text": ...}）。

用法:
  python3 scripts/daily_sync.py [--dry-run]
  python3 scripts/daily_sync.py --retry-if-failed   # cron 失败补偿
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

WIKI = Path(os.environ.get("FGO_WIKI") or Path(__file__).resolve().parent.parent).expanduser()
LOG_DIR = Path(os.environ.get("FGO_WIKI_LOG_DIR") or (Path.home() / "fgo" / "logs")).expanduser()
STATE_DIR = Path(os.environ.get("FGO_WIKI_STATE_DIR") or (Path.home() / ".config" / "fgo-wiki")).expanduser()
FAILED = STATE_DIR / "daily_sync_failed.json"
ALERT_LOG = LOG_DIR / "wiki_sync_alerts.log"
FAIL_LOG = LOG_DIR / "wiki_sync_last.log"
LOCK = Path("/tmp/fgo_wiki_daily_sync.lock")
DATA_PATHS = ("entities", "data", "references")
MAX_ATTEMPTS = 5
LOCK_SKIPPED = -1
_CST = timezone(timedelta(hours=8))


def log(msg: str = "") -> None:
    print(msg, flush=True)


def _now() -> datetime:
    return datetime.now(_CST)


def _today_str() -> str:
    return _now().date().isoformat()


def _stamp() -> str:
    return _now().strftime("%Y-%m-%d %H:%M:%S")


def _cfg_text(name: str) -> str:
    """读 ~/.config/fgo-wiki/<name> 单行配置；不进仓库。"""
    p = STATE_DIR / name
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                return line
    except OSError:
        pass
    return ""


def _env() -> dict:
    env = dict(os.environ)
    # cron 环境没有代理变量；沿用维护机的代理默认值，已显式配置时不覆盖
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        env.setdefault(k, "http://127.0.0.1:7890")
    env.setdefault("NO_PROXY", "localhost,127.0.0.1,::1")
    env.setdefault("no_proxy", "localhost,127.0.0.1,::1")
    env["FGO_WIKI"] = str(WIKI)
    env.setdefault("FGO_SYNC_ATTEMPTS", "5")
    deps = os.environ.get("FGO_DEPS") or str(Path.home() / "fgo" / ".deps")
    if Path(deps).is_dir():
        env.setdefault("FGO_DEPS", deps)
        env["PYTHONPATH"] = f"{deps}:{env.get('PYTHONPATH', '')}".rstrip(":")
    return env


def _tail(text: str, n: int = 8) -> str:
    lines = (text or "").strip().splitlines()
    return "\n".join(lines[-n:])


def _run(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                           timeout=timeout, env=_env())
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _git(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(WIKI),
                          capture_output=True, text=True)


def _ahead() -> int:
    r = _git(["rev-list", "--count", "origin/main..HEAD"])
    if r.returncode != 0:
        return 0
    try:
        return int((r.stdout or "0").strip())
    except ValueError:
        return 0


def _has_data_changes() -> bool:
    status = _git(["status", "--porcelain", "--", *DATA_PATHS]).stdout.strip()
    return bool(status) or _ahead() > 0


def _commit_and_push() -> tuple[bool, str]:
    if not _has_data_changes():
        return True, "无新增数据，跳过提交/推送"
    r = _git(["add", *DATA_PATHS])
    if r.returncode != 0:
        return False, f"git add 失败：{_tail(r.stderr, 3)}"
    staged = _git(["diff", "--cached", "--quiet"])
    if staged.returncode == 1:
        msg = f"data: 每日同步 {_today_str()}"
        c = _git(["commit", "-q", "-m", msg])
        if c.returncode != 0:
            return False, f"git commit 失败：{_tail(c.stderr, 3)}"
        log(f"  · 已提交：{msg}")
    elif staged.returncode != 0:
        return False, f"git diff --cached 失败：{_tail(staged.stderr, 3)}"
    p = _git(["push", "-q", "origin", "main"])
    if p.returncode != 0:
        return False, f"git push 失败：{_tail(p.stderr, 3)}"
    log("  · wiki：推送成功")
    return True, "ok"


def _sync_all() -> tuple[bool, str]:
    rc, out = _run([sys.executable, str(WIKI / "scripts" / "sync_all.py")],
                   WIKI, timeout=3600)
    return rc == 0, out


def _write_failure(marker: dict) -> None:
    try:
        FAILED.parent.mkdir(parents=True, exist_ok=True)
        tmp = FAILED.with_suffix(FAILED.suffix + ".tmp")
        tmp.write_text(json.dumps(marker, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, FAILED)
    except OSError as e:
        log(f"⚠ 写失败标记失败：{e}")


def _read_failure() -> dict:
    try:
        data = json.loads(FAILED.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _clear_failure() -> None:
    try:
        FAILED.unlink(missing_ok=True)
    except OSError as e:
        log(f"⚠ 清理失败标记失败：{e}")


def _alert_webhook_url() -> str:
    url = os.environ.get("FGO_WIKI_ALERT_WEBHOOK", "").strip()
    return url or _cfg_text("alert_webhook")


def _alert(message: str) -> None:
    """本地告警日志 + 可选通用 webhook（POST JSON {"text": ...}），失败不影响同步。"""
    line = f"[{_stamp()}] {message}"
    log(line)
    try:
        ALERT_LOG.parent.mkdir(parents=True, exist_ok=True)
        with ALERT_LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    url = _alert_webhook_url()
    if not url:
        return
    try:
        payload = json.dumps({"text": message, "source": "fgo-wiki-daily-sync",
                              "date": _today_str()}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url, data=payload, method="POST",
            headers={"Content-Type": "application/json",
                     "User-Agent": "fgo-wiki-daily-sync/1.0"})
        with urllib.request.urlopen(req, timeout=10):
            pass
    except Exception as e:  # noqa: BLE001
        log(f"⚠ 告警 webhook 发送失败：{type(e).__name__}: {e}")


def _parse_args(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="只检查 wiki 仓库状态，不运行同步、不提交/推送")
    ap.add_argument("--retry-if-failed", action="store_true",
                    help="仅当当天存在失败标记时补跑一轮（cron 失败补偿）")
    return ap.parse_args(argv)


def _sync_once(a) -> int:
    with open(LOCK, "w") as lockf:
        try:
            fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            log("另一个 wiki 每日同步在跑，跳过")
            return LOCK_SKIPPED

        log(f"== fgo-wiki 每日同步 {_stamp()} ==")
        if not WIKI.is_dir():
            log(f"❌ wiki 不存在：{WIKI}")
            return 1
        branch = _git(["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
        if branch != "main":
            log(f"❌ wiki 当前分支是 {branch or '?'}，不是 main；拒绝自动提交/推送")
            return 1
        head = _git(["rev-parse", "HEAD"]).stdout.strip()
        if a.dry_run:
            dirty = _git(["status", "--porcelain", "--", *DATA_PATHS]).stdout.strip()
            log(f"(dry-run) branch=main head={head[:7] or '?'} "
                f"data_changes={bool(dirty)} ahead_origin_main={_ahead()}")
            return 0

        log("① 同步 wiki 数据（scripts/sync_all.py）…")
        ok, out = _sync_all()
        log(_tail(out, 80 if not ok else 12))
        if not ok:
            try:
                FAIL_LOG.parent.mkdir(parents=True, exist_ok=True)
                FAIL_LOG.write_text(out or "", encoding="utf-8")
                log(f"（完整 wiki 同步输出：{FAIL_LOG}）")
            except OSError:
                pass
            log("❌ wiki 同步失败")
            return 1

        log("② 提交并推送 wiki 数据…")
        ok, why = _commit_and_push()
        if not ok:
            log(f"❌ {why}")
            return 1
        log(f"  · {why}" if why != "ok" else "  · wiki 数据已发布")
        return 0

def main(argv=None) -> int:
    a = _parse_args(argv)
    if a.dry_run:
        return _sync_once(a)

    tracked = True
    prior_attempts = 0
    marker = _read_failure()

    if a.retry_if_failed:
        if not marker or str(marker.get("date") or "") != _today_str():
            return 0
        prior_attempts = int(marker.get("attempts") or 0)
        if prior_attempts < 1 or prior_attempts >= MAX_ATTEMPTS:
            return 0
        log(f"（失败补偿重试第 {prior_attempts} 次后，再次执行；上次失败："
            f"{marker.get('failed_at', '?')}）")

    rc = _sync_once(a)
    if rc == LOCK_SKIPPED:
        return 0

    if not tracked:
        return rc

    if rc == 0:
        old = marker if a.retry_if_failed else _read_failure()
        _clear_failure()
        if old:
            _alert(f"fgo-wiki 每日数据同步已恢复（上次失败：{old.get('failed_at', '?')}）")
        return 0

    attempts = (prior_attempts + 1) if a.retry_if_failed else 1
    marker = {
        "date": _today_str(),
        "failed_at": _now().isoformat(timespec="seconds"),
        "attempts": attempts,
        "max_attempts": MAX_ATTEMPTS,
        "exit_code": int(rc),
    }
    _write_failure(marker)
    if attempts == 1:
        _alert(f"fgo-wiki 每日数据同步失败（exit {rc}，第 1/{MAX_ATTEMPTS} 次）；"
               "将在 20:05 / 20:10 / 20:15 / 20:20 自动补跑，详见 logs/wiki_sync.log")
    elif attempts >= MAX_ATTEMPTS:
        _alert(f"fgo-wiki 每日数据同步连续失败 {attempts} 次（exit {rc}），自动补跑已停止；"
               "需要人工处理，详见 logs/wiki_sync.log")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
