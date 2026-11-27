#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成「获取途径」索引 MD，并把实体 MD 里的 卡池 字段迁走。

- 数据：raw/acquisition/servants.json（Mooncell 英灵图鉴/数据 的 method 字段）
        raw/acquisition/ces.json（礼装图鉴/数据 的 type 字段）
- 产物：entities/获取途径/从者获取途径.md、entities/获取途径/礼装获取途径.md
        实体 MD 里 `| 卡池 | X |` 行删除，关联内容里改成指向索引的链接（双向关联）

用法：
    python tools/gen_acquisition.py            # 只重建索引
    python tools/gen_acquisition.py --migrate  # 同时改写实体 MD（幂等）
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

WIKI = Path(__file__).resolve().parent.parent
ACQ = WIKI / "raw" / "acquisition"
SERV_MD = WIKI / "entities" / "servants" / "CN"
CE_MD = WIKI / "entities" / "craft-essences" / "CN"
OUT_DIR = WIKI / "entities" / "获取途径"

# Mooncell 的 method → 卡片/索引用的四个大桶
SERVANT_BUCKET = {
    "期间限定": "限定",
    "剧情限定": "剧情限定",
    "圣晶石常驻": "常驻",
    "圣晶石常驻<br>友情点召唤": "常驻",
    "友情点召唤": "常驻",
    "通关报酬<br>圣晶石常驻<br>友情点召唤": "常驻",
    "通关报酬<br>友情点召唤": "常驻",
    "初始获得": "常驻",
    "活动赠送": "活动从者",
    "友情点召唤<br>活动通关奖励": "活动从者",
    "通关报酬<br>剧情限定": "剧情限定",
    "通关报酬": "其它",
    "事前登录赠送<br>活动赠送<br>友情点召唤": "活动从者",
    "无法获得": "无法获得",
}
SERVANT_ORDER = ("限定", "剧情限定", "常驻", "活动从者", "无法获得", "其它")
CE_ORDER = ("期间限定", "剧情限定", "卡池常驻", "纪念", "活动奖励", "兑换", "牵绊", "情人节", "掉落加成", "EXP卡", "未知")


def bucket_of(method: str) -> str:
    return SERVANT_BUCKET.get(method, "其它")


def _clean(x: str) -> str:
    return (x or "").replace("<br>", " / ").strip()


def _load(name: str) -> dict:
    p = ACQ / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def servant_names() -> dict[str, str]:
    """图鉴编号 → CN 实体名（从实体 MD 的 H1 读，保持与索引链接一致）。"""
    out = {}
    if not SERV_MD.is_dir():
        return out
    for p in SERV_MD.glob("*.md"):
        head = p.read_text(encoding="utf-8").split("\n", 1)[0]
        if head.startswith("# "):
            out[p.stem] = head[2:].strip()
    return out


def ce_names() -> dict[str, str]:
    out = {}
    if not CE_MD.is_dir():
        return out
    for p in CE_MD.glob("*.md"):
        head = p.read_text(encoding="utf-8").split("\n", 1)[0]
        if head.startswith("# "):
            out[p.stem] = head[2:].strip()
    return out


def write_servant_index(rows: dict) -> dict[str, int]:
    groups: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for cno, r in rows.items():
        bucket = bucket_of(r.get("method", ""))
        name = r.get("name_cn") or r.get("name_link") or cno
        groups[bucket].append((cno, name, _clean(r.get("method", ""))))
    lines = [
        "# 从者获取途径", "",
        "> 数据来源：Mooncell「英灵图鉴/数据」的 `method` 字段（本项目快照：`raw/acquisition/servants.json`）。",
        "> 由 `tools/gen_acquisition.py` 生成，请勿手改；实体页只保留指向本页的反向链接。", "",
        "## 统计", "", "| 获取途径 | 数量 |", "|------|------|",
    ]
    for b in SERVANT_ORDER:
        if groups.get(b):
            lines.append(f"| [[#^{b}]] | {len(groups[b])} |")
    lines.append("")
    for b in SERVANT_ORDER:
        items = sorted(groups.get(b, []), key=lambda x: int(x[0]))
        if not items:
            continue
        lines += [f"## {b}", ""]
        for cno, name, method in items:
            extra = f"（{method}）" if method and method != b else ""
            lines.append(f"- [[从者/{name}]]（No.{int(cno):03d}）{extra}")
        lines.append("")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "从者获取途径.md").write_text("\n".join(lines), encoding="utf-8")
    return {b: len(v) for b, v in groups.items()}


def write_ce_index(rows: dict) -> dict[str, int]:
    groups: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for cno, r in rows.items():
        t = r.get("type") or "未知"
        name = r.get("name") or r.get("name_link") or cno
        groups[t].append((cno, name, t))
    lines = [
        "# 礼装获取途径", "",
        "> 数据来源：Mooncell「礼装图鉴/数据」的 `type` 字段（本项目快照：`raw/acquisition/ces.json`）。",
        "> 由 `tools/gen_acquisition.py` 生成，请勿手改；实体页只保留指向本页的反向链接。", "",
        "## 统计", "", "| 获取途径 | 数量 |", "|------|------|",
    ]
    for t in CE_ORDER:
        if groups.get(t):
            lines.append(f"| [[#^{t}]] | {len(groups[t])} |")
    lines.append("")
    for t in CE_ORDER:
        items = sorted(groups.get(t, []), key=lambda x: int(x[0]))
        if not items:
            continue
        lines += [f"## {t}", ""]
        for cno, name, _ in items:
            lines.append(f"- [[礼装/{name}]]（No.{int(cno):03d}）")
        lines.append("")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "礼装获取途径.md").write_text("\n".join(lines), encoding="utf-8")
    return {t: len(v) for t, v in groups.items()}


CNO_RE = re.compile(r"\*\*图鉴编号\*\*[：:]\s*(\d+)")


def _cno_of(text: str) -> str:
    m = CNO_RE.search(text)
    return m.group(1) if m else ""


def migrate_servants(rows: dict, names: dict[str, str]) -> tuple[int, int]:
    """删掉 基础信息 里的 卡池 行；关联内容里的 卡池 链接换成 获取途径 链接。"""
    changed = removed = 0
    for p in SERV_MD.glob("*.md"):
        text = p.read_text(encoding="utf-8")
        cno = _cno_of(text)
        r = rows.get(cno)
        if not r:
            continue
        if not r:
            continue
        bucket = bucket_of(r.get("method", ""))
        method = _clean(r.get("method", ""))
        new = re.sub(r"^\| 卡池 \|.*\|\s*$\n?", "", text, flags=re.M)
        if new != text:
            removed += 1
        link = f"- **获取途径**: [[获取途径/从者获取途径#{bucket}]]（{method}）"
        if "**获取途径**" in new:
            new = re.sub(r"^- \*\*获取途径\*\*:.*$", link, new, flags=re.M)
        else:
            new = re.sub(r"^- \*\*卡池\*\*:.*$", link, new, flags=re.M)
        if new != text:
            p.write_text(new, encoding="utf-8")
            changed += 1
    return changed, removed


def migrate_ces(rows: dict) -> int:
    changed = 0
    for p in CE_MD.glob("*.md"):
        text = p.read_text(encoding="utf-8")
        cno = _cno_of(text)
        r = rows.get(cno)
        if not r:
            continue
        t = r.get("type") or "未知"
        link = f"- 获取途径：[[获取途径/礼装获取途径#{t}]]（{t}）"
        if "[[获取途径/礼装获取途径" in text:
            new = re.sub(r"^- 获取途径：.*$", link, text, flags=re.M)
        elif "\n---\n" in text:            # 插在页脚分割线之前
            new = text.replace("\n---\n", f"\n## 获取途径\n\n{link}\n\n---\n", 1)
        else:
            new = text.rstrip("\n") + f"\n\n## 获取途径\n\n{link}\n"
        if new != text:
            p.write_text(new, encoding="utf-8")
            changed += 1
    return changed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--migrate", action="store_true", help="同时改写实体 MD（幂等）")
    a = ap.parse_args()
    servants, ces = _load("servants"), _load("ces")
    if not servants and not ces:
        raise SystemExit("没有 raw/acquisition 数据，先跑 tools/sync_acquisition.py")
    s_stats = write_servant_index(servants)
    c_stats = write_ce_index(ces)
    print("从者索引：", s_stats)
    print("礼装索引：", c_stats)
    if a.migrate:
        s_changed, s_removed = migrate_servants(servants, servant_names())
        c_changed = migrate_ces(ces)
        print(f"实体 MD 改写：从者 {s_changed} 个（删卡池行 {s_removed}），礼装 {c_changed} 个")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
