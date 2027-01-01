#!/usr/bin/env python3
"""国服每日替换卡池全量审计。

检查 `overrides/gacha_daily_schedules.json` 与 `data/gacha_ids.json` 中所有
名称含「每日替换」的池一一对应，并确认每条的 featured 结构与来源计数一致。
本脚本不需要 raw/ 网络数据，适合合并前/每日同步后检查。
"""
import collections
import json
import os
import sys

WIKI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEDULES = os.path.join(WIKI, "overrides", "gacha_daily_schedules.json")
GACHA_IDS = os.path.join(WIKI, "data", "gacha_ids.json")


def main() -> int:
    errors = []
    if not os.path.exists(SCHEDULES):
        print("缺少 overrides/gacha_daily_schedules.json")
        return 1
    schedule = json.load(open(SCHEDULES, encoding="utf-8"))
    gacha = json.load(open(GACHA_IDS, encoding="utf-8"))
    items = schedule.get("items") or {}
    daily = {int(gid) for gid, item in (gacha.get("items") or {}).items()
             if "每日替换" in str(item.get("name") or "")}
    sched_ids = {int(gid) for gid in items}
    missing = sorted(daily - sched_ids)
    extra = sorted(sched_ids - daily)
    if missing:
        errors.append(f"缺少 {len(missing)} 个每日替换 gachaId: {missing[:20]}")
    if extra:
        errors.append(f"多出 {len(extra)} 个非每日替换 gachaId: {extra[:20]}")
    if schedule.get("count") != len(items):
        errors.append(f"count={schedule.get('count')} 与 items={len(items)} 不一致")
    by_source = collections.Counter(str((v or {}).get("source") or "") for v in items.values())
    declared = {str(k): int(v) for k, v in (schedule.get("sources") or {}).items()}
    if dict(by_source) != declared:
        errors.append(f"sources 声明 {declared} 与实际 {dict(by_source)} 不一致")
    for gid, entry in items.items():
        feats = (entry or {}).get("featured")
        if not isinstance(feats, list) or any(not isinstance(x, int) for x in feats):
            errors.append(f"{gid}: featured 非整数数组")
            continue
        if feats != sorted(set(feats)):
            errors.append(f"{gid}: featured 未排序/有重复")
    print(f"每日替换 gachaId: {len(daily)}；批量表条目: {len(items)}")
    print("来源分布:", dict(sorted(by_source.items())))
    for line in errors:
        print("✗", line)
    if errors:
        return 1
    print("✓ 全量每日替换卡池审计通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
